#!/usr/bin/env python3
"""Mirror skill repos into ./skills/<name>/ for `npx skills add` discovery.

Three classes of skill:

  1. Free skills (paid: false)
     → Shallow-clone the source repo (private by default; see Env)
       → rsync into ./skills/<name>/
     → Fully pruned and re-synced each run.
     → This mirror is the public copy: the installer and the lovstudio.ai
       detail pages read private-source free skills from here, so it must
       carry the whole skill directory, not just SKILL.md.

  2. Paid skills (paid: true)
     → Never mirrored. Their source repos are private; lovstudio.ai hands out
       a download only to accounts that own the Skill.

  3. Internal skills (pricing.visibility: internal)
     → Never mirrored. Their source would otherwise land in this public repo,
       which would make the website's staff-only gate cosmetic.

Env:
    SKIP_CLONE=1   # reuse existing ./skills/<name>/ without re-cloning
                   # (useful for local iteration; CI always clones fresh)
    SKILLS_SOURCE_TOKEN=...     # read token for private per-skill source repos (CI secret, required in CI)
    SKILLS_CLONE_PROTOCOL=ssh   # local runs: clone private sources with the user's SSH key

An entry whose source cannot be refreshed keeps its last mirror, but never
silently: every entry is still attempted, each failure is reported (as an error
annotation under GitHub Actions), and the script exits 1 at the end.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

from catalog_entries import is_installable, is_internal
from skill_display_names import apply_catalog_names
from public_release import check_public_release

ROOT = Path(__file__).resolve().parent.parent
YAML_PATH = ROOT / "skills.yaml"
MIRROR_ROOT = ROOT / "skills"

# Drop during rsync. Keep list short — false-positives cost more than repo bloat.
RSYNC_EXCLUDES = [
    ".git",
    ".github",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    "dist",
    "build",
    ".next",
    ".DS_Store",
]


def load_skills() -> list[dict]:
    with YAML_PATH.open() as f:
        data = yaml.safe_load(f)
    return [s for s in data["skills"] if not s.get("test") and not is_internal(s)]




def free_skills(skills: list[dict]) -> list[dict]:
    return [s for s in skills if not s.get("paid") and not is_internal(s)]


def installable_skill_names(skills: list[dict]) -> set[str]:
    """Names that SHOULD have a directory under ./skills/."""
    return {s["name"] for s in skills if is_installable(s)}


def clone_url(repo: str) -> str:
    # Skill source repos are private by default; public repos still clone anonymously.
    token = os.environ.get("SKILLS_SOURCE_TOKEN")
    if token:
        return f"https://x-access-token:{token}@github.com/{repo}.git"
    if os.environ.get("SKILLS_CLONE_PROTOCOL") == "ssh":
        return f"git@github.com:{repo}.git"
    return f"https://github.com/{repo}.git"


def clone_shallow(repo: str, dest: Path) -> None:
    subprocess.run(
        ["git", "clone", "--quiet", "--depth=1", clone_url(repo), str(dest)],
        check=True,
        capture_output=True,
        text=True,
        errors="replace",
        # Without a usable credential git would otherwise wait at a username prompt.
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )


def git_error(stderr: str) -> str:
    """git's last error lines, with credentials removed before they reach a log."""
    token = os.environ.get("SKILLS_SOURCE_TOKEN")
    if token:
        stderr = stderr.replace(token, "***")
    stderr = re.sub(r"://[^/@\s]+@", "://", stderr)
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    return " | ".join(lines[-3:]) or "git printed no error"


def workflow_value(value: str, *, prop: bool = False) -> str:
    """Escape a value for a GitHub Actions workflow command."""
    value = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return value.replace(":", "%3A").replace(",", "%2C") if prop else value


