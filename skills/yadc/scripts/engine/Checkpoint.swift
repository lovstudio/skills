import Foundation
import CoreServices
import CryptoKit
import Compression
import SQLite3

// The cursor belongs to the same immutable tree as the bytes. Never advance it
// to wall-clock "now" after a scan: changes may have arrived during the walk.
struct Checkpoint: Sendable {
    let identity: Identity
    let cursor: UInt64
    let date: Int
    let folders: Int
    let tree: Folder
    let bytes: Int

    struct Identity: Equatable, Sendable {
        let root: String
        let device: dev_t
        let inode: UInt64
        let journal: String
        init?(_ path: String) {
            var st = stat()
            guard lstat(path, &st) == 0, st.st_mode & S_IFMT == S_IFDIR,
                  let uuid = FSEventsCopyUUIDForDevice(st.st_dev) else { return nil }
            root = path
            device = st.st_dev
            inode = st.st_ino
            journal = CFUUIDCreateString(nil, uuid) as String
        }
    }

    enum Failure: Error { case unavailable, invalid, tooLarge, changed, lowSpace }
    static let rawLimit = 128 * 1024 * 1024
    static let payloadLimit = 30 * 1024 * 1024

    // Preorder, relative names and unsigned varints avoid per-file rows and
    // repeated paths. Totals, link ownership and read errors are rebuilt in RAM.
    private struct Writer {
        var data = [UInt8]()
        mutating func put(_ value: UInt64) {
            var value = value
            while value >= 128 {
                data.append(UInt8(truncatingIfNeeded:value) | 128)
                value >>= 7
            }
            data.append(UInt8(value))
        }
        mutating func name(_ name: String) {
            put(UInt64(name.utf8.count))
            data.append(contentsOf:name.utf8)
        }
        mutating func write(_ dir: Folder, depth: Int = 0) throws {
            guard depth < 512, data.count < rawLimit else { throw Failure.tooLarge }
            name(dir.name == "/" && depth == 0 ? "root" : dir.name)
            put(dir.inode)
            let size = dir.direct
            for n in [size.disk,size.logical,size.files,size.compressed,size.errors] { put(UInt64(n)) }
            put(UInt64(dir.links.count) * 2 + (dir.cloudOnly ? 1 : 0))
            for f in dir.links {
                guard data.count < rawLimit else { throw Failure.tooLarge }
                name(f.name)
                put(f.inode)
                put(UInt64(f.disk))
                put(UInt64(f.logical))
            }
            put(UInt64(dir.dirs.count))
            for child in dir.dirs { try write(child,depth:depth+1) }
        }
    }

    private struct Reader {
        let data: [UInt8]
        var pos = 0
        mutating func get() throws -> UInt64 {
            var result: UInt64 = 0
            var shift = 0
            while pos < data.count && shift <= 63 {
                let b = data[pos]
                pos += 1
                guard shift < 63 || b <= 1 else { throw Failure.invalid }
                result |= UInt64(b & 127) << shift
                if b < 128 { return result }
                shift += 7
            }
            throw Failure.invalid
        }
        mutating func int(_ max: Int = Int.max) throws -> Int {
            let n = try get()
            guard n <= UInt64(max) else { throw Failure.invalid }
            return Int(n)
        }
        mutating func name() throws -> String {
            let length = try int(4096)
            let end = pos + length
            guard end <= data.count else { throw Failure.invalid }
            let part = data[pos..<end]
            guard !part.isEmpty, !part.contains(0), !part.contains(47),
                  let result = String(bytes:part,encoding:.utf8), result != ".", result != ".."
            else { throw Failure.invalid }
            pos = end
            return result
        }
        mutating func read(depth: Int = 0) throws -> Folder {
            guard depth < 512 else { throw Failure.invalid }
            var dir = try Folder(name(),get())
            dir.direct.disk = Int64(try int())
            dir.direct.logical = Int64(try int())
            dir.direct.files = Int64(try int())
            dir.direct.compressed = Int64(try int())
            dir.direct.errors = Int64(try int())
            let flags = try int(data.count)
            dir.cloudOnly = flags & 1 != 0
            for _ in 0..<(flags >> 1) {
                dir.links.append(try FileInfo(name:name(),inode:get(),disk:Int64(int()),
                                              logical:Int64(int()),linked:true))
            }
            let count = try int((data.count - pos)/10)
            dir.dirs.reserveCapacity(count)
            for _ in 0..<count { dir.dirs.append(try read(depth:depth+1)) }
            return dir
        }
    }

    private static func pack(_ tree: Folder, identity: Identity, cursor: UInt64, folders: Int) throws -> Data {
        var writer = Writer()
        try writer.write(tree)
        let size = writer.data.count
        guard size <= rawLimit else { throw Failure.tooLarge }
        var header = Writer()
        header.put(1)
        header.name(identity.journal)
        header.put(cursor)
        header.put(UInt64(Date().timeIntervalSince1970))
        header.put(UInt64(folders))
        header.put(UInt64(size))
        let capacity = min(payloadLimit - 128,size + size/20 + 256)
        var encoded = [UInt8](repeating:0,count:capacity)
        let n = compression_encode_buffer(&encoded,capacity,writer.data,size,nil,COMPRESSION_LZFSE)
        guard n > 0 else { throw Failure.tooLarge }
        var content = Data(header.data)
        content.append(contentsOf:encoded.prefix(n))
        content.append(contentsOf:SHA256.hash(data:content))
        return content
    }

