import Foundation

public struct Review: Codable, Sendable {
    public var marked: Set<String> = []
    public var skipped: Set<String> = []
    public var goalGB = 50
    public var baseFree: Int64?
    public init() {}
    public mutating func mark(_ path: String) {
        if marked.remove(path) != nil {return}
        guard !skipped.contains(where: {contains($0,path) || contains(path,$0)}) else {return}
        marked.insert(path)
    }
    public mutating func skip(_ path: String) {
        if skipped.remove(path) != nil {return}
        guard !skipped.contains(where: {contains($0,path)}) else {return}
        skipped = skipped.filter {!contains(path,$0)}
        marked = marked.filter {!contains(path,$0) && !contains($0,path)}
        skipped.insert(path)
    }
}

public struct Sample: Codable, Sendable {
    public let date: Date
    public let root: String
    public let free: Int64
    public let threshold: Int
    public let size: Size
    public let largest: [String: Int64]
    public var low: Bool {free < Int64(threshold) * 1_000_000_000}

    public init(root: String, threshold: Int, page: Page, free: Int64) {
        self.date = Date()
        self.root = root
        self.threshold = threshold
        self.free = free
        self.size = page.current.size
        largest = Dictionary(page.top.map {($0.name,$0.size.disk)}, uniquingKeysWith: max)
    }
    public func growth(since last: Sample?) -> [(String, Int64)] {
        guard let last, last.root == root else {return []}
        return largest.compactMap { name, amount -> (String,Int64)? in
            guard let old = last.largest[name], old < amount else {return nil}
            return (name, amount-old)
        }.sorted {$0.1 > $1.1}
    }
}

public enum Storage {
    public static var directory: URL {
        if let path = ProcessInfo.processInfo.environment["YADC_STATE_DIR"] {
            return URL(fileURLWithPath:path)
        }
        return FileManager.default.urls(for: .applicationSupportDirectory,in:.userDomainMask)[0].appendingPathComponent("YADC")
    }
    public static func read<T: Decodable>(_ name: String, fallback: T) -> T {
        guard let data = try? Data(contentsOf:directory.appendingPathComponent(name)) else {return fallback}
        return (try? JSONDecoder().decode(T.self,from:data)) ?? fallback
    }
    public static func write<T: Encodable>(_ value: T, _ name: String) throws {
        try FileManager.default.createDirectory(at:directory,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
        let url = directory.appendingPathComponent(name)
        try JSONEncoder().encode(value).write(to:url,options:.atomic)
        try FileManager.default.setAttributes([.posixPermissions:0o600],ofItemAtPath:url.path)
    }
    public static func history(_ root: String) -> [Sample] {
        let items: [Sample] = read("history.json",fallback:[])
        return items.filter {$0.root == root}
    }
    public static func record(_ sample: Sample) throws {
        let items: [Sample] = read("history.json",fallback:[])
        try write(([sample]+items).prefix(90).map {$0},"history.json")
    }
}
