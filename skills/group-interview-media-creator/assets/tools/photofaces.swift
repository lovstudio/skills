// Detect faces in photos with Apple Vision. Prints JSON: {"name": [[x0,y0,x1,y1,conf], ...]}, with coordinates in 0-1 on the
// image after its EXIF orientation is applied, origin top left.
//
//   photofaces <image> [<image> ...]
import Foundation
import Vision
import ImageIO

var out: [String: [[Double]]] = [:]
for path in CommandLine.arguments.dropFirst() {
    let url = URL(fileURLWithPath: path)
    guard let src = CGImageSourceCreateWithURL(url as CFURL, nil),
          let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
        // A skipped photo must not read as a photo without faces: the privacy boxes are built from this output.
        FileHandle.standardError.write("cannot read image: \(path)\n".data(using: .utf8)!)
        exit(3)
    }
    let props = CGImageSourceCopyPropertiesAtIndex(src, 0, nil) as? [CFString: Any]
    let o = (props?[kCGImagePropertyOrientation] as? UInt32).flatMap { CGImagePropertyOrientation(rawValue: $0) } ?? .up
    let req = VNDetectFaceRectanglesRequest()
    try VNImageRequestHandler(cgImage: img, orientation: o, options: [:]).perform([req])
    let name = url.deletingPathExtension().lastPathComponent
    out[name] = (req.results ?? []).map { r in
        let b = r.boundingBox
        return [b.minX, 1 - b.maxY, b.maxX, 1 - b.minY, Double(r.confidence)].map { ($0 * 1000).rounded() / 1000 }
    }
}
let data = try JSONSerialization.data(withJSONObject: out, options: [.sortedKeys])
FileHandle.standardOutput.write(data)
