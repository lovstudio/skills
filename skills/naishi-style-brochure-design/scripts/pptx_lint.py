#!/usr/bin/env python3
# Read-only package lint for a PPTX (and document properties of the PDF next to it):
# zip CRC, well-formed XML, content types, relationship targets, r:id resolution,
# media magic bytes, shape ids, geometry, video wiring, document properties.
import posixpath
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

pptx_path = sys.argv[1]
pdf_path = sys.argv[2] if len(sys.argv) > 2 else None
z = zipfile.ZipFile(pptx_path)
names = set(z.namelist())

bad = z.testzip()
print('zip crc:', 'ok' if bad is None else f'bad member {bad}')

xml_parts = sorted(n for n in names if n.endswith(('.xml', '.rels')))
trees = {}
parse_errors = []
for n in xml_parts:
    try:
        trees[n] = ET.fromstring(z.read(n))
    except ET.ParseError as e:
        parse_errors.append(f'{n}: {e}')
print(f'xml parts parsed: {len(trees)} of {len(xml_parts)}; parse errors: {parse_errors[:5]}')

CT = 'http://schemas.openxmlformats.org/package/2006/content-types'
ct = trees['[Content_Types].xml']
defaults = {d.get('Extension').lower(): d.get('ContentType') for d in ct.findall(f'{{{CT}}}Default')}
overrides = {o.get('PartName'): o.get('ContentType') for o in ct.findall(f'{{{CT}}}Override')}
missing_ct = []
for n in sorted(names):
    if n == '[Content_Types].xml' or n.endswith('/'):
        continue
    ext = n.rsplit('.', 1)[-1].lower() if '.' in posixpath.basename(n) else ''
    if '/' + n not in overrides and ext not in defaults:
        missing_ct.append(n)
orphan_overrides = [pn for pn in overrides if pn.lstrip('/') not in names]
print(f'content types: defaults {sorted(defaults)}; parts without a type: {len(missing_ct)} {missing_ct[:5]}; '
      f'overrides for missing parts: {len(orphan_overrides)} {orphan_overrides[:5]}')

RL = 'http://schemas.openxmlformats.org/package/2006/relationships'
rels = {}
dangling = []
dup_ids = []
for n in sorted(names):
    if not n.endswith('.rels'):
        continue
    d = posixpath.dirname(posixpath.dirname(n))
    src = posixpath.join(d, posixpath.basename(n)[:-5])
    ids = {}
    for r in trees[n].findall(f'{{{RL}}}Relationship'):
        rid = r.get('Id')
        if rid in ids:
            dup_ids.append(f'{n}:{rid}')
        ids[rid] = r
        if r.get('TargetMode') == 'External':
            continue
        t = r.get('Target')
        tp = t.lstrip('/') if t.startswith('/') else posixpath.normpath(posixpath.join(d, t))
        if tp not in names:
            dangling.append(f'{n}:{rid}->{t}')
    rels[src] = ids
print(f'relationships: files {len(rels)}; dangling targets: {len(dangling)} {dangling[:5]}; '
      f'duplicate ids: {len(dup_ids)} {dup_ids[:5]}')

R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
unresolved = []
for part, tree in trees.items():
    if part.endswith('.rels'):
        continue
    ids = rels.get(part, {})
    for el in tree.iter():
        for k, v in el.attrib.items():
            if k.startswith('{%s}' % R) and v and v not in ids:
                unresolved.append(f'{part}:{k.split("}")[1]}={v}')
print(f'r:ids that do not resolve: {len(unresolved)} {unresolved[:5]}')

external = []
for part, ids in rels.items():
    for rid, r in ids.items():
        if r.get('TargetMode') == 'External':
            external.append(f'{posixpath.basename(part)}:{r.get("Type").rsplit("/", 1)[-1]}')
print(f'external relationships: {len(external)} {sorted(set(external))[:8]}')

magic_bad = []
kinds = {}
for n in sorted(names):
    if not n.startswith('ppt/media/'):
        continue
    b = z.read(n)[:12]
    ext = n.rsplit('.', 1)[-1].lower()
    kinds[ext] = kinds.get(ext, 0) + 1
    ok = True
    if ext in ('jpg', 'jpeg'):
        ok = b[:2] == b'\xff\xd8'
    elif ext == 'png':
        ok = b[:8] == b'\x89PNG\r\n\x1a\n'
    elif ext in ('mp4', 'm4v', 'mov'):
        ok = b[4:8] == b'ftyp'
    elif ext == 'gif':
        ok = b[:3] == b'GIF'
    if not ok:
        magic_bad.append(n)
print(f'media by extension: {kinds}; bytes not matching the extension: {len(magic_bad)} {magic_bad[:5]}')

A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
pres = trees['ppt/presentation.xml']
sz = pres.find(f'{{{P}}}sldSz')
cx, cy = int(sz.get('cx')), int(sz.get('cy'))
dup_shape = []
negative = []
outside = []
for n in sorted(trees):
    m = re.fullmatch(r'ppt/slides/slide(\d+)\.xml', n)
    if not m:
        continue
    ids = [e.get('id') for e in trees[n].iter(f'{{{P}}}cNvPr')]
    if len(ids) != len(set(ids)):
        dup_shape.append(int(m.group(1)))
    for x in trees[n].iter(f'{{{A}}}xfrm'):
        off, ext = x.find(f'{{{A}}}off'), x.find(f'{{{A}}}ext')
        if off is None or ext is None:
            continue
        ox, oy, w, h = int(off.get('x')), int(off.get('y')), int(ext.get('cx')), int(ext.get('cy'))
        if w < 0 or h < 0:
            negative.append(int(m.group(1)))
        if ox < -0.02 * cx or oy < -0.02 * cy or ox + w > 1.02 * cx or oy + h > 1.02 * cy:
            outside.append(f'{m.group(1)}:({ox / 9525:.0f},{oy / 9525:.0f},{w / 9525:.0f},{h / 9525:.0f})px')
print(f'slides with duplicate shape ids: {dup_shape}; negative sizes: {sorted(set(negative))}; '
      f'shapes beyond the slide by more than 2%: {len(outside)} {outside[:8]}')

for n in sorted(trees, key=lambda s: (len(s), s)):
    m = re.fullmatch(r'ppt/slides/slide(\d+)\.xml', n)
    if not m:
        continue
    raw = z.read(n)
    if b'videoFile' not in raw:
        continue
    types = sorted(r.get('Type').rsplit('/', 1)[-1] + '→' + posixpath.basename(r.get('Target'))
                   for r in rels[n].values() if 'media' in r.get('Target') and r.get('Target').lower().endswith(('.mp4', '.mov', '.m4v')))
    print(f'slide {m.group(1)} video wiring: {types}; p14:media {b"p14:media" in raw}; '
          f'timing node {b"<p:timing" in raw}; poster blip {b"<a:blip" in raw}')

for part in ('docProps/core.xml', 'docProps/app.xml'):
    if part in trees:
        vals = {el.tag.split('}')[1]: (el.text or '').strip() for el in trees[part].iter() if (el.text or '').strip() and len(el) == 0}
        keep = {k: v for k, v in vals.items() if k in ('title', 'creator', 'lastModifiedBy', 'subject', 'Company', 'Application', 'created', 'modified', 'Slides', 'Notes', 'PresentationFormat')}
        print(f'{part}: {keep}')

if pdf_path:
    from pypdf import PdfReader
    info = PdfReader(pdf_path).metadata or {}
    print('pdf info:', {k: str(v)[:80] for k, v in info.items()})
