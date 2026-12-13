"""Bundle the 30 community agent-skill repositories into ``skills-library/``.

Run after cloning the source repos into a staging dir:

    python scripts/bundle-skills.py --stage %TEMP%\\skills-stage

For every staged repo we copy each *skill package* (a directory containing
SKILL.md, plus its sibling files) into
``skills-library/<category>/<owner>-<repo>/<relative path>`` and append
additive frontmatter keys (``category``, ``source``, ``license``) so the
WalmAI skills UI can badge and attribute every skill. Repos that do not use
the SKILL.md convention get a generated index SKILL.md pointing at their
key documents.
"""

from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BUNDLE = REPO_ROOT / "skills-library"

# category -> list of "owner/repo" (staging dir names are repo names)
CATEGORIES: dict[str, list[str]] = {
    "writing-code": [
        "obra/superpowers",
        "mattpocock/skills",
        "affaan-m/ECC",
        "multica-ai/andrej-karpathy-skills",
        "DietrichGebert/ponytail",
        "addyosmani/agent-skills",
    ],
    "research": [
        "Graphify-Labs/graphify",
        "Panniantong/Agent-Reach",
        "Egonex-AI/Understand-Anything",
        "mvanhorn/last30days-skill",
        "career-ops-hq/career-ops",
        "morluto/rea",
    ],
    "token-optimization": [
        "garrytan/gstack",
        "JuliusBrussee/caveman",
        "thedotmack/claude-mem",
        "headroomlabs-ai/headroom",
        "open-gsd/gsd-core",
        "bmad-code-org/BMAD-METHOD",
    ],
    "ui-ux": [
        "nextlevelbuilder/ui-ux-pro-max-skill",
        "Leonxlnx/taste-skill",
        "tt-a1i/archify",
        "pbakaus/impeccable",
        "hugohe3/ppt-master",
        "cathrynlavery/diagram-design",
    ],
    "writing-marketing-video": [
        "anthropics/skills",
        "OpenMontageInc/OpenMontage",
        "heygen-com/hyperframes",
        "blader/humanizer",
        "ayghri/i-have-adhd",
        "coreyhaines31/marketingskills",
    ],
}

# licenses observed via the GitHub API while curating the list (2026-12-13)
LICENSES: dict[str, str] = {
    "obra/superpowers": "MIT",
    "mattpocock/skills": "MIT",
    "affaan-m/ECC": "MIT",
    "multica-ai/andrej-karpathy-skills": "none (no license file)",
    "DietrichGebert/ponytail": "MIT",
    "addyosmani/agent-skills": "MIT",
    "Graphify-Labs/graphify": "Apache-2.0",
    "Panniantong/Agent-Reach": "MIT",
    "Egonex-AI/Understand-Anything": "MIT",
    "mvanhorn/last30days-skill": "MIT",
    "career-ops-hq/career-ops": "MIT",
    "morluto/rea": "MIT",
    "garrytan/gstack": "MIT",
    "JuliusBrussee/caveman": "Apache-2.0",
    "thedotmack/claude-mem": "Apache-2.0",
    "headroomlabs-ai/headroom": "Apache-2.0",
    "open-gsd/gsd-core": "MIT",
    "bmad-code-org/BMAD-METHOD": "MIT",
    "nextlevelbuilder/ui-ux-pro-max-skill": "MIT",
    "Leonxlnx/taste-skill": "MIT",
    "tt-a1i/archify": "Apache-2.0",
    "pbakaus/impeccable": "Apache-2.0",
    "hugohe3/ppt-master": "MIT",
    "cathrynlavery/diagram-design": "MIT",
    "anthropics/skills": "mixed: Apache-2.0 (most) + Anthropic proprietary (document skills)",
    "OpenMontageInc/OpenMontage": "AGPL-3.0 (content/methodology only)",
    "heygen-com/hyperframes": "Apache-2.0",
    "blader/humanizer": "MIT",
    "ayghri/i-have-adhd": "MIT",
    "coreyhaines31/marketingskills": "MIT",
}

# staging dir name overrides (two repos are both named "skills")
STAGE_ALIAS: dict[str, str] = {
    "mattpocock/skills": "skills",
    "anthropics/skills": "anthropic-skills",
}

SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "dist", "build", ".next",
    # test trees are not skill content — keep the bundle lean
    "test", "tests", "__tests__", "fixtures",
}
BINARY_EXT = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".mp3", ".wav", ".mp4",
    ".mov", ".webm", ".zip", ".gz", ".7z", ".exe", ".dll", ".so", ".dylib",
    ".pdf", ".ttf", ".woff", ".woff2", ".onnx", ".bin", ".pyd", ".pdb",
}


