#!/usr/bin/env python3
"""把 PDF 文字层里的部首码位改回常用汉字（原地改写，页面显示不变）。

Chrome 用 PingFang 导出 PDF 时，一个字形同时对应部首码位（如 U+2F24「⼤」）与汉字码位（U+5927「大」），
ToUnicode 取了较小的部首码位，复制、搜索 PDF 会得到「⼿⼯川」这样的字符。
对照表从 PingFang 自己的 cmap 推出：与部首共用同一字形的统一汉字。

用法：python3 fix-pdf-tounicode.py a.pdf [b.pdf ...]
"""
import glob
import os
import re
import sys

from fontTools.ttLib import TTCollection
from pypdf import PdfReader, PdfWriter

FONT_GLOBS = [
    '/System/Library/Fonts/PingFang.ttc',
    '/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData/PingFang.ttc',
]


def radical_map():
    paths = [p for g in FONT_GLOBS for p in glob.glob(g)]
    if not paths:
        sys.exit('PingFang.ttc not found')
    mapping = {}
    for font in TTCollection(paths[0], lazy=True).fonts:
        cmap = font.getBestCmap()
        by_glyph = {}
        for cp, g in cmap.items():
            by_glyph.setdefault(g, []).append(cp)
        for cp, g in cmap.items():
            if 0x2E80 <= cp <= 0x2FDF:
                uni = [c for c in by_glyph[g] if 0x4E00 <= c <= 0x9FFF or 0x3400 <= c <= 0x4DBF]
                if uni:
                    mapping.setdefault(cp, min(uni))
    return mapping


def parse(text):
    m = {}
    for block in re.finditer(r'beginbfchar(.*?)endbfchar', text, re.S):
        for src, dst in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>', block.group(1)):
            m[src.upper()] = dst.upper()
    for block in re.finditer(r'beginbfrange(.*?)endbfrange', text, re.S):
        for lo, hi, rest in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(\[[^\]]*\]|<[0-9A-Fa-f]*>)', block.group(1)):
            a, b, w = int(lo, 16), int(hi, 16), len(lo)
            if rest.startswith('['):
                for k, d in enumerate(re.findall(r'<([0-9A-Fa-f]*)>', rest)):
                    m[f'{a + k:0{w}X}'] = d.upper()
            else:
                d = rest[1:-1]
                for k in range(b - a + 1):
                    m[f'{a + k:0{w}X}'] = f'{int(d, 16) + k:0{len(d)}X}'
    return m


def rewrite(text, rmap):
    m = parse(text)
    fixed = 0
    for src, dst in m.items():
        if len(dst) == 4 and int(dst, 16) in rmap:
            m[src] = f'{rmap[int(dst, 16)]:04X}'
            fixed += 1
    if not fixed:
        return text, 0
    first = re.search(r'\d+\s+begin(?:bfchar|bfrange)', text)
    last = list(re.finditer(r'end(?:bfchar|bfrange)', text))[-1]
    items = sorted(m.items(), key=lambda kv: int(kv[0], 16))
    blocks = []
    for i in range(0, len(items), 100):
        chunk = items[i : i + 100]
        blocks.append(f'{len(chunk)} beginbfchar\n' + '\n'.join(f'<{s}> <{d}>' for s, d in chunk) + '\nendbfchar')
    return text[: first.start()] + '\n'.join(blocks) + text[last.end() :], fixed


def resolve(x):
    return x.get_object() if hasattr(x, 'get_object') else x


def fonts_in(resources, seen=None):
    seen = set() if seen is None else seen
    if not resources:
        return
    resources = resolve(resources)
    for ref in resolve(resources.get('/Font') or {}).values():
        yield resolve(ref)
    for ref in resolve(resources.get('/XObject') or {}).values():
        xo = resolve(ref)
        if xo.get('/Subtype') == '/Form' and id(xo) not in seen:
            seen.add(id(xo))
            yield from fonts_in(xo.get('/Resources'), seen)


def fix(path, rmap):
    writer = PdfWriter(clone_from=PdfReader(path))
    done = set()
    total = 0
    for page in writer.pages:
        for font in fonts_in(page.get('/Resources')):
            ref = font.get('/ToUnicode')
            if ref is None:
                continue
            key = getattr(ref, 'idnum', None) or id(ref)
            if key in done:
                continue
            done.add(key)
            stream = ref.get_object()
            new, n = rewrite(stream.get_data().decode('latin-1'), rmap)
            if n:
                stream.set_data(new.encode('latin-1'))
                total += n
    tmp = f'{path}.tmp'
    with open(tmp, 'wb') as fh:
        writer.write(fh)
    os.replace(tmp, path)
    text = ''.join(p.extract_text() or '' for p in PdfReader(path).pages)
    left = sum(1 for c in text if 0x2E80 <= ord(c) <= 0x2FDF)
    print(f'tounicode: {os.path.basename(path)} fixed {total} glyph mappings, radicals left in text {left}')


if __name__ == '__main__':
    rmap = radical_map()
    for p in sys.argv[1:]:
        fix(p, rmap)
