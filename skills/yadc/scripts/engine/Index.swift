import Foundation
import DirectoryIO

public let dataRoot = "/System/Volumes/Data"
public func child(_ parent: String, _ name: String) -> String {
    parent == "/" ? "/" + name : parent + "/" + name
}
public func contains(_ base: String, _ path: String) -> Bool {
    base == path || path.hasPrefix(base == "/" ? "/" : base + "/")
}
public func parent(_ path: String) -> String {
    (path as NSString).deletingLastPathComponent
}
public func canonical(_ raw: String) -> String {
    let url = URL(fileURLWithPath: (raw as NSString).expandingTildeInPath)
    if let bytes = realpath(url.path, nil) {
        defer {free(bytes)}
        return String(cString: bytes)
    }
    if url.path == "/" {return "/"}
    return child(canonical(parent(url.path)), url.lastPathComponent)
}

public struct Size: Codable, Equatable, Sendable {
    public var disk: Int64 = 0
    public var logical: Int64 = 0
    public var files: Int64 = 0
    public var compressed: Int64 = 0
    public var errors: Int64 = 0
    public init() {}
    static func + (a: Self, b: Self) -> Self {
        var s = a
        s.disk += b.disk
        s.logical += b.logical
        s.files += b.files
        s.compressed += b.compressed
        s.errors += b.errors
        return s
    }
    static func - (a: Self, b: Self) -> Self {
        var s = a
        s.disk -= b.disk
        s.logical -= b.logical
        s.files -= b.files
        s.compressed -= b.compressed
        s.errors -= b.errors
        return s
    }
    public func value(_ logicalSize: Bool) -> Int64 { logicalSize ? logical : disk }
}

public struct Row: Identifiable, Sendable, Encodable {
    public let path: String
    public let inode: UInt64
    public let folder: Bool
    public let size: Size
    public var ranked: Size
    public var id: String { path }
    public var name: String { (path as NSString).lastPathComponent }
    public var title: String {
        switch name.lowercased() {
        case "com.tencent.xinwechat", "com.tencent.xinwechatmac": return "微信 · \(name)"
        case "com.docker.docker": return "Docker · \(name)"
        case "dirs_cleaner" where path.hasSuffix("/private/var/dirs_cleaner"): return "历史临时目录 · dirs_cleaner"
        default: return name
        }
    }
}

private struct FileInfo {
    let name: String
    let inode: UInt64
    let disk: Int64
    let logical: Int64
    let linked: Bool
    func row(in path: String, owners: [UInt64: String]) -> Row {
        let full = child(path, name)
        var size = Size()
        size.files = 1
        if !linked || owners[inode] == nil || owners[inode] == full {
            size.disk = disk
            size.logical = logical
        }
        return Row(path: full, inode: inode, folder: false, size: size, ranked: size)
    }
}
private final class Listing {
    var folders: [(String, UInt64)] = []
    var files: [FileInfo] = []
    var size = Size()
    init(_ path: String, _ device: dev_t, all: Bool) {
        let stats = enumerateItems(path, device, all, Unmanaged.passUnretained(self).toOpaque()) { ctx, name, item in
            let box = Unmanaged<Listing>.fromOpaque(ctx!).takeUnretainedValue()
            guard let name = String(validatingUTF8: name!) else {box.size.errors += 1; return}
            if item.folder {
                box.folders.append((name, item.inode))
            } else {
                box.files.append(.init(name: name, inode: item.inode, disk: item.allocated,
                                       logical: item.logical, linked: item.linked))
            }
        }
        size.disk = stats.allocated
        size.logical = stats.logical
        size.files = stats.files
        size.compressed = stats.compressed
        size.errors += stats.skipped + (stats.error == 0 ? 0 : 1)
    }
}

// Keep one node per folder. Ordinary files are materialized only in an open listing.
private final class Folder {
    let name: String
    let inode: UInt64
    var dirs: [Folder] = []
    var links: [FileInfo] = []
    var direct = Size()
    var total = Size()
    init(_ name: String, _ inode: UInt64) { self.name = name; self.inode = inode }
    func row(_ path: String) -> Row {
        Row(path: path, inode: inode, folder: true, size: total, ranked: total)
    }
}

