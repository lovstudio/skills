#!/usr/bin/env python3
"""Opt in to an exact legacy command next to an existing Video Studio install."""
from __future__ import annotations

import argparse
import os
import shutil
import tempfile
from pathlib import Path

PRIMARY = "lov-video-studio"
LEGACY = "lov-media-creator"


def install(root: Path) -> Path:
    root = root.expanduser().resolve(strict=True)
    target = root / PRIMARY
    alias = root / LEGACY
    if target.resolve() != Path(__file__).resolve().parents[1]:
        raise ValueError(f"Run the helper from {target}")
    if f"name: {PRIMARY}" not in (target / "SKILL.md").read_text(encoding="utf-8").splitlines():
        raise ValueError("Video Studio entry is missing")
    template = target / "references/legacy-entry.md"
    links = {
        "agents/openai.yaml": "references/legacy-openai.yaml",
        **{name: name for name in ("scripts", "references", "modules.json", "assets", "skill.yaml")},
    }
    if os.path.lexists(alias):
        entry = alias / "SKILL.md"
        if not alias.is_symlink() and entry.is_file() and all(
            (alias / name).is_symlink() and (alias / name).resolve() == (target / src).resolve()
            for name, src in links.items()
        ):
            if not entry.is_symlink() and entry.read_bytes() == template.read_bytes():
                return alias
            # Upgrade only the exact link created by the v0.52.0 helper.
            if entry.is_symlink() and entry.resolve() == template.resolve():
                with tempfile.TemporaryDirectory(dir=alias) as temp:
                    copy = Path(temp) / "SKILL.md"
                    shutil.copyfile(template, copy)
                    copy.replace(entry)
                return alias
        raise FileExistsError(f"Existing installation left in place at {alias}")
    with tempfile.TemporaryDirectory(dir=root, prefix=".video-studio-") as tmp:
        staged = Path(tmp) / LEGACY
        (staged / "agents").mkdir(parents=True)
        # Codex discovers a symlinked directory but skips a symlinked SKILL.md.
        shutil.copyfile(template, staged / "SKILL.md")
        for name, src in links.items():
            (target / src).resolve(strict=True)
            relative = os.path.relpath(target / src, (alias / name).parent)
            (staged / name).symlink_to(relative, target_is_directory=(target / src).is_dir())
        staged.rename(alias)
    return alias


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skills-dir", type=Path, required=True)
    try:
        print(install(parser.parse_args().skills_dir))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
