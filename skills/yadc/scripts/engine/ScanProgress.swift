import CryptoKit
import Foundation
import os

// A listing can block on a cloud-backed directory. Status must not wait for the index actor.
final class ScanProgress: Sendable {
    struct Snapshot: Encodable {
        let directory: String?
        let elapsed: Int
        let foldersPerSecond: Double?
        let previousFolders: Int?
        let estimatedPercent: Int?
        let remainingSeconds: Int?
    }

    private let position: OSAllocatedUnfairLock<(directory: String?, count: Int)>
    private let start = ProcessInfo.processInfo.systemUptime
    private let cache: String
    private let previous: Int?
    @MainActor private var samples: [(time: Double, count: Int)] = [(0, 0)]

    init(root: String) {
        position = OSAllocatedUnfairLock(initialState: (root, 0))
        let key = SHA256.hash(data: Data(root.utf8)).map { String(format: "%02x", $0) }.joined()
        cache = "folders-" + key + ".json"
        let count = Storage.read(cache, fallback: 0)
        previous = count > 0 ? count : nil
    }

    func report(_ directory: String?, completed: Int) {
        position.withLock { $0 = (directory, completed) }
    }

    func saveCount() -> Int {
        let count = position.withLock { $0.count }
        // A missing estimate must never invalidate an otherwise usable index.
        if count != previous { try? Storage.write(count, cache) }
        return count
    }

    @MainActor func snapshot() -> (Int, Snapshot) {
        let (directory, count) = position.withLock { $0 }
        let elapsed = ProcessInfo.processInfo.systemUptime - start
        // Keep a short window, irrespective of how often clients poll.
        while samples.count > 1 && elapsed - samples[1].time >= 5 { samples.removeFirst() }
        let interval = elapsed - samples[0].time
        let rate = interval >= 0.5 ? Double(count - samples[0].count) / interval : nil
        if elapsed - samples.last!.time >= 0.25 { samples.append((elapsed, count)) }
        var percent: Int?, remaining: Int?
        if let previous, count < previous, directory != nil {
            percent = Int(100 * Double(count) / Double(previous))
            if let rate, rate > 0, elapsed >= 1 {
                remaining = Int(ceil(Double(previous - count) / rate))
            }
        }
        return (count, Snapshot(directory:directory, elapsed:Int(elapsed), foldersPerSecond:rate,
                                previousFolders:previous, estimatedPercent:percent, remainingSeconds:remaining))
    }
}
