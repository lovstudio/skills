// Read-only: search the PDF text layer with PDFKit (the engine behind Preview) for a few key terms.
import Foundation
import PDFKit

let args = Array(CommandLine.arguments.dropFirst())
guard let doc = PDFDocument(url: URL(fileURLWithPath: args[0])) else {
    print("cannot open pdf")
    exit(1)
}
print("pages \(doc.pageCount)")
for term in args.dropFirst() {
    let hits = doc.findString(term, withOptions: [])
    let pages = Set(hits.compactMap { sel -> Int? in
        guard let p = sel.pages.first else { return nil }
        return doc.index(for: p) + 1
    }).sorted()
    print("\(term): \(hits.count) hit(s) on pages \(pages)")
}
