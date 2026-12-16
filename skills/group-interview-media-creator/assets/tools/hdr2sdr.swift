// Decode a span of a video through AVFoundation, letting Apple's own tone mapping bring HLG down to BT.709 SDR,
// and write raw BGRA frames to stdout at a constant 30 fps.
//
//   hdr2sdr <input> <start_s> <duration_s> | ffmpeg -f rawvideo -pix_fmt bgra -s WxH -r 30 -i - ...
//
// Frames stay in coded orientation; the first stderr line is SIZE <w> <h>. Output frame n is the latest source frame at or
// before start + n/30, which is how a 29.97 fps source lands on the 30 fps grid.
// A span running past the end of the source exits non-zero instead of repeating the last frame: callers trust a window to
// hold real picture over its whole length.
import AVFoundation
import Foundation

func fail(_ message: String, _ code: Int32) -> Never {
    FileHandle.standardError.write((message + "\n").data(using: .utf8)!)
    exit(code)
}

let a = CommandLine.arguments
guard a.count >= 4, let start = Double(a[2]), let dur = Double(a[3]) else { fail("usage: hdr2sdr input start duration", 2) }
let asset = AVURLAsset(url: URL(fileURLWithPath: a[1]))
let sem = DispatchSemaphore(value: 0)
var vtrack: AVAssetTrack?
asset.loadTracks(withMediaType: .video) { tracks, _ in vtrack = tracks?.first; sem.signal() }
sem.wait()
guard let track = vtrack else { fail("no video track", 3) }
let reader = try AVAssetReader(asset: asset)
let pre = 0.5  // read from a little earlier so that a frame exists at or before the first target time
let t0 = max(0, start - pre)
reader.timeRange = CMTimeRange(start: CMTime(seconds: t0, preferredTimescale: 60000),
                               duration: CMTime(seconds: dur + (start - t0) + 0.5, preferredTimescale: 60000))
let settings: [String: Any] = [
    kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
    AVVideoColorPropertiesKey: [
        AVVideoColorPrimariesKey: AVVideoColorPrimaries_ITU_R_709_2,
        AVVideoTransferFunctionKey: AVVideoTransferFunction_ITU_R_709_2,
        AVVideoYCbCrMatrixKey: AVVideoYCbCrMatrix_ITU_R_709_2,
    ],
]
let out = AVAssetReaderTrackOutput(track: track, outputSettings: settings)
out.alwaysCopiesSampleData = false
reader.add(out)
guard reader.startReading() else { fail("reader failed: \(String(describing: reader.error))", 4) }

let fps = 30.0
let total = Int((dur * fps).rounded())
let tailHold = 2.0 / fps  // after the last sample, hold no longer than that frame's own display time plus a rounding margin
var emitted = 0
var held: Data? = nil
var heldPts = -Double.infinity
var w = 0, h = 0
let so = FileHandle.standardOutput

func frameData(_ pb: CVPixelBuffer) -> Data {
    CVPixelBufferLockBaseAddress(pb, .readOnly)
    defer { CVPixelBufferUnlockBaseAddress(pb, .readOnly) }
    let width = CVPixelBufferGetWidth(pb), height = CVPixelBufferGetHeight(pb), bpr = CVPixelBufferGetBytesPerRow(pb)
    let base = CVPixelBufferGetBaseAddress(pb)!.assumingMemoryBound(to: UInt8.self)
    if w == 0 { w = width; h = height; FileHandle.standardError.write("SIZE \(w) \(h)\n".data(using: .utf8)!) }
    var d = Data(capacity: width * height * 4)
    for y in 0..<height { d.append(base + y * bpr, count: width * 4) }
    return d
}

while emitted < total, let sb = out.copyNextSampleBuffer() {
    guard let pb = CMSampleBufferGetImageBuffer(sb) else { continue }
    let pts = CMSampleBufferGetPresentationTimeStamp(sb).seconds
    let data = frameData(pb)
    // Every target time before this sample's pts belongs to the frame held so far.
    while emitted < total, let hd = held, start + Double(emitted) / fps < pts - 1e-6 {
        so.write(hd); emitted += 1
    }
    held = data
    heldPts = pts
}
if reader.status == .failed { fail("reader failed after \(emitted) frames: \(String(describing: reader.error))", 5) }
while emitted < total, let hd = held, start + Double(emitted) / fps < heldPts + tailHold { so.write(hd); emitted += 1 }
FileHandle.standardError.write("EMITTED \(emitted)\n".data(using: .utf8)!)
if emitted < total { fail("source ended early: \(emitted) of \(total) frames", 6) }
