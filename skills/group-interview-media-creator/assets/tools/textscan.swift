// Recognize text in images with Apple Vision. Prints one JSON line per image, in argument order:
//   {"file": "<path>", "items": [{"text": "...", "box": [x0, y0, x1, y1], "conf": 0.98}]}
// with coordinates in 0-1 on the image after its EXIF orientation is applied, origin top left.
//
//   textscan <image> [<image> ...]
import Foundation
import Vision
import ImageIO

for path in CommandLine.arguments.dropFirst() {
    let url = URL(fileURLWithPath: path)
    guard let src = CGImageSourceCreateWithURL(url as CFURL, nil),
          let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
        // A skipped frame must not read as a frame without text: the scan is only worth anything if it saw every one.
        FileHandle.standardError.write("cannot read image: \(path)\n".data(using: .utf8)!)
        exit(3)
    }
    let props = CGImageSourceCopyPropertiesAtIndex(src, 0, nil) as? [CFString: Any]
    let o = (props?[kCGImagePropertyOrientation] as? UInt32).flatMap { CGImagePropertyOrientation(rawValue: $0) } ?? .up
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.recognitionLanguages = ["zh-Hans", "en-US"]
    try VNImageRequestHandler(cgImage: img, orientation: o, options: [:]).perform([req])
    var items: [[String: Any]] = []
    for r in req.results ?? [] {
        guard let best = r.topCandidates(1).first else { continue }
        let b = r.boundingBox
        items.append(["text": best.string,
                      "box": [b.minX, 1 - b.maxY, b.maxX, 1 - b.minY].map { ($0 * 10000).rounded() / 10000 },
                      "conf": (Double(best.confidence) * 1000).rounded() / 1000])
    }
    let line = try JSONSerialization.data(withJSONObject: ["file": path, "items": items], options: [.sortedKeys])
    FileHandle.standardOutput.write(line)
    FileHandle.standardOutput.write("\n".data(using: .utf8)!)
}
