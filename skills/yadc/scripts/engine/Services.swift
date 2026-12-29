import Foundation
import CoreServices

public func bytes(_ value: Int64) -> String {
    let units = ["B", "KB", "MB", "GB", "TB", "PB"]
    var n = Double(value)
    var i = 0
    while abs(n) >= 1000 && i < units.count - 1 {n /= 1000; i += 1}
    return String(format: i == 0 ? "%.0f %@" : "%.2f %@", n, units[i])
}

public struct Notice: LocalizedError {
    let message: String
    public init(_ message: String) {self.message = message}
    public var errorDescription: String? { message }
}

public struct Command {
    public static func run(_ binary: String, _ args: [String], input: Data? = nil, captureErrors: Bool = false) throws -> (Int32,Data) {
        let job = Process()
        job.executableURL = URL(fileURLWithPath: binary)
        job.arguments = args
        let out = Pipe()
        let pipe = Pipe()
        job.standardOutput = out
        job.standardError = captureErrors ? out : FileHandle.nullDevice
        job.standardInput = pipe
        try job.run()
        if let input { try pipe.fileHandleForWriting.write(contentsOf: input) }
        try pipe.fileHandleForWriting.close()
        let data = out.fileHandleForReading.readDataToEndOfFile()
        job.waitUntilExit()
        return (job.terminationStatus, data)
    }
}

public struct Volume: Sendable {
    public var capacity: Int64 = 0
    public var free: Int64 = 0
    public var otherVolumes: [(String, Int64)] = []
    public var used: Int64 {max(0,capacity-free)}
    public func difference(_ size: Size) -> Int64 {
        used - size.disk - otherVolumes.reduce(0) {$0 + $1.1}
    }
    public init(path: String, detail: Bool = false) {
        var fs = statfs()
        guard statfs(path, &fs) == 0 else {return}
        capacity = Int64(fs.f_blocks) * Int64(fs.f_bsize)
        free = Int64(fs.f_bavail) * Int64(fs.f_bsize)
        guard detail else {return}
        typealias Dict = [String: Any]
        func plist(_ args: [String]) -> Dict? {
            guard let (code, data) = try? Command.run("/usr/sbin/diskutil",args), code == 0 else {return nil}
            return try? PropertyListSerialization.propertyList(from: data, format: nil) as? Dict
        }
        let mount = withUnsafeBytes(of: fs.f_mntonname) {String(decoding: $0.prefix(while: {$0 != 0}), as: UTF8.self)}
        guard let info = plist(["info","-plist",mount]), let id = info["APFSContainerReference"] as? String,
              let volumes = plist(["apfs","list","-plist"])?["Containers"] as? [Dict],
              let container = volumes.first(where: { ($0["ContainerReference"] as? String) == id }),
              let parts = container["Volumes"] as? [Dict] else {return}
        let names = ["System":"系统卷","VM":"虚拟内存","Preboot":"预启动卷","Recovery":"恢复卷","Update":"更新卷","Data":"数据卷"]
        for v in parts {
            guard let vID = v["DeviceIdentifier"] as? String, let device = info["DeviceIdentifier"] as? String,
                  device != vID, !device.hasPrefix(vID + "s"), let used = v["CapacityInUse"] as? Int64 else {continue}
            let role = (v["Roles"] as? [String])?.first ?? ""
            otherVolumes.append((names[role] ?? (v["Name"] as? String ?? "其他卷"),used))
        }
    }
}

public final class Watcher {
    private var stream: FSEventStreamRef?
    private let root: String
    private let changed: (Set<String>,Set<String>,Bool,Bool,UInt64) -> Void
    public init(root: String, changed: @escaping (Set<String>,Set<String>,Bool,Bool,UInt64) -> Void) {
        self.root = root
        self.changed = changed
    }
    public func start(since: UInt64? = nil) -> Bool {
        var ctx = FSEventStreamContext(version: 0, info: Unmanaged.passUnretained(self).toOpaque(),
                                       retain: nil, release: nil, copyDescription: nil)
        let options = kFSEventStreamCreateFlagFileEvents | kFSEventStreamCreateFlagWatchRoot |
            (since == nil ? 0 : kFSEventStreamCreateFlagFullHistory)
        guard let s = FSEventStreamCreate(nil, { _, pointer, n, paths, flags, ids in
            guard let pointer else {return}
            let owner = Unmanaged<Watcher>.fromOpaque(pointer).takeUnretainedValue()
            let list = paths.assumingMemoryBound(to: UnsafePointer<CChar>.self)
            var updates = Set<String>()
            var recursive = Set<String>()
            var full = false, done = false
            var cursor: UInt64 = 0
            for i in 0..<n {
                let mask = Int(flags[i])
                if mask & (kFSEventStreamEventFlagRootChanged | kFSEventStreamEventFlagEventIdsWrapped |
                           kFSEventStreamEventFlagUserDropped | kFSEventStreamEventFlagKernelDropped) != 0 {
                    full = true
                }
                if mask & kFSEventStreamEventFlagHistoryDone != 0 { done = true; continue }
                cursor = max(cursor,ids[i])
                var path = String(cString: list[i])
                if owner.root == dataRoot && !contains(dataRoot, path) {path = dataRoot + path}
                if contains(owner.root, path) {
                    if mask & kFSEventStreamEventFlagMustScanSubDirs != 0 {
                        if path == owner.root {full = true} else {recursive.insert(path)}
                    }
                    updates.insert(path == owner.root ? path : parent(path))
                    // Older history can contain directory-level notifications only.
                    if mask & kFSEventStreamEventFlagItemRemoved == 0 &&
                       mask & (kFSEventStreamEventFlagItemIsFile | kFSEventStreamEventFlagItemIsSymlink) == 0 {
                        updates.insert(path)
                    }
                }
            }
            if !updates.isEmpty || full || done {owner.changed(updates,recursive,full,done,cursor)}
        }, &ctx, [root] as CFArray, since ?? FSEventStreamEventId(kFSEventStreamEventIdSinceNow), 1.0,
            FSEventStreamCreateFlags(options)) else {return false}
        stream = s
        FSEventStreamSetDispatchQueue(s, .main)
        return FSEventStreamStart(s)
    }
    public func stop() {
        if let s = stream {
            FSEventStreamStop(s)
            FSEventStreamInvalidate(s)
            FSEventStreamRelease(s)
            stream = nil
        }
    }
    deinit {stop()}
}
