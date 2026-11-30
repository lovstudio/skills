#!/usr/bin/env python3
"""修掉 pptxgenjs 导出的两处包结构瑕疵（原地改写，页面显示不变）。

1. 形状 id 重复：pptxgenjs 给普通对象的 id 是「序号 + 2」，给视频 / 音频对象的 id 是「封面图 rId」
   （它要求两者相等）。同一页既有视频又有别的对象时，两种编号会撞上。这里保留媒体对象的 id，
   把撞上的其它对象改成本页没用过的新 id。页面里若有引用形状 id 的动画或连接线，则只报告、不改。
2. 多余的 Override：[Content_Types].xml 给每一页都登记了一个 slideMasterN.xml，实际只有一个母版。
   这里删掉指向不存在部件的 Override。

压缩包内各文件的顺序、压缩方式与时间戳保持不变。

用法：python3 fix-pptx-package.py a.pptx [b.pptx ...]
"""
import os
import re
import sys
import zipfile

CNV = re.compile(r'<p:cNvPr id="(\d+)"')
NV_END = re.compile(r'</p:nv(?:Sp|Pic|GrpSp|GraphicFrame|CxnSp)Pr>')
OVERRIDE = re.compile(r'<Override\b[^>]*?PartName="([^"]+)"[^>]*/>')
SLIDE = re.compile(r'ppt/slides/slide(\d+)\.xml$')
CONTENT_TYPES = '[Content_Types].xml'


def unique_ids(xml):
    """返回 (新 XML, 改掉的 id 数, 因存在引用而未处理的重复数)。"""
    matches = list(CNV.finditer(xml))
    ids = [int(m.group(1)) for m in matches]
    duplicates = len(ids) - len(set(ids))
    if not duplicates:
        return xml, 0, 0
    if 'spid="' in xml or '<a:stCxn ' in xml or '<a:endCxn ' in xml:
        return xml, 0, duplicates

    def is_media(m):
        end = NV_END.search(xml, m.end())
        head = xml[m.end() : end.start() if end else m.end() + 800]
        return 'a:videoFile' in head or 'a:audioFile' in head or 'p14:media' in head

    keep = {}
    for k, m in enumerate(matches):
        i = ids[k]
        if i not in keep or (is_media(m) and not is_media(matches[keep[i]])):
            keep[i] = k
    next_id = max(ids) + 1
    out = []
    pos = 0
    changed = 0
    for k, m in enumerate(matches):
        if keep[ids[k]] == k:
            continue
        out.append(xml[pos : m.start(1)])
        out.append(str(next_id))
        pos = m.end(1)
        next_id += 1
        changed += 1
    out.append(xml[pos:])
    return ''.join(out), changed, 0


def drop_stale_overrides(xml, names):
    dropped = 0

    def repl(m):
        nonlocal dropped
        if m.group(1).lstrip('/') in names:
            return m.group(0)
        dropped += 1
        return ''

    return OVERRIDE.sub(repl, xml), dropped


def fix(path):
    with zipfile.ZipFile(path) as zin:
        infos = zin.infolist()
        data = {i.filename: zin.read(i) for i in infos}
    names = set(data)
    renumbered = 0
    slides = []
    unresolved = []
    for name in names:
        m = SLIDE.match(name)
        if not m:
            continue
        xml, n, skipped = unique_ids(data[name].decode('utf-8'))
        if n:
            data[name] = xml.encode('utf-8')
            renumbered += n
            slides.append(int(m.group(1)))
        if skipped:
            unresolved.append(int(m.group(1)))
    dropped = 0
    if CONTENT_TYPES in data:
        xml, dropped = drop_stale_overrides(data[CONTENT_TYPES].decode('utf-8'), names)
        if dropped:
            data[CONTENT_TYPES] = xml.encode('utf-8')
    if renumbered or dropped:
        tmp = f'{path}.tmp'
        with zipfile.ZipFile(tmp, 'w') as zout:
            for info in infos:
                ni = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                ni.compress_type = info.compress_type
                ni.external_attr = info.external_attr
                ni.create_system = info.create_system
                zout.writestr(ni, data[info.filename])
        with zipfile.ZipFile(tmp) as check:
            bad = check.testzip()
            if bad is not None or check.namelist() != [i.filename for i in infos]:
                os.remove(tmp)
                sys.exit(f'pptx-package: {os.path.basename(path)} rewrite failed its own check, file left untouched')
        os.replace(tmp, path)
    note = f', duplicates left on slides {sorted(unresolved)} (shape ids are referenced there)' if unresolved else ''
    print(f'pptx-package: {os.path.basename(path)} shape ids renumbered {renumbered} on slides {sorted(slides)}, '
          f'stale overrides removed {dropped}{note}')


if __name__ == '__main__':
    for p in sys.argv[1:]:
        fix(p)
