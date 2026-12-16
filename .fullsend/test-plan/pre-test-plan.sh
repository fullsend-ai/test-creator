#!/usr/bin/env bash
set -euo pipefail

target_repo_dir="${TARGET_REPO_DIR:-}"
if [[ -z "$target_repo_dir" || ! -d "$target_repo_dir" ]]; then
    echo "TARGET_REPO_DIR must name the target checkout" >&2
    exit 1
fi
target_repo_dir=$(cd -- "$target_repo_dir" && pwd -P)
cd -- "$target_repo_dir"

if [[ ! -f pyproject.toml || ! -f scripts/bootstrap.sh ]]; then
    echo "TARGET_REPO_DIR must name a test-plan producer checkout" >&2
    exit 1
fi

# Inspect the task before the agent starts, so the validator can attribute workspace output to this run.
# /test-plan-create: refuse a --output-dir that already holds a feature directory.
# /test-plan-create-cases: record the plan and README digests that the run must change.
python3 - "${FULLSEND_TASK:-}" <<'PY'
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

FEATURE_MARKERS = ("TestPlanReview.md", ".source-strategy.md")
BASELINE = ".test-plan-cases-baseline.json"


def fail(message):
    sys.exit(f"Refusing to start: {message}")


def has_mode(path, check):
    try:
        return check(path.lstat().st_mode)
    except FileNotFoundError:
        return False


def relative_dir(value):
    parts = [part for part in value.rstrip("/").split("/") if part != "."]
    if not parts or "\\" in value or any(part in ("", "..") for part in parts):
        fail(f"path must be relative and inside the target workspace, got {value!r}")
    return parts


def workspace_dir(parts):
    path = Path.cwd()
    for part in parts:
        path /= part
        if not has_mode(path, stat.S_ISDIR):
            return None
    return path


words = sys.argv[1].split()
command, args = (words[0], words[1:]) if words else ("", [])
if command == "/test-plan-create" and "--output-dir" in args[:-1]:
    parts = relative_dir(args[args.index("--output-dir") + 1])
    parent = workspace_dir(parts)
    old = []
    for child in sorted(parent.iterdir()) if parent else []:
        if has_mode(child, stat.S_ISDIR) and all(has_mode(child / name, stat.S_ISREG) for name in FEATURE_MARKERS):
            old.append(f"{'/'.join(parts)}/{child.name}")
    if old:
        fail(f"--output-dir already holds feature directories from an earlier run: {', '.join(old)}")
elif command == "/test-plan-create-cases" and len(args) == 1:
    parts = relative_dir(args[0])
    feature = workspace_dir(parts)
    if feature is None:
        fail(f"the workspace has no feature directory {'/'.join(parts)}/")
    digests = {}
    for name in ("TestPlan.md", "README.md"):
        path = feature / name
        digests[name] = hashlib.sha256(path.read_bytes()).hexdigest() if has_mode(path, stat.S_ISREG) else None
    # A regeneration starts with cases already on disk; record them so the validator can tell
    # which ones this run rewrote.
    cases = feature / "test_cases"
    existing = {}
    for child in sorted(cases.iterdir()) if has_mode(cases, stat.S_ISDIR) else []:
        if (child.name == "INDEX.md" or re.fullmatch(r"TC-[A-Za-z0-9]+-\d+\.md", child.name)) and has_mode(
            child, stat.S_ISREG
        ):
            existing[child.name] = hashlib.sha256(child.read_bytes()).hexdigest()
    if existing:
        digests["test_cases"] = existing
    fd, temp = tempfile.mkstemp(prefix=".test-plan-", dir=feature)
    with os.fdopen(fd, "w") as stream:
        stream.write(json.dumps(digests) + "\n")
    os.replace(temp, feature / BASELINE)
PY

if [[ -L .claude || ( -e .claude && ! -d .claude ) ]]; then
    echo "Refusing to use a non-directory .claude entry" >&2
    exit 1
fi
mkdir -p .claude
if [[ -L .claude/skills || ( -e .claude/skills && ! -d .claude/skills ) ]]; then
    echo "Refusing to use a non-directory .claude/skills entry" >&2
    exit 1
fi
mkdir -p .claude/skills

link_skill() {
    local link_name="$1"
    local skill_name="$2"
    local link_path=".claude/skills/$link_name"
    local target_path="../../skills/$skill_name"

    if [[ ! -d "skills/$skill_name" || ! -f "skills/$skill_name/SKILL.md" ]]; then
        echo "Missing producer skill: skills/$skill_name/SKILL.md" >&2
        exit 1
    fi
    if [[ -L "$link_path" ]]; then
        if [[ "$(readlink "$link_path")" == "$target_path" ]]; then
            return 0
        fi
        echo "Refusing to replace foreign skill link: $link_path" >&2
        exit 1
    fi
    if [[ -e "$link_path" ]]; then
        echo "Refusing to replace foreign skill entry: $link_path" >&2
        exit 1
    fi
    ln -s "$target_path" "$link_path"
}

link_skill test-plan-create test-plan-create
link_skill test-plan-create-cases test-plan-create-cases
# Keep the existing Skill-tool names while linking the producer-owned skills.
link_skill test-plan.analyze.endpoints test-plan-analyze-endpoints
link_skill test-plan.analyze.infra test-plan-analyze-infra
link_skill test-plan.analyze.risks test-plan-analyze-risks
link_skill test-plan.review test-plan-review
