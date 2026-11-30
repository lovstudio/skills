// Read-only: decode QR codes in a rendered page image and compare with the source QR assets.
// Prints only the payload's scheme, host and length, never the full payload.
import AppKit
import Foundation
import Vision

func decode(_ path: String) -> [String] {
    guard let img = NSImage(contentsOfFile: path),
          let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else { return [] }
    let req = VNDetectBarcodesRequest()
    req.symbologies = [.qr]
    let handler = VNImageRequestHandler(cgImage: cg, options: [:])
    do { try handler.perform([req]) } catch { return [] }
    return (req.results ?? []).compactMap { $0.payloadStringValue }
}

func summary(_ s: String) -> String {
    if let u = URL(string: s), let h = u.host { return "\(u.scheme ?? "?")://\(h)/… (\(s.count) chars)" }
    return "non-URL payload (\(s.count) chars)"
}

let args = Array(CommandLine.arguments.dropFirst())
let pagePath = args[0]
let page = decode(pagePath)
print("\((pagePath as NSString).lastPathComponent): \(page.count) QR code(s)")
for p in page { print("  " + summary(p)) }
for a in args.dropFirst() {
    let src = decode(a)
    let ok = !src.isEmpty && src.allSatisfy { page.contains($0) }
    print("\((a as NSString).lastPathComponent): source decodes \(src.count), same payload on the page: \(ok)")
}