def report_error(title: str, message: str) -> None:
    """Print an error; under GitHub Actions it also becomes a run annotation."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::error title={workflow_value(title, prop=True)}::{workflow_value(message)}", flush=True)
    else:
        print(f"  ✗ {title}: {message}", file=sys.stderr)


def report_stale(failures: dict[str, str], total: int) -> None:
    """List every stale entry: a CI step shows only its first 10 annotations."""
    headline = f"{len(failures)} of {total} free skills kept their last mirror"
    print(f"{headline}: {', '.join(failures)}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"### {headline}\n\n")
            f.writelines(f"- `{name}` {reason}\n" for name, reason in failures.items())


def rsync_mirror(src: Path, dst: Path) -> None:
    """Rsync src/ into dst/ with --delete so removed files upstream disappear here."""
    dst.mkdir(parents=True, exist_ok=True)
    cmd = ["rsync", "-a", "--delete"]
    for pat in RSYNC_EXCLUDES:
        cmd += ["--exclude", pat]
    cmd += [f"{src}/", f"{dst}/"]
    subprocess.check_call(cmd)


# Matches `npx skills add <owner>/<repo>` plus any trailing flag cluster on the
# SAME line (stopping at newline or inline-comment marker `#`). Group 1 = the
# command up to repo, group 2 = remaining flags on that line.
_NPX_CMD_RE = re.compile(
    r"(npx[ \t]+skills[ \t]+add[ \t]+[\w.\-]+/[\w.\-]+)((?:[ \t]+[^\s#]+)*)"
)


def _rewrite_npx_command(match: re.Match) -> str:
    """Inject `--all -g` (bulk) or `-g -y` (single-skill) when missing, so
    non-TTY callers (AI agents, CI) don't hang on the CLI's interactive prompts."""
    prefix, flags = match.group(1), match.group(2)
    existing = set(flags.split())
    has_noninteractive = bool(
        existing & {"-y", "--yes", "--all", "-a", "--agent"}
    )
    has_scope = bool(existing & {"-g", "--global", "-p", "--project"})
    targets_single_skill = bool(existing & {"-s", "--skill"})

    if has_noninteractive and has_scope:
        return match.group(0)

    extra = []
    if not has_noninteractive:
        extra.append("--all" if not targets_single_skill else "-y")
    if not has_scope:
        extra.append("-g")
    return f"{prefix}{flags} {' '.join(extra)}"


# Matches `npx skills add <name>` where <name> has no slash, plus the flags that
# directly follow it. The installer reads such an argument as a git source and
# fails with "repository '<name>' does not exist"; only `lovstudio skills add`
# resolves catalog names. The lookahead keeps owner/repo, URL and path sources
# out, also when the engine backtracks into a shorter name.
_NPX_BARE_RE = re.compile(
    r"npx[ \t]+skills[ \t]+add[ \t]+([A-Za-z0-9][A-Za-z0-9_.\-]*)(?![A-Za-z0-9_.\-]*[/:@=+~$\\*%])"
    r"((?:[ \t]+--?[A-Za-z][A-Za-z0-9\-]*)*)"
)
# The value-less flags `lovstudio skills add` shares with the installer. A command
# carrying any other flag is left as written.
_WRAPPER_FLAGS = {"-g", "--global", "--project", "-y", "--yes"}


def install_names(skills: list[dict]) -> dict[str, str]:
    """Map every argument `lovstudio skills add` resolves to a catalog entry onto
    that entry's short name, with the CLI's own rules and precedence."""
    names: dict[str, str] = {}
    for skill in skills:
        short = skill["name"]
        for alias in (short, f"lov-{short}", f"lovstudio-{short}", skill.get("runtime_name")):
            if alias:
                names.setdefault(alias, short)
    return names


def _rewrite_bare_command(match: re.Match, names: dict[str, str]) -> str:
    """Turn `npx skills add <catalog or runtime name>` into the command that
    installs it: `npx lovstudio skills add <short name> -g -y`."""
    short, flags = names.get(match.group(1)), match.group(2).split()
    if short is None or set(flags) - _WRAPPER_FLAGS:
        return match.group(0)
    if not {"-g", "--global", "--project"} & set(flags):
        flags.append("-g")
    if not {"-y", "--yes"} & set(flags):
        flags.append("-y")
    return f"npx lovstudio skills add {short} {' '.join(flags)}"


def harden_npx_commands(root: Path, names: dict[str, str]) -> int:
    """Rewrite `npx skills add …` occurrences under `root/`: an <owner>/<repo>
    source always carries non-interactive flags, and a bare catalog name from
    `names` goes through `npx lovstudio`. Returns count of files modified."""
    modified = 0
    for path in root.rglob("*.md"):
        if path.name == "CHANGELOG.md":
            continue
        original = path.read_text()
        patched = _NPX_CMD_RE.sub(_rewrite_npx_command, original)
        patched = _NPX_BARE_RE.sub(lambda match: _rewrite_bare_command(match, names), patched)
        if patched != original:
            path.write_text(patched)
            modified += 1
    return modified


def rewrite_archived_catalog_refs(root: Path) -> int:
    """Point mirrored docs at the unified catalog after split indexes are archived."""
    replacements = (
        ("https://github.com/lovstudio/general-skills", "https://github.com/lovstudio/skills"),
        ("https://github.com/lovstudio/dev-skills", "https://github.com/lovstudio/skills"),
        ("lovstudio/general-skills", "lovstudio/skills"),
        ("lovstudio/dev-skills", "lovstudio/skills"),
        ("lovstudio general skills", "lovstudio skills"),
        ("lovstudio dev skills", "lovstudio skills"),
        ("lovstudio general-skills", "lovstudio skills"),
        ("lovstudio dev-skills", "lovstudio skills"),
    )
    migration_notice = """## 2026-08: unified distribution catalog