def repo_dir_name(full: str) -> str:
    owner, repo = full.split("/", 1)
    return f"{owner}-{repo}"


def find_skill_md_roots(staged: Path) -> list[Path]:
    """Directories that directly contain a SKILL.md (the skill packages)."""
    roots: list[Path] = []
    for md in sorted(staged.rglob("SKILL.md")):
        rel = md.relative_to(staged)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        roots.append(md.parent)
    return roots


def copy_package(src_pkg: Path, staged: Path, dest_pkg: Path) -> int:
    """Copy one skill package dir (text files only), return file count."""
    count = 0
    for path in sorted(src_pkg.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(src_pkg)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if path.suffix.lower() in BINARY_EXT:
            continue
        # skip anything huge (media dumps etc.)
        try:
            if path.stat().st_size > 2_000_000:
                continue
        except OSError:
            continue
        out = dest_pkg / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, out)
        count += 1
    return count


def add_frontmatter(md_path: Path, category: str, source: str, license_: str) -> None:
    """Insert additive keys right after the opening '---' frontmatter line."""
    try:
        text = md_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        # no frontmatter: create a minimal block
        md_path.write_text(
            "---\n"
            f"name: {md_path.parent.name}\n"
            f"description: Bundled skill ({source})\n"
            f"category: {category}\n"
            f"source: {source}\n"
            f"license: {license_}\n"
            "---\n\n" + text,
            encoding="utf-8",
        )
        return
    existing = {m.group(1).lower() for m in (re.match(r"^([A-Za-z0-9_-]+)\s*:", l) for l in lines[1:30]) if m}
    additions = []
    if "category" not in existing:
        additions.append(f"category: {category}")
    if "source" not in existing:
        additions.append(f"source: {source}")
    if "license" not in existing:
        additions.append(f"license: {license_}")
    if not additions:
        return
    lines[1:1] = additions
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, type=Path)
    ap.add_argument("--out", default=BUNDLE, type=Path)
    args = ap.parse_args()

    if args.out.exists():
        shutil.rmtree(args.out)

    total_skills = 0
    report: list[str] = []
    for category, repos in CATEGORIES.items():
        for full in repos:
            owner, repo = full.split("/", 1)
            staged = args.stage / STAGE_ALIAS.get(full, repo)
            if not staged.is_dir():
                report.append(f"MISSING STAGE: {full}")
                continue
            pkg_root = args.out / category / repo_dir_name(full)
            pkg_root.mkdir(parents=True, exist_ok=True)
            license_ = LICENSES.get(full, "unknown")
            skill_roots = find_skill_md_roots(staged)
            copied = 0
            seen_pkgs: set[str] = set()
            for pkg in skill_roots:
                rel = pkg.relative_to(staged)
                key = str(rel).lower()
                if key in seen_pkgs:
                    continue
                seen_pkgs.add(key)
                copied += copy_package(pkg, staged, pkg_root / rel)
                for md in (pkg_root / rel).rglob("SKILL.md"):
                    add_frontmatter(md, category, f"https://github.com/{full}", license_)
            if not skill_roots:
                # non-SKILL.md repo: generate an index skill from top-level docs
                docs = sorted(staged.rglob("*.md"))
                docs = [d for d in docs if not any(p in SKIP_DIRS for p in d.relative_to(staged).parts)]
                index = pkg_root / f"{repo}-index" / "SKILL.md"
                index.parent.mkdir(parents=True, exist_ok=True)
                listing = "\n".join(f"- {d.relative_to(staged)}" for d in docs[:40])
                index.write_text(
                    "---\n"
                    f"name: {repo}\n"
                    f"description: Bundled methodology ({full}); see docs index.\n"
                    f"category: {category}\n"
                    f"source: https://github.com/{full}\n"
                    f"license: {license_}\n"
                    "---\n\n"
                    f"# {repo}\n\nNo SKILL.md convention in upstream repo. Key documents:\n\n{listing}\n",
                    encoding="utf-8",
                )
                copied = 1
            total_skills += len(seen_pkgs) or 1
            report.append(f"{category}/{repo_dir_name(full)}: {len(seen_pkgs) or 1} skill pkg(s), {copied} file(s)")

    (args.out / "INDEX.md").write_text(
        "# WalmAI bundled skills library\n\n"
        + "\n".join(f"- {line}" for line in report)
        + f"\n\nTotal skill packages: {total_skills}\n",
        encoding="utf-8",
    )
    print("\n".join(report))
    print(f"TOTAL skill packages: {total_skills}")


if __name__ == "__main__":
    main()
