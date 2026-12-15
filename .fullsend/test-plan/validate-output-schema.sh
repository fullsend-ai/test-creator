#!/usr/bin/env bash
set -euo pipefail

: "${FULLSEND_OUTPUT_SCHEMA:?FULLSEND_OUTPUT_SCHEMA must be set}"

# Derive the result from the downloaded workspace and the task instead of
# trusting the agent to write it. A missing output/agent-result.json is filled
# in with the derived value; an agent-written one must agree with it.
python3 - "$FULLSEND_OUTPUT_SCHEMA" <<'PY'
import json
import os
import re
import stat
import sys
from pathlib import Path

from jsonschema import validate

RESULT = Path("output/agent-result.json")
FEATURE_MARKERS = ("TestPlanReview.md", ".source-strategy.md")
MARKER_TEXT = " and ".join(FEATURE_MARKERS)


def fail(message):
    sys.exit(f"FAIL: {message}")


def has_mode(path, check):
    try:
        return check(path.lstat().st_mode)
    except FileNotFoundError:
        return False


def relative_dir(value, label):
    value = value.rstrip("/")
    if not value or "\\" in value or any(part in ("", ".", "..") for part in value.split("/")):
        fail(f"{label} must be a relative path inside the target workspace, got {value!r}")
    return value


def workspace_dir(repo, relative):
    path = repo
    for part in relative.split("/"):
        path /= part
        if not has_mode(path, stat.S_ISDIR):
            return None
    return path


def is_feature_dir(path):
    return has_mode(path, stat.S_ISDIR) and all(has_mode(path / name, stat.S_ISREG) for name in FEATURE_MARKERS)


def review_score_is_zero(review):
    lines = review.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0].strip() != "---":
        return False
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if re.fullmatch(r"score:\s*0\s*", line):
            return True
    return False


def derive(repo, task):
    words = task.split()
    if not words:
        fail("FULLSEND_TASK is empty")
    command, args = words[0], words[1:]
    if command == "/test-plan-create-cases":
        if len(args) != 1:
            fail(f"/test-plan-create-cases takes one feature directory, got {args!r}")
        feature = relative_dir(args[0], "the case-generation feature directory")
        path = workspace_dir(repo, feature)
        if path is None or not is_feature_dir(path):
            fail(f"workspace has no feature directory {feature}/ containing {MARKER_TEXT}")
        return {"feature_dir": feature}
    if command == "/test-plan-create":
        if "--output-dir" not in args[:-1]:
            fail("/test-plan-create needs --output-dir <relative-path> to locate the feature directory")
        output_dir = relative_dir(args[args.index("--output-dir") + 1], "--output-dir")
        parent = workspace_dir(repo, output_dir)
        names = sorted(child.name for child in parent.iterdir() if is_feature_dir(child)) if parent else []
        if len(names) != 1:
            found = ", ".join(f"{output_dir}/{name}" for name in names) or "none"
            fail(
                f"expected exactly one feature directory under {output_dir}/ containing {MARKER_TEXT}; "
                f"found {len(names)}: {found}"
            )
        feature = f"{output_dir}/{names[0]}"
        result = {"feature_dir": feature}
        # Step 1.5 stops without a plan and writes a score-zero review.
        feature_path = repo / feature
        if not os.path.lexists(feature_path / "TestPlan.md") and review_score_is_zero(
            feature_path / "TestPlanReview.md"
        ):
            result["no_acceptance_criteria"] = True
        return result
    fail(f"unsupported test-plan task: {command}")


schema = json.loads(Path(sys.argv[1]).read_text())
# Fullsend's post-loop sweep passes an empty TARGET_REPO_DIR. Failing there
# keeps a divergent self-report from passing on schema alone; the post-hook
# needs the matching workspace anyway.
repo_dir = os.environ.get("TARGET_REPO_DIR", "")
if not repo_dir or not has_mode(Path(repo_dir), stat.S_ISDIR):
    fail("TARGET_REPO_DIR does not name the downloaded workspace, so the result cannot be derived")
derived = derive(Path(repo_dir), os.environ.get("FULLSEND_TASK", ""))
validate(instance=derived, schema=schema)

# lstat-based: a symlinked output directory must not redirect the result read or write.
if os.path.lexists(RESULT.parent) and not has_mode(RESULT.parent, stat.S_ISDIR):
    fail(f"{RESULT.parent} exists but is not a real directory (symlink or other file); refusing to use it")

if os.path.lexists(RESULT):
    reported = json.loads(RESULT.read_text())
    validate(instance=reported, schema=schema)
    if reported["feature_dir"] != derived["feature_dir"] or (reported.get("no_acceptance_criteria") is True) != (
        derived.get("no_acceptance_criteria") is True
    ):
        fail(
            f"agent-result.json {json.dumps(reported, sort_keys=True)} disagrees with the "
            f"workspace-derived result {json.dumps(derived, sort_keys=True)}"
        )
    print(f"agent-result.json matches the workspace-derived result: {json.dumps(derived, sort_keys=True)}")
else:
    if not os.path.lexists(RESULT.parent):
        RESULT.parent.mkdir()
    RESULT.write_text(json.dumps(derived) + "\n")
    print(f"agent-result.json was missing; wrote the workspace-derived result: {json.dumps(derived, sort_keys=True)}")
PY