`lovstudio/skills` is now the sole LovStudio distribution index. The former
`lovstudio/general-skills` and `lovstudio/dev-skills` manifests and mirrors were
merged into its `skills.yaml` and `skills/` tree, then archived. New releases
register only in `lovstudio/skills`; independent `lovstudio/<name>-skill`
repositories remain the source of truth.
"""
    modified = 0
    for path in root.rglob("*.md"):
        if path.name == "CHANGELOG.md":
            continue
        original = path.read_text()
        patched = original
        if path.as_posix().endswith("references/migration.md"):
            anchor = (
                "`lov-skill-publisher`. Historical sections below describe older layouts and\n"
                "remain only for migration audits.\n"
            )
            if "## 2026-08: unified distribution catalog" not in patched and anchor in patched:
                patched = patched.replace(anchor, f"{anchor}\n{migration_notice}", 1)
        else:
            for old, new in replacements:
                patched = patched.replace(old, new)

        if root.name == "skill-optimizer" and path.name == "SKILL.md":
            patched = re.sub(
                r"Skills may live in a source repo plus one distribution catalog\. Keep all\n"
                r"published locations in sync:\n\n```\n.*?\n```",
                """Skills live in an independent source repo plus the unified distribution catalog.
Keep both published locations in sync:

```
source repo:          lovstudio/<name>-skill
unified catalog:      lovstudio/skills
```""",
                patched,
                count=1,
                flags=re.DOTALL,
            )
            patched = patched.replace(
                "**7b. Sync to the relevant distribution repo:**",
                "**7b. Sync to the unified distribution repo:**",
            )
            patched = patched.replace(
                "Use the catalog repo's own sync scripts, then render and validate metadata:",
                "Use the unified catalog's sync scripts, then render and validate metadata:",
            )
            patched = patched.replace(
                "cd <general-skills-or-dev-skills-checkout>",
                "cd <lovstudio-skills-checkout>",
            )
            patched = patched.replace(
                "source updated but pro-skills stale",
                "source updated but unified catalog stale",
            )

        if root.name == "skill-publisher" and path.as_posix().endswith("references/lovstudio.md"):
            patched = patched.replace(
                "- General or Dev catalog checkout.",
                "- Unified `lovstudio/skills` catalog checkout.",
            )
            patched = patched.replace(
                "Choose the catalog from Skill category and product policy, not from source\n"
                "location. Add the repository, version, category, description, and paid status to\n"
                "the catalog manifest and human README. Merge the catalog change into its `main`\n"
                "branch before live revalidation.",
                "Add the repository, version, category, description, and paid status to the\n"
                "`lovstudio/skills` manifest and human README. Merge the catalog change into its\n"
                "`main` branch before live revalidation.",
            )
            patched = patched.replace(
                "Replace `CATALOG`, `NAME`, and the site URL with configured values:",
                "Replace `NAME` and the site URL with configured values. The catalog tag is\n"
                "always `lovstudio`:",
            )
            patched = patched.replace('"skills-index:CATALOG"', '"skills-index:lovstudio"')
            patched = patched.replace(
                "Completion requires the intended catalog to list the Skill, the detail page to",
                "Completion requires the unified catalog to list the Skill, the detail page to",
            )

        if root.name == "skill-publisher" and path.as_posix().endswith("references/user-config.md"):
            patched = patched.replace(
                '      "general_catalog": "$HOME/projects/general-skills",\n'
                '      "dev_catalog": "$HOME/projects/dev-skills",',
                '      "catalog": "$HOME/lovstudio/coding/lovstudio-skills",',
            )
        if patched != original:
            path.write_text(patched)
            modified += 1
    return modified


def prune_stale(installable_names: set[str]) -> None:
    """Remove ./skills/<name>/ dirs for skills no longer installable.

    Only free, non-internal skills are installable from the mirror. Anything
    else in ./skills/ is stale.
    """
    if not MIRROR_ROOT.exists():
        return
    for child in MIRROR_ROOT.iterdir():
        if child.is_dir() and child.name not in installable_names:
            print(f"  - {child.name} (stale, pruning)")
            shutil.rmtree(child)


def mirror_one(skill: dict, skip_clone: bool, names: dict[str, str]) -> str | None:
    """Refresh one free skill's mirror; return why it kept its last one, if it did."""
    name = skill["name"]
    repo = skill["repo"]
    dest = MIRROR_ROOT / name

    # Never overwrite a reviewed public runtime with an unreviewed private checkout.
    try:
        if check_public_release(skill, dest):
            print(f"  verified release {name}")
            return None
    except (ValueError, KeyError, OSError) as exc:
        return f"release validation failed: {exc}"

    if skip_clone and dest.exists():
        touched = harden_npx_commands(dest, names)
        rewritten = rewrite_archived_catalog_refs(dest)
        if touched or rewritten:
            print(f"  update {name} (SKIP_CLONE=1)")
        else:
            print(f"  skip {name} (SKIP_CLONE=1)")
        return None

    with tempfile.TemporaryDirectory() as tmp:
        clone_dir = Path(tmp) / "clone"
        try:
            clone_shallow(repo, clone_dir)
        except subprocess.CalledProcessError as exc:
            return f"clone failed: {git_error(exc.stderr)}"
        skill_root = clone_dir / skill.get("skill_path", "")
        if not (skill_root / "SKILL.md").exists():
            return f"SKILL.md not found at {skill_root.relative_to(clone_dir) or '.'}"
        try:
            rsync_mirror(skill_root, dest)
        except subprocess.CalledProcessError as exc:
            return f"rsync exited with status {exc.returncode}"
        touched = harden_npx_commands(dest, names)
        rewritten = rewrite_archived_catalog_refs(dest)
        changes = []
        if touched:
            changes.append(f"hardened {touched} md file{'s' if touched != 1 else ''}")
        if rewritten:
            changes.append(f"updated {rewritten} archived-catalog reference{'s' if rewritten != 1 else ''}")
        suffix = f" ({'; '.join(changes)})" if changes else ""
        print(f"  ✓ {name}{suffix}")
    return None


