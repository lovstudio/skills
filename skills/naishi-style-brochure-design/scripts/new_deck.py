#!/usr/bin/env python3
"""Scaffold a square brand brochure workspace in the Naishi brochure style: render engine,
theme, six starter pages, deck.config.json, the official logo and QR assets, and a manifest.

Usage:
  python3 new_deck.py --out <parent dir> --slug <brand>-品牌手册-YYYY-MM-DD \
      --brand-name <name> --logo <official logo for white backgrounds> \
      [--accent '#RRGGBB'] [--with-reference] [--qr-official <file>] [--qr-personal <file>] \
      [--node-modules <dir> | --npm-install]

Accent colour: --accent takes the brand's own primary colour (variant "brand"). --with-reference
adds a second variant in the reference brochure's violet so both can be compared side by side.
Without --accent only the reference-violet variant is scaffolded.

The workspace is <out>/<slug>/ with assets/, build/ and deck-manifest.md. An existing workspace
is never overwritten. The logo must be the brand's official file; the scaffold does not draw one.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ENGINE = SKILL_DIR / 'assets' / 'engine'
ENGINE_FILES = [
    'render-deck.mjs', 'fix-pptx-package.py', 'fix-pdf-tounicode.py', 'package.json',
    'theme-naishi.mjs', 'slides.mjs', 'slides-ref.mjs', 'pages.mjs', 'pages-starter.mjs',
]
STARTER_PAGES = 6
REFERENCE_ACCENT = '#6854E4'
# 参考册自己的品牌词：成品里不应出现
REFERENCE_BRAND_WORDS = ['奈势', 'NexAI', '小奈']


def copy_asset(src, assets, stem):
    if not src:
        return ''
    p = Path(src).expanduser()
    if not p.is_file():
        sys.exit(f'asset not found: {p}')
    name = f'{stem}{p.suffix.lower()}'
    shutil.copy2(p, assets / name)
    return name


def main():
    today = datetime.date.today()
    ap = argparse.ArgumentParser(description='Scaffold a square brand brochure workspace (engine, theme, starter pages, config, assets, manifest).')
    ap.add_argument('--out', required=True, help='Parent directory for the brochure workspace')
    ap.add_argument('--slug', required=True, help='Folder and file stem, e.g. <brand>-品牌手册-YYYY-MM-DD (no spaces)')
    ap.add_argument('--version', default='0.1', help='First version number written into file names (default 0.1)')
    ap.add_argument('--brand-name', required=True)
    ap.add_argument('--tagline', default='')
    ap.add_argument('--site', default='', help='Public website shown in the pill on the cover and overview pages')
    ap.add_argument('--logo', required=True, help='Official logo for white backgrounds')
    ap.add_argument('--accent', help="Brand primary colour as #RRGGBB; omit to use the reference brochure's violet")
    ap.add_argument('--with-reference', action='store_true', help='Also scaffold a reference-violet variant for side-by-side comparison')
    ap.add_argument('--qr-official', help='Official account QR code image')
    ap.add_argument('--qr-personal', help='Public contact QR code image')
    ap.add_argument('--title', default='', help='Document title written into PDF and PPTX properties')
    ap.add_argument('--subject', default='品牌手册')
    ap.add_argument('--author', default='')
    ap.add_argument('--company', default='')
    ap.add_argument('--edition', default=f'{today.year}.{today.month:02d}', help='Edition shown on the cover, e.g. 2026.11')
    ap.add_argument('--require', nargs='*', default=None, help='Keywords the finished PDF must contain (default: brand name)')
    dep = ap.add_mutually_exclusive_group()
    dep.add_argument('--node-modules', help='Link an existing node_modules that already has playwright, pptxgenjs and sharp')
    dep.add_argument('--npm-install', action='store_true', help='Run npm install in build/ (skips browser download; the engine uses system Chrome)')
    args = ap.parse_args()

    if ' ' in args.slug:
        ap.error('--slug must not contain spaces')
    if args.accent and not re.fullmatch(r'#[0-9a-fA-F]{6}', args.accent):
        ap.error('--accent must look like #RRGGBB')
    deck = Path(args.out).expanduser().resolve() / args.slug
    if deck.exists():
        sys.exit(f'refusing to overwrite an existing brochure workspace: {deck}')

    build, assets = deck / 'build', deck / 'assets'
    build.mkdir(parents=True)
    assets.mkdir()
    for name in ENGINE_FILES:
        shutil.copy2(ENGINE / name, build / name)

    base = f'{args.slug}-v{args.version}'
    variants = {}
    if args.accent:
        variants['brand'] = {'base': base, 'total': STARTER_PAGES, 'module': './slides.mjs', 'suffix': ''}
        if args.with_reference:
            variants['reference'] = {'base': f'{base}-reference', 'total': STARTER_PAGES, 'module': './slides-ref.mjs', 'suffix': '-reference'}
    else:
        variants['reference'] = {'base': base, 'total': STARTER_PAGES, 'module': './slides-ref.mjs', 'suffix': ''}
    names = list(variants)

    logo = {'dark': copy_asset(args.logo, assets, 'logo-dark')}
    qr = {k: v for k, v in {'official': copy_asset(args.qr_official, assets, 'qr-official'), 'personal': copy_asset(args.qr_personal, assets, 'qr-personal')}.items() if v}

    config = {
        'title': args.title or f'{args.brand_name} · 品牌手册',
        'subject': args.subject,
        'author': args.author or args.brand_name,
        'company': args.company or args.brand_name,
        'edition': args.edition,
        'defaultVariant': names[0],
        'variants': variants,
        'brand': {'name': args.brand_name, 'tagline': args.tagline, 'site': args.site, 'logo': logo, 'qr': qr},
        'theme': {'accent': args.accent or REFERENCE_ACCENT},
        'canvas': {'w': 1080, 'h': 1080},
        'backgrounds': [],
        'gates': {
            'requiredKeywords': args.require if args.require is not None else [args.brand_name],
            'bannedWords': REFERENCE_BRAND_WORDS,
            'denyFile': '',
            'acceptedHits': [],
        },
    }
    (build / 'deck.config.json').write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    label = {'brand': f'品牌色 {args.accent}', 'reference': f'参考紫 {REFERENCE_ACCENT}'}
    rows = '\n'.join(f'| v{args.version} | {today.isoformat()} | {STARTER_PAGES} | {label[n]} | 脚手架起步页，尚未写入正式内容 |' for n in names)
    (deck / 'deck-manifest.md').write_text(
        f"""# {args.brand_name} 品牌手册 Deck Manifest