public enum Scope: String, CaseIterable, Sendable {
    case level = "当前层", frontier = "逐层展开", all = "全部文件夹", marked = "已标记", skipped = "已跳过"
}
public struct Filter: Sendable {
    public var path: String
    public var scope: Scope = .level
    public var logical = false
    public var skipped: Set<String> = []
    public var marked: Set<String> = []
    public var opened: Set<String> = []
    public var search = ""
    public var limit = 250
    public init(path: String) { self.path = path }
}
public struct Page: Sendable {
    public var current: Row
    public var rows: [Row]
    public var count: Int
    public var plan: [Row]
    public var planBytes: Int64
    public var examples: [String]
    public var foldersRead: Int
    public var top: [Row]
    public var rootSize: Size
    public var primary: [Row]
}

public enum IndexError: LocalizedError {
    case missing(String)
    public var errorDescription: String? {
        switch self {case .missing(let path): return "目录已移动或无法读取  \(path)"}
    }
}

public actor DiskIndex {
    public nonisolated let root: String
    private var tree: Folder?
    private var device: dev_t = 0
    private var owners: [UInt64: String] = [:]
    private var examples: [String] = []
    private var foldersRead = 0
    private var progress: Progress?
    public init(root: String) { self.root = canonical(root) }

    private func load(_ dir: Folder, at path: String, reuse: Bool) throws {
        try Task.checkCancellation()
        let list = Listing(path, device, all: false)
        foldersRead += 1
        if foldersRead.isMultiple(of: 256) {progress?.completedUnitCount = Int64(foldersRead)}
        var previous: [String: Folder] = [:]
        if reuse { for f in dir.dirs { previous[f.name] = f } }
        var children: [Folder] = []
        children.reserveCapacity(list.folders.count)
        for (name, ino) in list.folders {
            if let old = previous[name], old.inode == ino { children.append(old); continue }
            let f = Folder(name, ino)
            try load(f, at: child(path, name), reuse: false)
            children.append(f)
        }
        dir.direct = list.size
        dir.links = list.files
        dir.dirs = children
    }

    // Ownership can move across sibling folders after a hard link is removed.
    // Fold the memory index again without walking unchanged files on disk.
    private func sum(_ dir: Folder, _ path: String) -> Size {
        var total = dir.direct
        if total.errors > 0 {
            if path.hasSuffix("/private/var/dirs_cleaner") {
                examples.insert(path,at:0)
                if examples.count > 24 {examples.removeLast()}
            } else if examples.count < 24 {examples.append(path)}
        }
        for f in dir.links where owners[f.inode] == nil {
            owners[f.inode] = child(path, f.name)
            total.disk += f.disk
            total.logical += f.logical
        }
        for sub in dir.dirs { total = total + sum(sub, child(path, sub.name)) }
        dir.total = total
        return total
    }
    private func fold(_ node: Folder) {
        owners.removeAll(keepingCapacity: true)
        examples.removeAll()
        _ = sum(node, root)
    }

    public func scan(progress: Progress? = nil) throws {
        self.progress = progress
        defer { self.progress = nil }
        var info = stat()
        guard lstat(root, &info) == 0, info.st_mode & S_IFMT == S_IFDIR else { throw IndexError.missing(root) }
        device = info.st_dev
        foldersRead = 0
        let node = Folder((root as NSString).lastPathComponent, info.st_ino)
        try load(node, at: root, reuse: false)
        fold(node)
        tree = node
    }
    private func folder(_ path: String) -> Folder? {
        guard contains(root, path), var dir = tree else { return nil }
        for part in path.dropFirst(root.count).split(separator: "/") {
            guard let next = dir.dirs.first(where: { $0.name == part }) else { return nil }
            dir = next
        }
        return dir
    }
    public func refresh(directories: Set<String>) throws {
        guard let tree else { return try scan() }
        var st = stat()
        guard lstat(root, &st) == 0, st.st_ino == tree.inode, st.st_dev == device else {return try scan()}
        foldersRead = 0
        var updated: Set<String> = []
        for var path in directories.filter({contains(root, $0)}).sorted(by: {$0.count < $1.count}) {
            while path != root && (folder(path) == nil || lstat(path, &st) != 0 || st.st_ino != folder(path)?.inode) {
                path = parent(path)
            }
            if let dir = folder(path), updated.insert(path).inserted {try load(dir, at: path, reuse: true)}
        }
        if foldersRead > 0 { fold(tree) }
    }

    private func files(_ path: String) -> [Row] {
        Listing(path, device, all: true).files.map { $0.row(in: path, owners: owners) }
    }

    public func page(_ filter: Filter) throws -> Page {
        guard let tree, let dir = folder(filter.path) else {throw IndexError.missing(filter.path)}
        var fileCache: [String: [Row]] = [:]
        func directFiles(_ path: String) -> [Row] {
            if let hit = fileCache[path] {return hit}
            let result = files(path)
            fileCache[path] = result
            return result
        }
        func resolve(_ path: String) -> Row? {
            if let node = folder(path) { return node.row(path) }
            guard folder(parent(path)) != nil else {return nil}
            return directFiles(parent(path)).first { $0.path == path }
        }
        let ignored = filter.skipped.compactMap(resolve)
        let selected = filter.marked.compactMap(resolve)
        let plan = selected.filter { r in !selected.contains { $0.path != r.path && contains($0.path, r.path) } }
        var deductions: [String: Size] = [:]
        for item in ignored where !ignored.contains(where: { $0.path != item.path && contains($0.path, item.path) }) {
            var p = item.path
            while p != root && contains(root, p) {
                p = parent(p)
                deductions[p] = (deductions[p] ?? Size()) + item.size
            }
        }
        func adjusted(_ r: Row) -> Row {
            var row = r
            row.ranked = row.size - (deductions[row.path] ?? Size())
            return row
        }
        func before(_ a: Row, _ b: Row) -> Bool {
            let x = a.ranked.value(filter.logical), y = b.ranked.value(filter.logical)
            return x == y ? a.path < b.path : x > y
        }
        var rows: [Row] = []
        var count = 0
        let limit = max(1, filter.limit)
        var worst: Row?
        func add(_ row: Row) {
            if !filter.search.isEmpty && !row.path.localizedCaseInsensitiveContains(filter.search)
                && !row.title.localizedCaseInsensitiveContains(filter.search) {return}
            count += 1
            if let worst, !before(row,worst) {return}
            rows.append(row)
            if rows.count >= limit * 3 {
                rows.sort(by: before)
                rows.removeLast(rows.count - limit)
                worst = rows.last
            }
        }
        var top: [Row] = []
        func walk(_ node: Folder, _ base: String) throws {
            try Task.checkCancellation()
            for f in node.dirs {
                let path = child(base, f.name)
                if filter.skipped.contains(path) {continue}
                let r = adjusted(f.row(path))
                if base == filter.path { top.append(r) }
                if filter.scope == .frontier && filter.opened.contains(path) {
                    try walk(f, path)
                } else {
                    add(r)
                    if filter.scope == .all {try walk(f, path)}
                }
            }
            if filter.scope != .all || base == filter.path {
                for r in directFiles(base) where !filter.skipped.contains(r.path) {
                    if base == filter.path {top.append(r)}
                    if filter.scope != .all {add(r)}
                }
            }
        }
        switch filter.scope {
        case .marked: selected.forEach(add)
        case .skipped: ignored.forEach(add)
        default:
            if !ignored.contains(where: {contains($0.path, filter.path)}) { try walk(dir, filter.path) }
        }
        if filter.scope == .marked || filter.scope == .skipped {
            top = dir.dirs.map {adjusted($0.row(child(filter.path,$0.name)))}.filter { !filter.skipped.contains($0.path) }
            top += directFiles(filter.path).filter { !filter.skipped.contains($0.path) }
        }
        rows.sort(by: before)
        top.sort(by: before)
        return Page(current: adjusted(dir.row(filter.path)), rows: Array(rows.prefix(limit)), count: count,
                    plan: plan, planBytes: plan.reduce(0) { $0 + $1.size.disk }, examples: examples,
                    foldersRead: foldersRead, top: Array(top.prefix(20)), rootSize:tree.total,
                    primary:tree.dirs.map {$0.row(child(root,$0.name))}.sorted {$0.size.disk > $1.size.disk})
    }
}
