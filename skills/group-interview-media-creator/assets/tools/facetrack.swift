// Detect faces over a span of a video with Apple Vision, printing one JSON line per sampled frame:
//   {"t":seconds,"faces":[[x,y,w,h,conf],...]}
// Coordinates are pixels in display orientation (the track's rotation applied), origin top left.
//
//   facetrack <input> <start_s> <duration_s> [samples_per_second=10]
import AVFoundation
import Vision
import Foundation

func fail(_ message: String, _ code: Int32) -> Never {
    FileHandle.standardError.write((message + "\n").data(using: .utf8)!)
    exit(code)
}

let a = CommandLine.arguments
guard a.count >= 4, let start = Double(a[2]), let dur = Double(a[3]) else { fail("usage: facetrack input start duration [fps]", 2) }
let step = 1.0 / (a.count >= 5 ? Double(a[4])! : 10.0)
let asset = AVURLAsset(url: URL(fileURLWithPath: a[1]))
let sem = DispatchSemaphore(value: 0)
var vt: AVAssetTrack?
var transform = CGAffineTransform.identity
asset.loadTracks(withMediaType: .video) { t, _ in vt = t?.first; sem.signal() }
sem.wait()
guard let track = vt else { fail("no video track", 3) }
Task {
    transform = (try? await track.load(.preferredTransform)) ?? .identity
    sem.signal()
}
sem.wait()

// Vision wants the rotation that makes the coded buffer upright, and the box comes back in that upright frame.
let orientation: CGImagePropertyOrientation
let swapsSides: Bool
switch (transform.a, transform.b, transform.c, transform.d) {
case (0, 1, -1, 0): orientation = .right; swapsSides = true
case (0, -1, 1, 0): orientation = .left; swapsSides = true
case (-1, 0, 0, -1): orientation = .down; swapsSides = false
default: orientation = .up; swapsSides = false
}

let reader = try AVAssetReader(asset: asset)
reader.timeRange = CMTimeRange(start: CMTime(seconds: start, preferredTimescale: 60000), duration: CMTime(seconds: dur, preferredTimescale: 60000))
let out = AVAssetReaderTrackOutput(track: track, outputSettings: [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_420YpCbCr8BiPlanarFullRange])
out.alwaysCopiesSampleData = false
reader.add(out)
guard reader.startReading() else { fail("reader failed: \(String(describing: reader.error))", 4) }
var next = start
while let sb = out.copyNextSampleBuffer() {
    let pts = CMSampleBufferGetPresentationTimeStamp(sb).seconds
    if pts + 1e-6 < next { continue }
    next += step
    guard let pb = CMSampleBufferGetImageBuffer(sb) else { continue }
    let codedW = Double(CVPixelBufferGetWidth(pb)), codedH = Double(CVPixelBufferGetHeight(pb))
    let W = swapsSides ? codedH : codedW, H = swapsSides ? codedW : codedH
    let req = VNDetectFaceRectanglesRequest()
    let h = VNImageRequestHandler(cvPixelBuffer: pb, orientation: orientation, options: [:])
    do { try h.perform([req]) } catch { FileHandle.standardError.write("vision failed at \(pts): \(error)\n".data(using: .utf8)!) }
    var faces: [[Double]] = []
    for o in req.results ?? [] {
        let b = o.boundingBox  // normalized, origin bottom left, already in display orientation
        faces.append([ (b.minX * W).rounded(), ((1 - b.maxY) * H).rounded(), (b.width * W).rounded(), (b.height * H).rounded(), Double(o.confidence) ])
    }
    let line = "{\"t\":\(String(format: "%.3f", pts)),\"faces\":\(faces)}\n"
    FileHandle.standardOutput.write(line.data(using: .utf8)!)
}
if reader.status == .failed { fail("reader failed: \(String(describing: reader.error))", 5) }