Updated: {today.isoformat()}
Status: scaffolded · 起步页尚未替换，未出正式稿，未对外发送

## Versions

| 版本 | 日期 | 页数 | 强调色 | 改动 |
|---|---|---|---|---|
{rows}

## Brief

记录受众、用途、章节结构与用户给的提纲原文出处；强调色用品牌色还是参考紫、由谁在哪天定的。

## Sources

逐页记录事实、数字、照片的出处和口径；人物头衔与头像注明是否已获本人确认。

## Gates

每出一版，记录 run_gates.py 的结果与人工确认过的命中项。
""",
        encoding='utf-8',
    )

    if args.node_modules:
        nm = Path(args.node_modules).expanduser().resolve()
        if not (nm / 'pptxgenjs').is_dir():
            sys.exit(f'node_modules does not contain pptxgenjs: {nm}')
        os.symlink(nm, build / 'node_modules')
    elif args.npm_install:
        env = {**os.environ, 'PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD': '1'}
        subprocess.run(['npm', 'install', '--no-audit', '--no-fund'], cwd=build, env=env, check=True)

    print(f'deck={deck}')
    print(f'variants={",".join(names)} default={names[0]}')
    print(f'accent={args.accent or REFERENCE_ACCENT} canvas=1080x1080')
    print(f'logo={logo["dark"]} qr={",".join(qr) or "none"}')
    deps = 'linked' if args.node_modules else 'installed' if args.npm_install else 'missing: run npm install in build/ or pass --node-modules'
    print(f'node_modules={deps}')
    print(f'next=cd "{build}" && node render-deck.mjs --variant={names[0]} --lines')
    return 0


if __name__ == '__main__':
    sys.exit(main())