def main() -> int:
    skip_clone = os.environ.get("SKIP_CLONE") == "1"
    if os.environ.get("GITHUB_ACTIONS") == "true" and not skip_clone and not os.environ.get("SKILLS_SOURCE_TOKEN"):
        # Anonymous clones of the private sources would fail one by one; say why once.
        report_error(
            "SKILLS_SOURCE_TOKEN is empty",
            "Private skill sources cannot be cloned without it, so no mirror was refreshed. "
            "Set the repository secret to a fine-grained token with Contents: read-only.",
        )
        return 1
    all_skills = load_skills()
    frees = free_skills(all_skills)
    print(f"Syncing {len(frees)} free skills into {MIRROR_ROOT.relative_to(ROOT)}/")
    MIRROR_ROOT.mkdir(exist_ok=True)
    prune_stale(installable_skill_names(all_skills))
    names = install_names(all_skills)
    failures = {}
    for s in frees:
        error = mirror_one(s, skip_clone, names)
        if error:
            failures[s["name"]] = f"{s['repo']}: {error}"
            report_error(f"{s['name']} kept its last mirror", failures[s["name"]])
    # Display metadata belongs to this catalog and must survive upstream re-sync.
    module_path = ROOT / 'module-display-names.yaml'
    module_names = yaml.safe_load(module_path.read_text()) if module_path.exists() else {}
    renamed = apply_catalog_names(MIRROR_ROOT, all_skills, module_names or {})
    print(f'  Applied catalog display names to {renamed} files')
    if failures:
        report_stale(failures, len(frees))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
