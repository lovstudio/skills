import Foundation

struct Input: Decodable {
    let action: String
    var path: String?
    var scope: String?
    var query: String?
    var logical: Bool?
    var opened: [String]?
    var foldersOnly: Bool?
    var preview: Bool?
    var paths: [String]?
    var enabled: Bool?
    var limit: Int?
    var goal: Int?
    var threshold: Int?
}
struct ResultPage: Encodable {
    let root: String, here: Row, rows: [Row], count: Int, plan: [Row], planBytes: Int64
    let top: [Row], examples: [String], primary: [Row], rootSize: Size
    let review: Review, history: [Sample], capacity: Int64, free: Int64, volumes: [String:Int64]
    let watching: Bool, version: Int, foldersRead: Int, partial: Bool
}

@MainActor final class Worker {
    var db: DiskIndex
    let root: String
    var review: Review
    var monitor: Watcher?
    var watching = false
    var pending = Set<String>()
    var recursive = Set<String>()
    var scheduled = false
    var partial = false
    var needsScan = false
    var busy = false
    var ready = false
    var version = 0
    var failure: String?
    var run: Task<Void,Never>?
    var volume: Volume
    var scan: ScanProgress?
    var lastCount = 0
    init(_ path: String) {
        db = DiskIndex(root:path)
        root = db.root
        volume = Volume(path:root)
        let prefs: [String: Review] = Storage.read("reviews.json",fallback:[:])
        review = prefs[root] ?? Review()
    }
    func start() {
        monitor = Watcher(root:root) { [weak self] updates, recursive, full in
            self?.pending.formUnion(updates)
            self?.recursive.formUnion(recursive)
            if full { self?.needsScan = true }
            self?.schedule()
        }
        watching = monitor?.start() ?? false
        update(true)
    }
    func schedule() {
        guard !scheduled, !busy, !pending.isEmpty || needsScan else {return}
        scheduled = true
        Task {
            try? await Task.sleep(nanoseconds: 1_000_000_000)
            scheduled = false
            if !busy && (!pending.isEmpty || needsScan) {update(needsScan || !ready)}
        }
    }
    func publish(_ snapshot: DiskIndex) {
        db = snapshot
        partial = true
        version += 1
    }
    func update(_ full: Bool) {
        if busy {needsScan = needsScan || full; return}
        let dirs = pending, rescan = recursive
        pending.removeAll()
        recursive.removeAll()
        needsScan = false
        busy = true
        failure = nil
        if full {scan = ScanProgress(root:root)}
        run = Task {
            defer {scan = nil; busy = false; version += 1; schedule()}
            do {
                // Queries retain their own revision even during a complete rescan.
                let next: DiskIndex
                if let progress = scan {
                    next = DiskIndex(root:root)
                    if ready {
                        try await next.scan(progress:progress)
                    } else {
                        try await next.scan(progress:progress) {snapshot in await self.publish(snapshot)}
                    }
                    let path = root
                    volume = await Task.detached {Volume(path:path,detail:true)}.value
                    lastCount = progress.saveCount()
                } else {
                    next = await db.fork()
                    try await next.refresh(directories:dirs,recursive:rescan)
                }
                db = next
                partial = false
                ready = true
            } catch {failure = error.localizedDescription}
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
            if let failure {throw Notice(failure)}
            struct Status: Encodable {
                let version, busy, ready, partial, progress: Int
                let indexing: ScanProgress.Snapshot?
            }
            let reading = scan?.snapshot()
            try send(Status(version:version, busy:busy ? 1:0, ready:ready ? 1:0,
                            partial:partial ? 1:0, progress:reading?.0 ?? lastCount, indexing:reading?.1))
            return
        }
        guard ready || (partial && input.action != "record") else { throw Notice(failure ?? "正在扫描") }
        let path = input.path ?? root
        guard contains(root,path), !(path as NSString).pathComponents.contains("..") else {throw Notice("路径超出本次范围")}
        if ["mark","skip","goal","reset"].contains(input.action) {
            if input.action == "mark" || input.action == "skip" {
                let targets = Set(input.paths ?? [path])
                guard !targets.isEmpty, targets.allSatisfy({$0 != root && contains(root,$0) && canonical($0) == $0})
                    else {throw Notice("请使用当前列表中的项目")}
                for target in targets.sorted() {
                    if input.action == "mark" {
                        if input.enabled != review.marked.contains(target) {review.mark(target)}
                    } else if input.enabled != review.skipped.contains(target) {review.skip(target)}
                }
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
            filter.foldersOnly = filter.scope == .frontier && input.foldersOnly == true
            filter.limit = max(1,min(filter.foldersOnly ? Int.max/3 : 5000,input.limit ?? 100))
            filter.skipped = review.skipped
            filter.marked = review.marked
            if input.preview == true {
                filter.scope = .level
                filter.foldersOnly = false
                filter.skipped = []
                filter.marked = []
            }
        } else if input.action != "record" || path != root {throw Notice("无效命令")}
        let revision = version, incomplete = partial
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
                        watching:watching,version:revision,foldersRead:p.foldersRead,partial:incomplete))
    }
}

@main enum Engine {
    @MainActor static func main() async {
        guard CommandLine.arguments.count == 2 else {exit(64)}
        // Cover races where a cloud directory becomes dataless after fstat.
        setiopolicy_np(IOPOL_TYPE_VFS_MATERIALIZE_DATALESS_FILES, IOPOL_SCOPE_PROCESS,
                       IOPOL_MATERIALIZE_DATALESS_FILES_OFF)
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
