#!/usr/bin/env python3
"""Write the product-promo timeline from the koubo timeline and the episode's promo spec.

usage: make_timeline.py EPISODE [--spec work/promo.json] [--audio audio/mix-promo.m4a]

Keeps the koubo speech timing, captions, presenter and shared outro; adds `sc`:
  scenes   — one per koubo shot: the scene + props from promo.json `shots` ("L05" = first shot of L05, "L07#1" = second);
             face lines stay face (optionally with a callout); split/broll shots the spec does not map fall back to `still`
             (the koubo image with a slow push) and are reported as unmapped.
  chapters — big title, label, demote frame (title holds ≥ 18 f, demote ends before the line is over where possible).
  sfx      — the central SFX table with absolute frames derived from scene/chapter anchors (never bare numbers in the spec).
The koubo timeline is kept as public/data/timeline-base.json on the first run and always read from there.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

REQUIRED_THEME = ["primary", "ink"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("episode")
    ap.add_argument("--spec", default=None)
    ap.add_argument("--audio", default="audio/mix-promo.m4a")
    a = ap.parse_args()
    ep = Path(a.episode).resolve()
    pub = ep / "work" / "remotion" / "public"
    spec_path = Path(a.spec) if a.spec else ep / "work" / "promo.json"
    spec = json.loads(spec_path.read_text())
    base = pub / "data" / "timeline-base.json"
    cur = pub / "data" / "timeline.json"
    if not base.exists():
        tl0 = json.loads(cur.read_text())
        if "sc" in tl0:
            sys.exit("timeline.json already carries `sc` but timeline-base.json is missing; rebuild the koubo timeline first")
        shutil.copy(cur, base)
    tl = json.loads(base.read_text())

    theme = spec.get("theme") or {}
    missing = [k for k in REQUIRED_THEME if k not in theme]
    if missing:
        sys.exit(f"promo.json theme is missing {missing}: extract the product tokens first (references/tokens.md)")

    shots_spec = spec.get("shots", {})
    callouts = spec.get("callouts", {})
    scenes, seen, unmapped = [], {}, []
    for s in tl["shots"]:
        idx = seen.get(s["line"], 0)
        seen[s["line"]] = idx + 1
        key = s["line"] if idx == 0 else f"{s['line']}#{idx}"
        entry = shots_spec.get(key)
        if s["layout"] == "face" and not entry:
            scenes.append({"id": key, "line": s["line"], "layout": "face", "from": s["from"], "to": s["to"], "scene": "face",
                           "callout": callouts.get(s["line"])})
            continue
        if not entry:
            unmapped.append(key)
            entry = {"scene": "still", "props": {"src": s.get("src"), "fit": s.get("fit", "cover")}}
        if entry.get("merge") and scenes and scenes[-1]["scene"] == entry["scene"] and scenes[-1]["line"] == s["line"]:
            scenes[-1]["to"] = s["to"]  # one continuous shot over several koubo sub-shots
            continue
        scenes.append({"id": key, "line": s["line"], "layout": entry.get("layout", s["layout"]), "from": s["from"], "to": s["to"],
                       "scene": entry["scene"], "props": entry.get("props", {}), "topBand": entry.get("topBand", True)})

    line_from, line_to = {}, {}
    for s in scenes:
        line_from.setdefault(s["line"], s["from"])
        line_to[s["line"]] = s["to"]
    chapters_spec = spec.get("chapters", [])
    end_line = spec.get("chaptersEndAt")
    chapters = []
    for i, c in enumerate(chapters_spec):
        f0, f1 = line_from[c["line"]], line_to[c["line"]]
        demote = f0 + (c.get("demoteAfter") or (50 if c.get("panel") else max(38, min(76, (f1 - f0) - 34))))
        if i + 1 < len(chapters_spec):
            until = line_from[chapters_spec[i + 1]["line"]]
        else:
            until = line_from.get(end_line, tl["speechFrames"]) if end_line else tl["speechFrames"]
        chapters.append({"line": c["line"], "from": f0, "to": f1, "demoteAt": demote, "labelUntil": until, "n": c["big"],
                         "no": c.get("no", f"{i + 1:02d}"), "title": c["title"], "sub": c.get("sub", ""), "panel": bool(c.get("panel"))})

    start = {}
    for s in scenes:
        start.setdefault(s["id"], s["from"])
        start.setdefault(s["line"], s["from"])
    ch_demote = {f"ch:{c['line']}": c["demoteAt"] for c in chapters}
    sounds = spec.get("sounds", {})
    sfx = []
    for c in spec.get("sfx", []):
        anchor = c["at"]
        if anchor.startswith("ch:"):
            frame = ch_demote[anchor] + c.get("offset", 0)
        elif anchor in start:
            frame = start[anchor] + c.get("offset", 0)
        else:
            sys.exit(f"sfx anchor {anchor!r} matches no scene or chapter")
        sfx.append({"frame": frame, "anchor": anchor, "offset": c.get("offset", 0), "sound": c["sound"], "file": sounds[c["sound"]],
                    "gain_db": c.get("gain", -10), "align": c.get("align", "peak")})
    if spec.get("chapterSound"):
        for c in chapters:
            if not c["panel"]:
                sfx.append({"frame": c["demoteAt"], "anchor": f"ch:{c['line']}", "offset": 0, "sound": spec["chapterSound"],
                            "file": sounds[spec["chapterSound"]], "gain_db": spec.get("chapterGain", -10), "align": "start"})
    sfx.sort(key=lambda c: c["frame"])

    tl["sc"] = {"schema": "promo-cut/v1", "theme": theme, "scenes": scenes, "chapters": chapters, "logo": spec.get("logo"),
                "badge": spec.get("badge"), "presenterNote": spec.get("presenterNote"), "sfx": sfx, "sfxDir": spec.get("sfxDir", "promo/sfx")}
    tl["audio"] = a.audio
    cur.write_text(json.dumps(tl, ensure_ascii=False, indent=1))
    print(json.dumps({"scenes": len(scenes), "chapters": len(chapters), "sfx": len(sfx), "frames": tl["durationInFrames"], "unmapped": unmapped},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