    private static func unpack(_ bytes: Data, _ identity: Identity) throws -> Checkpoint {
        let body = bytes.dropLast(32)
        guard bytes.count > 32, SHA256.hash(data:body).elementsEqual(bytes.suffix(32)) else { throw Failure.invalid }
        var header = Reader(data:Array(body))
        guard try header.get() == 1 else { throw Failure.invalid }
        guard try header.name() == identity.journal else { throw Failure.changed }
        let cursor = try header.get(), stamp = try header.int(), folders = try header.int()
        guard cursor > 0, cursor <= FSEventsGetCurrentEventId() else { throw Failure.changed }
        let size = try header.int(rawLimit)
        guard size > 0, header.pos < body.count else { throw Failure.invalid }
        var data = [UInt8](repeating:0,count:size+1)
        let n = header.data.withUnsafeBufferPointer { packed in
            compression_decode_buffer(&data,size+1,packed.baseAddress! + header.pos,
                                      packed.count - header.pos,nil,COMPRESSION_LZFSE)
        }
        guard n == size else { throw Failure.invalid }
        data.removeLast()
        var reader = Reader(data:data)
        let tree = try reader.read()
        guard reader.pos == size else { throw Failure.invalid }
        guard tree.inode == identity.inode else { throw Failure.changed }
        return Checkpoint(identity:identity,cursor:cursor,date:stamp,folders:folders,tree:tree,bytes:bytes.count)
    }

    static func load(_ identity: Identity) throws -> Checkpoint? {
        let store = try Store(identity.root)
        guard let bytes = try store.read() else { return nil }
        return try unpack(bytes,identity)
    }
    static func save(_ tree: Folder, identity: Identity, cursor: UInt64, folders: Int) throws -> Int {
        guard cursor > 0, Identity(identity.root) == identity else { throw Failure.changed }
        guard Volume(path:Storage.directory.path).free > 128 * 1024 * 1024 else { throw Failure.lowSpace }
        let bytes = try pack(tree,identity:identity,cursor:cursor,folders:folders)
        try Store(identity.root).write(bytes)
        return bytes.count
    }

    // One database across roots. A single transaction publishes both the tree
    // and cursor; interruption rolls the replacement and any evictions back.
    private final class Store {
        private var db: OpaquePointer?
        private let key: String
        init(_ root: String) throws {
            key = SHA256.hash(data:Data(root.utf8)).map { String(format:"%02x",$0) }.joined()
            let url = Storage.directory.appendingPathComponent("index.sqlite")
            let flags = SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_NOFOLLOW
            guard sqlite3_open_v2(url.path,&db,flags,nil) == SQLITE_OK else { throw Failure.unavailable }
            sqlite3_busy_timeout(db,750)
            try exec("PRAGMA page_size=4096; PRAGMA auto_vacuum=FULL; PRAGMA max_page_count=8192; PRAGMA trusted_schema=OFF")
            try exec("CREATE TABLE IF NOT EXISTS snapshots (id INTEGER PRIMARY KEY, root TEXT UNIQUE, payload BLOB NOT NULL)")
        }
        deinit { sqlite3_close(db) }
        private func exec(_ sql: String) throws {
            guard sqlite3_exec(db,sql,nil,nil,nil) == SQLITE_OK else { throw Failure.unavailable }
        }
        private func prepare(_ sql: String) throws -> OpaquePointer {
            var stmt: OpaquePointer?
            guard sqlite3_prepare_v2(db,sql,-1,&stmt,nil) == SQLITE_OK, let stmt else { throw Failure.unavailable }
            return stmt
        }
        func read() throws -> Data? {
            let stmt = try prepare("SELECT payload FROM snapshots WHERE root='\(key)'")
            defer { sqlite3_finalize(stmt) }
            let code = sqlite3_step(stmt)
            if code == SQLITE_DONE { return nil }
            guard code == SQLITE_ROW else { throw Failure.unavailable }
            let n = Int(sqlite3_column_bytes(stmt,0))
            guard n > 0, n <= payloadLimit, let p = sqlite3_column_blob(stmt,0) else { throw Failure.invalid }
            return Data(bytes:p,count:n)
        }
        func write(_ bytes: Data) throws {
            try exec("BEGIN IMMEDIATE")
            defer { if sqlite3_get_autocommit(db) == 0 { try? exec("ROLLBACK") } }
            try exec("DELETE FROM snapshots WHERE root='\(key)'")
            try exec("""
                DELETE FROM snapshots WHERE id IN (
                    SELECT id FROM (SELECT id, row_number() OVER (ORDER BY id DESC) AS rank,
                    sum(length(payload)) OVER (ORDER BY id DESC) AS total FROM snapshots)
                    WHERE rank >= 8 OR total > \(payloadLimit - bytes.count))
                """)
            let stmt = try prepare("INSERT INTO snapshots(root,payload) VALUES ('\(key)',?)")
            defer { sqlite3_finalize(stmt) }
            try bytes.withUnsafeBytes { raw in
                guard sqlite3_bind_blob(stmt,1,raw.baseAddress,Int32(raw.count),nil) == SQLITE_OK,
                      sqlite3_step(stmt) == SQLITE_DONE else { throw Failure.unavailable }
            }
            try exec("COMMIT")
        }
    }
}
