#!/usr/bin/env bash
set -euo pipefail

: "${FULLSEND_OUTPUT_SCHEMA:?FULLSEND_OUTPUT_SCHEMA must be set}"

# Derive the result from the downloaded workspace and the task instead of
# trusting the agent to write it. A missing output/agent-result.json is filled
# in with the derived value; an agent-written one must agree with it.
python3 - "$FULLSEND_OUTPUT_SCHEMA" <<'PY'
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path

from jsonschema import validate

RESULT = Path("output/agent-result.json")
FEATURE_MARKERS = ("TestPlanReview.md", ".source-strategy.md")
# Written by pre-test-plan.sh before a case-generation run; holds the plan and README digests.
BASELINE = ".test-plan-cases-baseline.json"
INDEX_LINK = "test_cases/INDEX.md"
MARKER_TEXT = " and ".join(FEATURE_MARKERS)


def fail(message):
    sys.exit(f"FAIL: {message}")


def has_mode(path, check):
    try:
        return check(path.lstat().st_mode)
    except FileNotFoundError:
        return False


def relative_dir(value, label):
    # Harmless "./" components are dropped; ".." and other empty components stay rejected.
    parts = [part for part in value.rstrip("/").split("/") if part != "."]
    if not parts or "\\" in value or any(part in ("", "..") for part in parts):
        fail(f"{label} must be a relative path inside the target workspace, got {value!r}")
    return "/".join(parts)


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


def read_regular(path):
    if not has_mode(path, stat.S_ISREG):
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if has_mode(path, stat.S_ISREG) else None


def frontmatter_lines(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return []
    body = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        body.append(line)
    return body


def plain_scalar(raw):
    """Reduce a YAML scalar's source text to its value: drop a trailing comment and surrounding quotes."""
    raw = raw.strip()
    if raw[:1] in ("'", '"'):
        end = raw.find(raw[0], 1)
        return raw[1:end] if end > 0 else raw
    return re.sub(r"\s+#.*$", "", raw).strip()


def frontmatter_value(text, key):
    for line in frontmatter_lines(text):
        match = re.fullmatch(rf"{key}:\s*(.*?)\s*", line)
        if match:
            return plain_scalar(match.group(1))
    return ""


def has_objective_numbers(text):
    """True when `objectives` is a flow (`[1, 2]`) or block (`- 1`) list that starts with a number."""
    lines = frontmatter_lines(text)
    for index, line in enumerate(lines):
        match = re.fullmatch(r"objectives:\s*(.*?)\s*", line)
        if not match:
            continue
        value = match.group(1)
        if value and not value.startswith("#"):
            return re.match(r"\[\s*['\"]?\d+", value) is not None
        for item in lines[index + 1 :]:
            if item.strip() and not item.lstrip().startswith("#"):
                return re.match(r"\s*-\s+['\"]?\d+", item) is not None
        return False
    return False


def case_names(feature_path):
    cases = feature_path / "test_cases"
    if not has_mode(cases, stat.S_ISDIR):
        return []
    return sorted(
        child.name
        for child in cases.iterdir()
        if (child.name == "INDEX.md" or re.fullmatch(r"TC-[A-Za-z0-9]+-\d+\.md", child.name))
        and has_mode(child, stat.S_ISREG)
    )


def require_completed_cases_run(feature_path, feature):
    """Fail unless this run updated the plan and README and left valid, indexed test cases."""
    try:
        baseline = json.loads(read_regular(feature_path / BASELINE) or "")
        if not isinstance(baseline, dict):
            raise ValueError("baseline must be an object")
    except ValueError:
        fail(f"{feature}/{BASELINE} is missing or unreadable, so the case run cannot be shown to have updated the plan")
    summaries = {}
    for name in ("TestPlan.md", "README.md"):
        summaries[name] = digest(feature_path / name)
        if summaries[name] is None:
            fail(f"case generation did not leave {feature}/{name}")
    before_cases = baseline.get("test_cases")
    before_cases = before_cases if isinstance(before_cases, dict) else {}
    # A first run must update both summary documents. A regeneration, which started with cases on
    # disk, may leave identical summaries, so a rewritten or new case file or index also counts.
    cases_rewritten = bool(before_cases) and any(
        digest(feature_path / "test_cases" / name) != before_cases.get(name) for name in case_names(feature_path)
    )
    for name, current in summaries.items():
        if current == baseline.get(name) and not cases_rewritten:
            fail(f"case generation did not update {feature}/{name}")
        if INDEX_LINK not in read_regular(feature_path / name):
            fail(f"{feature}/{name} does not link {INDEX_LINK}")
    cases = feature_path / "test_cases"
    if not has_mode(cases, stat.S_ISDIR):
        fail(f"case generation did not create a real directory {feature}/test_cases/")
    index = read_regular(cases / "INDEX.md")
    if not index or not index.strip():
        fail(f"case generation did not write a non-empty {feature}/{INDEX_LINK}")
    case_files = sorted(
        child
        for child in cases.iterdir()
        if re.fullmatch(r"TC-[A-Za-z0-9]+-\d+\.md", child.name) and has_mode(child, stat.S_ISREG)
    )
    if not case_files:
        fail(f"case generation wrote {INDEX_LINK} but no TC-*.md test case under {feature}/test_cases/")
    for child in case_files:
        text = read_regular(child)
        problems = []
        if frontmatter_value(text, "test_case_id") != child.stem:
            problems.append("test_case_id must match the file name")
        if frontmatter_value(text, "priority") not in ("P0", "P1", "P2"):
            problems.append("priority must be P0, P1 or P2")
        if not has_objective_numbers(text):
            problems.append("objectives must list at least one objective number")
        if child.name not in index:
            problems.append(f"{INDEX_LINK} does not list it")
        if problems:
            fail(f"invalid test case {feature}/test_cases/{child.name}: {'; '.join(problems)}")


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
        require_completed_cases_run(path, feature)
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
