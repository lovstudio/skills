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
    public var hasChildren: Bool? = nil
    public var expanded: Bool? = nil
    public var pending = false
    public var cloudOnly = false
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

struct FileInfo: Sendable {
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
    var cloudOnly = false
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
        cloudOnly = stats.error == ENODATA
        size.disk = stats.allocated
        size.logical = stats.logical
        size.files = stats.files
        size.compressed = stats.compressed
        size.errors += stats.skipped + (stats.error == 0 ? 0 : 1)
    }
}

// Keep one node per folder. Ordinary files are materialized only in an open listing.
// Value semantics keep a published tree immutable. Array buffers for untouched
// subtrees are shared when a new revision is built on a background actor.
struct Folder: Sendable {
    let name: String
    let inode: UInt64
    var dirs: [Folder] = []
    var links: [FileInfo] = []
    var direct = Size()
    var total = Size()
    var dirty = true
    var hasLinks = false
    var pending = false
    var cloudOnly = false
    init(_ name: String, _ inode: UInt64) { self.name = name; self.inode = inode }
    func row(_ path: String) -> Row {
        Row(hasChildren: !dirs.isEmpty, pending:pending, cloudOnly:cloudOnly, path: path, inode: inode, folder: true, size: total, ranked: total)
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
    public var foldersOnly = false
    public var showParents = false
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
    var readCount: Int { foldersRead }
    private var progress: ScanProgress?
    public init(root: String) { self.root = canonical(root) }

    private init(root: String, device: dev_t, tree: Folder, owners: [UInt64:String], examples: [String], count: Int) {
        self.root = root
        self.device = device
        self.tree = tree
        self.owners = owners
        self.examples = examples
        self.foldersRead = count
    }

    private func snapshot(_ node: Folder) -> DiskIndex {
        DiskIndex(root:root,device:device,tree:node,owners:owners,examples:examples,count:foldersRead)
    }

    func fork() -> DiskIndex {
        guard let tree else {return DiskIndex(root:root)}
        return snapshot(tree)
    }

    func restore(_ checkpoint: Checkpoint) {
        device = checkpoint.identity.device
        var node = checkpoint.tree
        _ = sum(&node,root)
        tree = node
    }

    func save(_ identity: Checkpoint.Identity, cursor: UInt64, folders: Int) throws -> Int {
        guard let tree else { throw Checkpoint.Failure.invalid }
        return try Checkpoint.save(tree,identity:identity,cursor:cursor,folders:folders)
    }

    private func load(_ dir: inout Folder, at path: String, reuse: Bool) throws {
        try Task.checkCancellation()
        progress?.report(path, completed:foldersRead)
        let list = Listing(path, device, all: false)
        foldersRead += 1
        var previous: [String: Folder] = [:]
        if reuse { for f in dir.dirs { previous[f.name] = f } }
        var children: [Folder] = []
        children.reserveCapacity(list.folders.count)
        for (name, ino) in list.folders {
            if let old = previous[name], old.inode == ino { children.append(old); continue }
            var f = Folder(name, ino)
            try load(&f, at: child(path, name), reuse: false)
            children.append(f)
        }
        dir.direct = list.size
        dir.cloudOnly = list.cloudOnly
        dir.links = list.files
        dir.dirs = children
        dir.dirty = true
    }

    // Ownership can move across sibling folders after a hard link is removed.
    // Revisit only affected paths, hard-link owners and unreadable branches.
    private func sum(_ dir: inout Folder, _ path: String) -> Size {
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
        dir.hasLinks = !dir.links.isEmpty
        for i in dir.dirs.indices {
            if dir.dirs[i].dirty || dir.dirs[i].hasLinks || dir.dirs[i].total.errors > 0 {
                let sub = child(path, dir.dirs[i].name)
                total = total + sum(&dir.dirs[i], sub)
            } else {total = total + dir.dirs[i].total}
            dir.hasLinks = dir.hasLinks || dir.dirs[i].hasLinks
        }
        dir.dirty = false
        dir.total = total
        return total
    }

    func scan(progress: ScanProgress? = nil, preview: (@Sendable (DiskIndex) async -> Void)? = nil) async throws {
        self.progress = progress
        defer { self.progress = nil }
        var info = stat()
        guard lstat(root, &info) == 0, info.st_mode & S_IFMT == S_IFDIR else { throw IndexError.missing(root) }
        device = info.st_dev
        foldersRead = 1
        owners.removeAll()
        examples.removeAll()
        var node = Folder((root as NSString).lastPathComponent, info.st_ino)
        let listing = Listing(root, device, all:false)
        progress?.report(root, completed:foldersRead)
        node.direct = listing.size
        node.cloudOnly = listing.cloudOnly
        node.links = listing.files
        _ = sum(&node,root)
        node.dirs = listing.folders.map { name, ino in
            var entry = Folder(name,ino)
            entry.pending = true
            return entry
        }
        if let preview {await preview(snapshot(node))}
        var last = ProcessInfo.processInfo.systemUptime
        for i in node.dirs.indices {
            let path = child(root,node.dirs[i].name)
            var branch = node.dirs[i]
            try load(&branch,at:path,reuse:false)
            progress?.report(path, completed:foldersRead)
            node.total = node.total + sum(&branch,path)
            branch.pending = false
            node.dirs[i] = branch
            node.hasLinks = node.hasLinks || branch.hasLinks
            let now = ProcessInfo.processInfo.systemUptime
            if let preview, now-last >= 0.25 || i == 0 {
                await preview(snapshot(node))
                last = now
            }
        }
        progress?.report(nil, completed:foldersRead)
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
    private func revise(_ dir: inout Folder, _ parts: ArraySlice<Substring>, _ path: String, _ recursive: Bool) throws {
        guard let next = parts.first else {return try load(&dir,at:path,reuse:!recursive)}
        guard let i = dir.dirs.firstIndex(where: {$0.name == next}) else {return}
        dir.dirty = true
        try revise(&dir.dirs[i],parts.dropFirst(),path,recursive)
    }

    public func refresh(directories: Set<String>, recursive: Set<String> = []) async throws {
        guard var draft = tree else { throw Checkpoint.Failure.changed }
        var st = stat()
        guard lstat(root, &st) == 0, st.st_ino == draft.inode, st.st_dev == device else {throw Checkpoint.Failure.changed}
        foldersRead = 0
        var updated: Set<String> = []
        for var path in directories.union(recursive).filter({contains(root, $0)}).sorted(by: {$0.count < $1.count}) {
            while path != root && (lstat(path, &st) != 0 || st.st_ino != folder(path)?.inode) {
                path = parent(path)
            }
            if updated.insert(path).inserted {
                try revise(&draft,path.dropFirst(root.count).split(separator:"/")[...],path,recursive.contains(path))
            }
        }
        if foldersRead > 0 {
            owners.removeAll()
            examples.removeAll()
            _ = sum(&draft,root)
            tree = draft
        }
    }

    private func files(_ path: String) -> [Row] {
        Listing(path, device, all: true).files.map { $0.row(in: path, owners: owners) }
    }

    public func page(_ filter: Filter) throws -> Page {
        guard let tree, var dir = folder(filter.path) else {throw IndexError.missing(filter.path)}
        var fileCache: [String: [Row]] = [:]
        if dir.pending {
            // A preview can show direct contents before the branch has finished.
            let list = Listing(filter.path, device, all:true)
            fileCache[filter.path] = list.files.map {$0.row(in:filter.path,owners:owners)}
            dir.dirs = list.folders.map {name,ino in
                var entry = Folder(name,ino)
                entry.pending = true
                return entry
            }
            dir.total.errors = list.size.errors
            dir.cloudOnly = list.cloudOnly
        }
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
            if a.pending != b.pending {return !a.pending}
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
                if base == filter.path && !filter.foldersOnly { top.append(r) }
                if filter.scope == .frontier && filter.opened.contains(path) && (!filter.foldersOnly || !f.dirs.isEmpty) {
                    if filter.foldersOnly && filter.showParents {
                        var expanded = r
                        expanded.expanded = true
                        add(expanded)
                    }
                    try walk(f, path)
                } else {
                    add(r)
                    if filter.scope == .all {try walk(f, path)}
                }
            }
            if !filter.foldersOnly && (filter.scope != .all || base == filter.path) {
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
        if filter.foldersOnly {top = Array(rows.prefix(20))}
        top.sort(by: before)
        return Page(current: adjusted(dir.row(filter.path)), rows: Array(rows.prefix(limit)), count: count,
                    plan: plan, planBytes: plan.reduce(0) { $0 + $1.size.disk }, examples: examples,
                    foldersRead: foldersRead, top: Array(top.prefix(20)), rootSize:tree.total,
                    primary:tree.dirs.map {$0.row(child(root,$0.name))}.sorted {$0.size.disk > $1.size.disk})
    }
}
