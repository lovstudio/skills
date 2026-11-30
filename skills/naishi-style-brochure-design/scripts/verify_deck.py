#!/usr/bin/env python3
"""Read-only checks on a finished deck: PPTX structure, embedded media metadata, PDF text layer,
required keywords, and content that must not appear in an outward-facing deck.

Usage:
  python3 verify_deck.py deck.pptx deck.pdf [--deny deny-words.txt] [--require 词 ...] [--json]

- Structure: slide, notes and media counts, canvas size, native text runs, pictures,
  full-page pictures, slides with video.
- Metadata: embedded images must not carry EXIF; embedded videos must not carry a location tag.
- PDF: page count, page size, text volume, radical code points (should be 0), pages per keyword.
- Sweep: email addresses, mainland mobile numbers and "@" are always reported; a deny list
  (one word per line, # for comments) adds internal names. Keep the deny list outside the
  delivered folder, because it usually contains internal names.
"""
import argparse
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
NS = {'a': A, 'p': P}


def num(name):
    return int(re.search(r'(\d+)\.xml$', name).group(1))


def texts(xml):
    root = ET.fromstring(xml)
    return ''.join(t.text or '' for t in root.iter('{%s}t' % A))


def check(pptx_path, pdf_path, deny, keywords):
    out = {}
    z = zipfile.ZipFile(pptx_path)
    names = z.namelist()
    slides = sorted([n for n in names if re.fullmatch(r'ppt/slides/slide\d+\.xml', n)], key=num)
    notes = sorted([n for n in names if re.fullmatch(r'ppt/notesSlides/notesSlide\d+\.xml', n)], key=num)
    media = [n for n in names if n.startswith('ppt/media/')]
    pres = ET.fromstring(z.read('ppt/presentation.xml'))
    sz = pres.find('p:sldSz', NS)
    cx, cy = int(sz.get('cx')), int(sz.get('cy'))

    slide_text = {}
    text_runs = pic_total = full_page = 0
    video_slides = []
    for n in slides:
        xml = z.read(n)
        root = ET.fromstring(xml)
        i = num(n)
        slide_text[i] = texts(xml)
        text_runs += sum(1 for _ in root.iter('{%s}t' % A))
        for pic in root.iter('{%s}pic' % P):
            pic_total += 1
            ext = pic.find('p:spPr/a:xfrm/a:ext', NS)
            if ext is not None and int(ext.get('cx')) >= 0.98 * cx and int(ext.get('cy')) >= 0.98 * cy:
                full_page += 1
        if b'videoFile' in xml:
            video_slides.append(i)
    note_text = {num(n): texts(z.read(n)) for n in notes}

    exif, loc = [], []
    for n in media:
        data = z.read(n)
        low = n.lower()
        if low.endswith(('.jpg', '.jpeg')) and b'Exif\x00\x00' in data:
            exif.append(n)
        if low.endswith('.png') and b'eXIf' in data:
            exif.append(n)
        if low.endswith(('.mp4', '.mov', '.m4v')) and (b'ISO6709' in data or b'\xa9xyz' in data):
            loc.append(n)
    out['pptx'] = {
        'slides': len(slides), 'notes': len(notes), 'media': len(media),
        'size_in': [round(cx / 914400, 2), round(cy / 914400, 2)],
        'text_runs': text_runs, 'pictures': pic_total, 'full_page_pictures': full_page,
        'video_slides': video_slides, 'exif': exif, 'video_location': loc,
    }

    from pypdf import PdfReader

    r = PdfReader(pdf_path)
    pages = [re.sub(r'\s+', '', p.extract_text() or '') for p in r.pages]
    box = r.pages[0].mediabox
    alltext = ''.join(pages)
    rad = sum(1 for ch in alltext if 0x2E80 <= ord(ch) <= 0x2FDF)
    out['pdf'] = {'pages': len(pages), 'size_pt': [round(float(box.width)), round(float(box.height))],
                  'text_chars': len(alltext), 'radicals': rad}
    out['keywords'] = {kw: [i + 1 for i, t in enumerate(pages) if re.sub(r'\s+', '', kw) in t] for kw in keywords}

    email = re.compile(r'[\w.+-]+@[\w-]+\.[\w.-]+')
    phone = re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)')
    sources = {'pdf': dict(enumerate(pages, 1)),
               'pptx slides': {i: re.sub(r'\s+', '', t) for i, t in slide_text.items()},
               'pptx notes': {i: re.sub(r'\s+', '', t) for i, t in note_text.items()}}
    out['deny_words'] = len(deny)
    out['sweep'] = {}
    for label, per in sources.items():
        hits = []
        for i, t in sorted(per.items()):
            for w in deny:
                if w in t:
                    hits.append(f'{i}:{w}')
            if email.search(t):
                hits.append(f'{i}:email')
            if phone.search(t):
                hits.append(f'{i}:phone')
            if '@' in t:
                hits.append(f'{i}:@')
        out['sweep'][label] = hits
    return out


def main():
    ap = argparse.ArgumentParser(description='Read-only checks on a finished deck (PPTX + PDF).')
    ap.add_argument('pptx')
    ap.add_argument('pdf')
    ap.add_argument('--deny', help='Deny list file, one word per line; keep it outside the delivered folder')
    ap.add_argument('--require', nargs='*', default=[], help='Keywords that must appear in the PDF text layer')
    ap.add_argument('--json', action='store_true', help='Print one JSON object instead of text lines')
    args = ap.parse_args()
    deny = []
    if args.deny:
        with open(args.deny, encoding='utf-8') as f:
            deny = [w.strip() for w in f if w.strip() and not w.lstrip().startswith('#')]
    try:
        out = check(args.pptx, args.pdf, deny, args.require)
    except ImportError:
        print('pypdf is required: python3 -m pip install pypdf', file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(out, ensure_ascii=False))
        return 0
    p, d = out['pptx'], out['pdf']
    print(f"pptx: slides {p['slides']}, notes {p['notes']}, media files {p['media']}, slide size {p['size_in'][0]:.2f} x {p['size_in'][1]:.2f} in")
    print(f"pptx: text runs {p['text_runs']}, pictures {p['pictures']}, full-page pictures {p['full_page_pictures']}, slides with video {p['video_slides']}")
    print(f"pptx media: images carrying EXIF {len(p['exif'])} {p['exif'][:6]}, videos carrying a location tag {len(p['video_location'])} {p['video_location']}")
    print(f"pdf: pages {d['pages']}, page size {d['size_pt'][0]} x {d['size_pt'][1]} pt, text chars {d['text_chars']}, radical code points {d['radicals']}")
    for kw, where in out['keywords'].items():
        print(f'pdf pages with {kw}: {where}')
    print(f"sweep: email, phone, \"@\" and {out['deny_words']} deny word(s)")
    for label, hits in out['sweep'].items():
        print(f'sweep {label}: {hits if hits else "no hits"}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
