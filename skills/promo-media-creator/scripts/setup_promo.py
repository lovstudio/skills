#!/usr/bin/env python3
"""Install the product-promo shell into a koubo episode's Remotion project (EPISODE/work/remotion).

usage: setup_promo.py EPISODE [--force]

Copies assets/starter/src/sc into work/remotion/src/sc and applies three small, idempotent patches to the koubo starter:
  Root.tsx  — the "Short" composition renders ShortSC when timeline.json carries an `sc` block, the original Short otherwise
  Cover.tsx — cover.json "style": "sc" renders the product-palette cover
  types.ts  — CoverSpec gains `style?: 'sc'`
Each patch checks its anchor first and stops with a clear message if the koubo starter changed shape (no partial writes).
Older episodes keep rendering as before: without `sc` in the timeline nothing changes.
"""
import argparse
import shutil
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent

PATCHES = {
    "Root.tsx": [
        ("import { Cover } from './Cover';", "import { Cover } from './Cover';\nimport { ShortSC } from './sc/ShortSC';"),
        ('<Composition id="Short" component={Short}', '<Composition id="Short" component={Main}'),
        ("export const RemotionRoot", "// product-promo cut: a timeline carrying `sc` (lov-promo-media-creator make_timeline.py) renders ShortSC\n"
         "const Main: React.FC<{ tl: Timeline }> = ({ tl }) =>\n"
         "  (tl as unknown as { sc?: unknown }).sc ? <ShortSC tl={tl as never} /> : <Short tl={tl} />;\n\n"
         "export const RemotionRoot"),
    ],
    "Cover.tsx": [
        ("import type { CoverSpec } from './types';", "import type { CoverSpec } from './types';\nimport { CoverSC } from './sc/CoverSC';"),
        ("export const Cover: React.FC<{ spec: CoverSpec; ratio: '34' | '169' }> = ({ spec, ratio }) => {\n  useFonts();",
         "export const Cover: React.FC<{ spec: CoverSpec; ratio: '34' | '169' }> = ({ spec, ratio }) => {\n  useFonts();\n"
         "  if (spec.style === 'sc') return <CoverSC spec={spec} ratio={ratio} />;"),
    ],
    "types.ts": [
        ("  logo?: string | null;\n};", "  logo?: string | null;\n  style?: 'sc'; // product-palette cover (src/sc/CoverSC.tsx)\n};"),
    ],
}
MARK = {"Root.tsx": "ShortSC", "Cover.tsx": "CoverSC", "types.ts": "style?: 'sc'"}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("episode")
    ap.add_argument("--force", action="store_true", help="replace an existing src/sc")
    a = ap.parse_args()
    src = Path(a.episode).resolve() / "work" / "remotion" / "src"
    if not (src / "Root.tsx").exists():
        sys.exit(f"no koubo Remotion project at {src.parent} — run lov-koubo-media-creator setup_project.py first")
    plan = {}
    for name, steps in PATCHES.items():
        text = (src / name).read_text()
        if MARK[name] in text:
            plan[name] = None  # already patched
            continue
        for old, _ in steps:
            if old not in text:
                sys.exit(f"{name}: anchor not found ({old.splitlines()[0][:60]}…). The koubo starter changed; patch by hand or update this script.")
        for old, new in steps:
            text = text.replace(old, new, 1)
        plan[name] = text
    dst = src / "sc"
    if dst.exists() and not a.force:
        sys.exit(f"{dst} exists; pass --force to replace it with the skill's starter")
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(SKILL / "assets" / "starter" / "src" / "sc", dst)
    for name, text in plan.items():
        if text is not None:
            (src / name).write_text(text)
    print({"installed": str(dst), "patched": [n for n, t in plan.items() if t is not None], "already": [n for n, t in plan.items() if t is None]})


if __name__ == "__main__":
    main()
