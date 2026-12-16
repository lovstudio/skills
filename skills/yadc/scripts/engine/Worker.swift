import Foundation

struct Input: Decodable {
    let action: String
    var path: String?
    var scope: String?
    var query: String?
    var logical: Bool?
    var opened: [String]?
    var limit: Int?
    var goal: Int?
    var threshold: Int?
}
struct ResultPage: Encodable {
    let root: String, here: Row, rows: [Row], count: Int, plan: [Row], planBytes: Int64
    let top: [Row], examples: [String], primary: [Row], rootSize: Size
    let review: Review, history: [Sample], capacity: Int64, free: Int64, volumes: [String:Int64]
    let watching: Bool, version: Int, foldersRead: Int
}

@MainActor final class Worker {
    let db: DiskIndex
    let root: String
    var review: Review
    var monitor: Watcher?
    var watching = false
    var pending = Set<String>()
    var needsScan = false
    var busy = false
    var ready = false
    var version = 0
    var failure: String?
    var run: Task<Void,Never>?
    var volume: Volume
    let progress = Progress(totalUnitCount:-1)
    init(_ path: String) {
        db = DiskIndex(root:path)
        root = db.root
        volume = Volume(path:root)
        let prefs: [String: Review] = Storage.read("reviews.json",fallback:[:])
        review = prefs[root] ?? Review()
    }
    func start() {
        monitor = Watcher(root:root) { [weak self] updates, full in
            self?.pending.formUnion(updates)
            if full { self?.needsScan = true }
        }
        watching = monitor?.start() ?? false
        update(true)
    }
    func update(_ full: Bool) {
        if busy {needsScan = needsScan || full; return}
        let dirs = pending
        pending.removeAll()
        needsScan = false
        busy = true
        failure = nil
        if full {progress.completedUnitCount = 0}
        run = Task {
            defer {busy = false; version += 1}
            do {
                if full {
                    try await db.scan(progress:progress)
                    let path = root
                    volume = await Task.detached {Volume(path:path,detail:true)}.value
                } else {try await db.refresh(directories:dirs)}
                ready = true
            } catch {failure = error.localizedDescription;ready = false}
        }
    }
    func send<T: Encodable>(_ value:T) throws {
        var data = try JSONEncoder().encode(value)
        data.append(10)
        FileHandle.standardOutput.write(data)
    }
    func handle(_ input: Input) async throws {
        if input.action == "refresh" { update(true) }
        if input.action == "status" || input.action == "refresh" {
            if !busy && (!pending.isEmpty || needsScan) {update(needsScan)}
            if let failure {throw Notice(failure)}
            try send(["version":version,"busy":busy ? 1:0,"ready":ready ? 1:0,
                      "progress":Int(progress.completedUnitCount)])
            return
        }
        guard ready else { throw Notice(failure ?? "正在扫描") }
        let path = input.path ?? root
        guard contains(root,path), !(path as NSString).pathComponents.contains("..") else {throw Notice("路径超出本次范围")}
        if ["mark","skip","goal","reset"].contains(input.action) {
            if input.action == "mark" || input.action == "skip" {
                guard path != root, canonical(path) == path else {throw Notice("请使用当前列表中的项目")}
                if input.action == "mark" { review.mark(path) } else { review.skip(path) }
            }
            if input.action == "reset" {review.baseFree = nil}
            if let goal = input.goal {review.goalGB = min(100000,max(1,goal))}
            if review.baseFree == nil && input.action != "skip" {review.baseFree = Volume(path:root).free}
            var prefs:[String: Review] = Storage.read("reviews.json",fallback:[:])
            prefs[root] = review
            try Storage.write(prefs,"reviews.json")
            version += 1
            try send(["version":version])
            return
        }
        var filter = Filter(path:path)
        let scopes: [String:Scope] = ["level":.level,"all":.all,"open":.frontier,"marked":.marked,"skipped":.skipped]
        if input.action == "page" {
            filter.scope = scopes[input.scope ?? ""] ?? .level
            filter.search = input.query ?? ""
            filter.logical = input.logical ?? false
            filter.opened = Set(input.opened ?? [])
            filter.limit = max(1,min(5000,input.limit ?? 100))
            filter.skipped = review.skipped
            filter.marked = review.marked
        } else if input.action != "record" || path != root {throw Notice("无效命令")}
        let p = try await db.page(filter)
        volume.free = Volume(path:root).free
        if input.action == "record" {
            let sample = Sample(root:root,threshold:max(1,min(100000,input.threshold ?? 100)),page:p,free:volume.free)
            try Storage.record(sample)
            version += 1
            try send(sample)
            return
        }
        try send(ResultPage(root:root,here:p.current,rows:p.rows,count:p.count,plan:p.plan,planBytes:p.planBytes,
                        top:p.top,examples:p.examples,primary:Array(p.primary.prefix(12)),rootSize:p.rootSize,
                        review:review,history:Array(Storage.history(root).prefix(14)),capacity:volume.capacity,
                        free:volume.free,volumes:Dictionary(volume.otherVolumes,uniquingKeysWith:+),
                        watching:watching,version:version,foldersRead:p.foldersRead))
    }
}

@main enum Engine {
    @MainActor static func main() async {
        guard CommandLine.arguments.count == 2 else {exit(64)}
        let worker = Worker(CommandLine.arguments[1])
        worker.start()
        while let line = await Task.detached(operation: { readLine() }).value {
            do {
                let input = try JSONDecoder().decode(Input.self,from:Data(line.utf8))
                try await worker.handle(input)
            } catch {try? worker.send(["error":error.localizedDescription])}
        }
        worker.monitor?.stop()
    }
}
