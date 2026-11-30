#!/usr/bin/env python3
"""Run every delivery gate for one variant of a brand brochure and print PASS / WARN / FAIL lines.

Usage:
  python3 run_gates.py <deck dir> [--variant NAME] [--deny deny-words.txt] [--skip-swift]

Gates: finished files exist; starter pages are no longer listed; the line report has no orphan
lines; the layout report is clean; slide and notes counts, embedded media metadata, PDF text layer,
required keywords, banned words and the contact/deny-word sweep (only hits listed in
gates.acceptedHits pass); PPTX package lint; every page carrying data-qr decodes to the source QR
payload (macOS Vision via swift); Quick Look comparison (warning only). Exit code 1 when a gate fails.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
LINT_OK = [
    r'zip crc: ok',
    r'parse errors: \[\]',
    r'parts without a type: 0 ',
    r'overrides for missing parts: 0 ',
    r'dangling targets: 0 ',
    r'duplicate ids: 0 ',
    r'r:ids that do not resolve: 0 ',
    r'bytes not matching the extension: 0 ',
    r'slides with duplicate shape ids: \[\]',
    r'negative sizes: \[\]',
    r'shapes beyond the slide by more than 2%: 0 ',
]


def main():
    ap = argparse.ArgumentParser(description='Run all delivery gates for one deck variant.')
    ap.add_argument('deck', help='Deck workspace directory (contains build/deck.config.json)')
    ap.add_argument('--variant', help='Variant name from deck.config.json (default: defaultVariant)')
    ap.add_argument('--deny', help='Deny list file; overrides gates.denyFile')
    ap.add_argument('--skip-swift', action='store_true', help='Skip the QR decode gate (needs macOS swift + Vision)')
    args = ap.parse_args()

    deck = Path(args.deck).expanduser().resolve()
    build = deck / 'build'
    cfg = json.loads((build / 'deck.config.json').read_text(encoding='utf-8'))
    variant = args.variant or cfg.get('defaultVariant')
    V = cfg['variants'][variant]
    base, suffix, total = V['base'], V.get('suffix', ''), V['total']
    gates = cfg.get('gates', {})
    results = []

    def add(status, gate, detail=''):
        results.append((status, gate, detail))

    pptx, pdf, preview = deck / f'{base}.pptx', deck / f'{base}.pdf', deck / f'{base}-preview.png'
    missing = [p.name for p in (pptx, pdf, preview) if not p.is_file()]
    add('FAIL' if missing else 'PASS', 'outputs', f'missing {missing}' if missing else f'{base}.pptx / .pdf / -preview.png')

    # 页面顺序登记在 pages.mjs，两个入口（品牌色、参考紫）共用
    registry = build / 'pages.mjs'
    m = re.search(r'PAGES\s*=\s*\[([^\]]*)\]', registry.read_text(encoding='utf-8')) if registry.is_file() else None
    if not m:
        add('FAIL', 'starter pages', 'build/pages.mjs with a PAGES = [...] list not found')
    else:
        in_use = bool(re.search(r'\bstarter\b', m.group(1)))
        add('FAIL' if in_use else 'PASS', 'starter pages', 'starter module still listed in PAGES of pages.mjs' if in_use else 'replaced')

    lr = build / f'line-report{suffix}.txt'
    newest_src = max(p.stat().st_mtime for p in build.glob('*.mjs'))
    if not lr.is_file():
        add('WARN', 'line report', f'missing: run node render-deck.mjs --variant={variant} --lines')
    else:
        lines = lr.read_text(encoding='utf-8').splitlines()
        orphans = [ln.split(']')[0].strip('[') for ln in lines if '!!孤字' in ln]
        stale = lr.stat().st_mtime < newest_src
        if orphans:
            add('FAIL', 'line report', f'{len(orphans)} orphan line(s) on slides {sorted(set(orphans))}')
        elif stale:
            add('WARN', 'line report', 'older than the page modules: re-run --lines')
        else:
            add('PASS', 'line report', 'no orphan lines')

    layout_path = build / f'layout-report{suffix}.json'
    layout = json.loads(layout_path.read_text(encoding='utf-8')) if layout_path.is_file() else []
    issues = [f"{s['slide']}: {i}" for s in layout for i in s.get('issues', [])]
    if not layout:
        add('WARN', 'layout', 'layout report missing')
    else:
        add('FAIL' if issues else 'PASS', 'layout', '; '.join(issues[:6]) if issues else f'{len(layout)} slides, no overflow')

    if not missing:
        required = gates.get('requiredKeywords', [])
        banned = gates.get('bannedWords', [])
        deny = args.deny or gates.get('denyFile') or ''
        cmd = [sys.executable, str(SCRIPTS / 'verify_deck.py'), str(pptx), str(pdf), '--json', '--require', *required, *banned]
        if deny:
            cmd += ['--deny', str(Path(deny).expanduser())]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            add('FAIL', 'verify', proc.stderr.strip() or 'verify_deck.py failed')
        else:
            r = json.loads(proc.stdout)
            p, d = r['pptx'], r['pdf']
            counts_ok = p['slides'] == total and p['notes'] == p['slides'] and d['pages'] == total
            add('PASS' if counts_ok else 'FAIL', 'counts', f"pptx {p['slides']} slides / {p['notes']} notes, pdf {d['pages']} pages, expected {total}")
            meta_bad = p['exif'] + p['video_location']
            add('FAIL' if meta_bad else 'PASS', 'media metadata', f'{meta_bad[:4]}' if meta_bad else 'no EXIF, no video location')
            add('FAIL' if d['radicals'] else 'PASS', 'pdf text layer', f"radical code points {d['radicals']}, text chars {d['text_chars']}")
            absent = [k for k in required if not r['keywords'].get(k)]
            add('FAIL' if absent else 'PASS', 'required keywords', f'absent {absent}' if absent else f'{len(required)} present')
            present = {k: r['keywords'].get(k) for k in banned if r['keywords'].get(k)}
            add('FAIL' if present else 'PASS', 'banned words', f'present {present}' if present else f'{len(banned)} absent')
            accepted = set(gates.get('acceptedHits', []))
            hits = sorted({h for v in r['sweep'].values() for h in v})
            open_hits = [h for h in hits if h not in accepted]
            detail = f"open {open_hits}" if open_hits else (f'only accepted hits {hits}' if hits else 'no hits')
            add('FAIL' if open_hits else 'PASS', 'sweep', f"{detail}; deny words {r['deny_words']}")
            add('PASS', 'pictures', f"{p['pictures']} pictures, {p['full_page_pictures']} full-page, video on {p['video_slides']}")

        lint = subprocess.run([sys.executable, str(SCRIPTS / 'pptx_lint.py'), str(pptx), str(pdf)], capture_output=True, text=True)
        bad = [pat for pat in LINT_OK if not re.search(pat, lint.stdout)]
        add('FAIL' if bad or lint.returncode else 'PASS', 'pptx lint', f'unexpected: {bad[:3]}' if bad else 'package structure clean')

    qr_map = (cfg.get('brand') or {}).get('qr') or {}
    index_path = build / f'slides-index{suffix}.json'
    if args.skip_swift:
        add('WARN', 'qr codes', 'skipped (--skip-swift)')
    elif layout and index_path.is_file():
        files = {e['slide']: e['file'] for e in json.loads(index_path.read_text(encoding='utf-8'))}
        carrying = [s for s in layout if s.get('qrs')]
        problems, checked = [], 0
        for s in carrying:
            ids = sorted({q['id'] for q in s['qrs']})
            unknown = [i for i in ids if i not in qr_map]
            if unknown:
                problems.append(f"slide {s['slide']}: data-qr {unknown} not in brand.qr")
                continue
            png = deck / f'slides{suffix}' / files[s['slide']]
            out = subprocess.run(['swift', str(SCRIPTS / 'qr_check.swift'), str(png), *[str(deck / 'assets' / qr_map[i]) for i in ids]], capture_output=True, text=True).stdout
            verdicts = re.findall(r'source decodes (\d+), same payload on the page: (true|false)', out)
            checked += 1
            if len(verdicts) != len(ids) or any(n == '0' or ok != 'true' for n, ok in verdicts):
                problems.append(f"slide {s['slide']}: {out.strip().splitlines()[-1] if out.strip() else 'no output'}")
        if problems:
            add('FAIL', 'qr codes', '; '.join(problems[:4]))
        elif qr_map and not carrying:
            add('WARN', 'qr codes', 'brand.qr is configured but no page carries data-qr')
        else:
            add('PASS', 'qr codes', f'{checked} page(s) decode to the source payload')
    else:
        add('WARN', 'qr codes', 'layout report or slides index missing')

    diff_path = build / f'qa{suffix}' / 'diff.json'
    if diff_path.is_file():
        diffs = json.loads(diff_path.read_text(encoding='utf-8'))
        worst = max(diffs, key=lambda d: d['meanAbsDiff'])
        status = 'WARN' if worst['meanAbsDiff'] > 12 else 'PASS'
        add(status, 'quick look', f"max mean diff {worst['meanAbsDiff']} on slide {worst['slide']} (look at it when above 12)")
    else:
        add('WARN', 'quick look', f'missing: run node render-deck.mjs --variant={variant} --qa')

    for status, gate, detail in results:
        print(f'{status:<4}  {gate:<18} {detail}')
    fails = sum(1 for r in results if r[0] == 'FAIL')
    warns = sum(1 for r in results if r[0] == 'WARN')
    print(f'gates: {len(results) - fails - warns} pass, {warns} warn, {fails} fail  ({variant}: {base})')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
