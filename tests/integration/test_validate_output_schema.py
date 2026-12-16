"""Contracts for the Fullsend test-plan validation script (.fullsend/test-plan/validate-output-schema.sh)."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.consts.fullsend_constants import (
    FULLSEND_CASES_INDEX,
    FULLSEND_CASES_LINK,
    FULLSEND_NO_AC_REVIEW,
    FULLSEND_READY_REVIEW,
    FULLSEND_SOURCE_STRATEGY,
    FULLSEND_TEST_CASE,
)

HARNESS_DIR = Path(__file__).resolve().parents[2] / ".fullsend" / "test-plan"
VALIDATOR = HARNESS_DIR / "validate-output-schema.sh"
POST_HOOK = HARNESS_DIR / "post-test-plan.py"
PRE_HOOK = HARNESS_DIR / "pre-test-plan.sh"
BASELINE_NAME = ".test-plan-cases-baseline.json"
CREATE_TASK = "/test-plan-create RHAISTRAT-123 --output-dir plans"
CASES_TASK = "/test-plan-create-cases plans/example_feature"


def _write_feature(repo: Path, name: str = "example_feature", review: str = FULLSEND_READY_REVIEW, plan: bool = True):
    feature = repo / "plans" / name
    feature.mkdir(parents=True)
    (feature / "TestPlanReview.md").write_text(review, encoding="utf-8")
    (feature / ".source-strategy.md").write_text(FULLSEND_SOURCE_STRATEGY, encoding="utf-8")
    (feature / ".test-plan-output-dir.json").write_text(json.dumps({"output_dir": str(feature.parent)}))
    if plan:
        (feature / "TestPlan.md").write_text("# Test plan\n", encoding="utf-8")
        (feature / "README.md").write_text("# Feature\n", encoding="utf-8")
    return feature


def _digests(feature: Path) -> dict:
    return {
        name: hashlib.sha256((feature / name).read_bytes()).hexdigest() if (feature / name).exists() else None
        for name in ("TestPlan.md", "README.md")
    }


def _complete_cases_run(feature: Path, *, baseline: bool = True) -> None:
    """Record the pre-run baseline, then leave what a finished /test-plan-create-cases run leaves."""
    if baseline:
        (feature / BASELINE_NAME).write_text(json.dumps(_digests(feature)), encoding="utf-8")
    for name in ("TestPlan.md", "README.md"):
        with (feature / name).open("a", encoding="utf-8") as stream:
            stream.write(FULLSEND_CASES_LINK)
    cases = feature / "test_cases"
    cases.mkdir()
    (cases / "INDEX.md").write_text(FULLSEND_CASES_INDEX, encoding="utf-8")
    (cases / "TC-E2E-001.md").write_text(FULLSEND_TEST_CASE, encoding="utf-8")


def _fake_checkout(root: Path) -> Path:
    """A minimal producer checkout that pre-test-plan.sh accepts."""
    root.mkdir(parents=True)
    (root / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (root / "scripts").mkdir()
    (root / "scripts" / "bootstrap.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    for skill in (
        "test-plan-create",
        "test-plan-create-cases",
        "test-plan-analyze-endpoints",
        "test-plan-analyze-infra",
        "test-plan-analyze-risks",
        "test-plan-review",
    ):
        (root / "skills" / skill).mkdir(parents=True)
        (root / "skills" / skill / "SKILL.md").write_text("---\nname: x\n---\n", encoding="utf-8")
    return root


def _run_pre_hook(repo: Path, task: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(PRE_HOOK)],
        env={
            "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}",
            "TARGET_REPO_DIR": str(repo),
            "FULLSEND_TASK": task,
        },
        capture_output=True,
        text=True,
        check=False,
    )


def _run_post_hook(iteration: Path, repo: Path, task: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(POST_HOOK)],
        env={
            "FULLSEND_VALIDATED_ITERATION_DIR": str(iteration / "output"),
            "REPO_DIR": str(repo),
            "FULLSEND_TASK": task,
        },
        capture_output=True,
        text=True,
        check=False,
    )


def _run_validator(iteration: Path, repo: Path | str, task: str) -> subprocess.CompletedProcess[str]:
    iteration.mkdir(parents=True, exist_ok=True)
    return subprocess.run(
        ["bash", str(VALIDATOR)],
        cwd=iteration,
        env={
            # python3 must resolve to an interpreter with jsonschema, as on the Fullsend host.
            "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}",
            "FULLSEND_OUTPUT_SCHEMA": str(HARNESS_DIR / "result.schema.json"),
            "TARGET_REPO_DIR": str(repo),
            "FULLSEND_TASK": task,
        },
        capture_output=True,
        text=True,
        check=False,
    )


def _result(iteration: Path) -> dict:
    return json.loads((iteration / "output" / "agent-result.json").read_text(encoding="utf-8"))


def _write_agent_result(iteration: Path, result: dict) -> None:
    (iteration / "output").mkdir(parents=True)
    (iteration / "output" / "agent-result.json").write_text(json.dumps(result), encoding="utf-8")


class TestDerivedResult:
    """The agent wrote no agent-result.json: the validator derives and writes it."""

    @pytest.mark.parametrize(
        ("task", "review", "plan", "expected"),
        [
            pytest.param(
                CREATE_TASK, FULLSEND_READY_REVIEW, True, {"feature_dir": "plans/example_feature"}, id="create"
            ),
            pytest.param(
                CREATE_TASK,
                FULLSEND_NO_AC_REVIEW,
                False,
                {"feature_dir": "plans/example_feature", "no_acceptance_criteria": True},
                id="create-no-acceptance-criteria",
            ),
            pytest.param(
                CREATE_TASK,
                FULLSEND_NO_AC_REVIEW,
                True,
                {"feature_dir": "plans/example_feature"},
                id="create-score-zero-with-plan",
            ),
            pytest.param(
                CREATE_TASK,
                FULLSEND_READY_REVIEW,
                False,
                {"feature_dir": "plans/example_feature"},
                id="create-no-plan-nonzero-score",
            ),
            pytest.param(
                CASES_TASK, FULLSEND_READY_REVIEW, True, {"feature_dir": "plans/example_feature"}, id="create-cases"
            ),
            pytest.param(
                CASES_TASK + "/",
                FULLSEND_READY_REVIEW,
                True,
                {"feature_dir": "plans/example_feature"},
                id="create-cases-trailing-slash",
            ),
        ],
    )
    def test_writes_workspace_derived_result(
        self, tmp_path: Path, task: str, review: str, plan: bool, expected: dict
    ) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo, review=review, plan=plan)
        if task.startswith("/test-plan-create-cases"):
            _complete_cases_run(feature)
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, task)

        assert result.returncode == 0, result.stderr
        assert _result(iteration) == expected

    @pytest.mark.parametrize(
        ("task", "expected"),
        [
            pytest.param("/test-plan-create RHAISTRAT-123 --output-dir ./plans", "plans/example_feature", id="create"),
            pytest.param(
                "/test-plan-create RHAISTRAT-123 --output-dir plans/./", "plans/example_feature", id="create-dot"
            ),
            pytest.param("/test-plan-create-cases ./plans/./example_feature", "plans/example_feature", id="cases"),
            pytest.param("/test-plan-create-cases ./plans/example_feature/.", "plans/example_feature", id="cases-tail"),
        ],
    )
    def test_dot_components_derive_the_canonical_path(self, tmp_path: Path, task: str, expected: str) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo)
        if "cases" in task:
            _complete_cases_run(feature)
        iteration = tmp_path / "iteration-1"
        _write_agent_result(iteration, {"feature_dir": expected})

        result = _run_validator(iteration, repo, task)

        assert result.returncode == 0, result.stderr
        assert _result(iteration) == {"feature_dir": expected}

    @pytest.mark.parametrize(
        ("task", "reported"),
        [
            pytest.param(CREATE_TASK.replace(" plans", " ./plans"), "./plans/example_feature", id="create"),
            pytest.param("/test-plan-create-cases ./plans/example_feature", "./plans/example_feature", id="cases"),
            pytest.param(
                "/test-plan-create-cases ./plans/example_feature", "plans/./example_feature", id="cases-inner"
            ),
        ],
    )
    def test_agent_result_must_use_the_canonical_path(self, tmp_path: Path, task: str, reported: str) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo)
        if "cases" in task:
            _complete_cases_run(feature)
        iteration = tmp_path / "iteration-1"
        _write_agent_result(iteration, {"feature_dir": reported})

        result = _run_validator(iteration, repo, task)

        assert result.returncode != 0
        assert "disagrees with the workspace-derived result" in result.stderr
        assert '"feature_dir": "plans/example_feature"' in result.stderr

    @pytest.mark.parametrize(
        "task",
        [
            pytest.param("/test-plan-create RHAISTRAT-123 --output-dir ./plans/../plans", id="create"),
            pytest.param("/test-plan-create-cases ./plans/../plans/example_feature", id="cases"),
        ],
    )
    def test_dot_dot_components_stay_rejected(self, tmp_path: Path, task: str) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo)
        _complete_cases_run(feature)
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, task)

        assert result.returncode != 0
        assert "must be a relative path inside the target workspace" in result.stderr
        assert not (iteration / "output" / "agent-result.json").exists()

    @pytest.mark.parametrize("task", [CREATE_TASK, CASES_TASK], ids=["create", "cases"])
    def test_symlinked_path_component_stays_rejected_with_dot_arguments(self, tmp_path: Path, task: str) -> None:
        repo = tmp_path / "workspace"
        real = _write_feature(tmp_path / "elsewhere")
        _complete_cases_run(real)
        (repo / "plans").mkdir(parents=True)
        (repo / "plans" / "example_feature").symlink_to(real, target_is_directory=True)
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, task.replace(" plans", " ./plans"))

        assert result.returncode != 0
        assert "feature directory" in result.stderr
        assert not (iteration / "output" / "agent-result.json").exists()

    def test_ignores_directories_without_both_markers(self, tmp_path: Path) -> None:
        repo = tmp_path / "workspace"
        _write_feature(repo)
        partial = repo / "plans" / "partial_feature"
        partial.mkdir()
        (partial / "TestPlanReview.md").write_text(FULLSEND_READY_REVIEW, encoding="utf-8")
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, CREATE_TASK)

        assert result.returncode == 0, result.stderr
        assert _result(iteration) == {"feature_dir": "plans/example_feature"}

    @pytest.mark.parametrize(
        ("task", "review", "plan"),
        [
            pytest.param(CREATE_TASK, FULLSEND_NO_AC_REVIEW, False, id="no-acceptance-criteria"),
            pytest.param(CASES_TASK, FULLSEND_READY_REVIEW, True, id="create-cases"),
        ],
    )
    def test_post_hook_publishes_from_derived_result(self, tmp_path: Path, task: str, review: str, plan: bool) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo, review=review, plan=plan)
        if task == CASES_TASK:
            _complete_cases_run(feature)
        output_base = tmp_path / "host output"
        iteration = output_base / "sandbox" / "iteration-1"

        validation = _run_validator(iteration, repo, task)
        post = _run_post_hook(iteration, repo, task)

        assert validation.returncode == 0, validation.stderr
        assert post.returncode == 0, post.stderr
        published = output_base / "plans" / "example_feature"
        assert (published / "TestPlanReview.md").read_text(encoding="utf-8") == review
        assert (published / "TestPlan.md").exists() is plan
        if task == CASES_TASK:
            assert (published / "test_cases" / "TC-E2E-001.md").read_text(encoding="utf-8") == FULLSEND_TEST_CASE


class TestWorkspaceStateFailures:
    """Validation fails, naming the workspace state, when no single feature dir can be derived."""

    def test_fails_without_feature_dir(self, tmp_path: Path) -> None:
        repo = tmp_path / "workspace"
        (repo / "plans").mkdir(parents=True)
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, CREATE_TASK)

        assert result.returncode != 0
        assert "expected exactly one feature directory under plans/" in result.stderr
        assert "found 0: none" in result.stderr
        assert not (iteration / "output" / "agent-result.json").exists()

    def test_fails_with_two_feature_dirs_and_names_both(self, tmp_path: Path) -> None:
        repo = tmp_path / "workspace"
        _write_feature(repo, "first_feature")
        _write_feature(repo, "second_feature")
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, CREATE_TASK)

        assert result.returncode != 0
        assert "found 2: plans/first_feature, plans/second_feature" in result.stderr
        assert not (iteration / "output" / "agent-result.json").exists()

    def test_fails_when_cases_feature_dir_is_missing(self, tmp_path: Path) -> None:
        repo = tmp_path / "workspace"
        repo.mkdir()
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, CASES_TASK)

        assert result.returncode != 0
        assert "workspace has no feature directory plans/example_feature/" in result.stderr
        assert not (iteration / "output" / "agent-result.json").exists()

    def test_fails_without_workspace_even_with_agent_result(self, tmp_path: Path) -> None:
        iteration = tmp_path / "iteration-1"
        _write_agent_result(iteration, {"feature_dir": "plans/example_feature"})

        result = _run_validator(iteration, "", CREATE_TASK)

        assert result.returncode != 0
        assert "TARGET_REPO_DIR does not name the downloaded workspace" in result.stderr

    @pytest.mark.parametrize("seed_external_result", [False, True], ids=["empty-target", "existing-result"])
    def test_fails_when_output_is_a_symlink(self, tmp_path: Path, seed_external_result: bool) -> None:
        repo = tmp_path / "workspace"
        _write_feature(repo)
        iteration = tmp_path / "iteration-1"
        iteration.mkdir()
        external = tmp_path / "external"
        external.mkdir()
        if seed_external_result:
            (external / "agent-result.json").write_text(json.dumps({"feature_dir": "plans/example_feature"}))
        (iteration / "output").symlink_to(external, target_is_directory=True)

        result = _run_validator(iteration, repo, CREATE_TASK)

        assert result.returncode != 0
        assert "not a real directory" in result.stderr
        assert (iteration / "output").is_symlink()
        assert [path.name for path in external.iterdir()] == (["agent-result.json"] if seed_external_result else [])


class TestAgentResultCrossCheck:
    """An agent-written agent-result.json must agree with the derived result."""

    @pytest.mark.parametrize(
        ("review", "plan", "reported"),
        [
            pytest.param(FULLSEND_READY_REVIEW, True, {"feature_dir": "plans/example_feature"}, id="plan"),
            pytest.param(
                FULLSEND_READY_REVIEW,
                True,
                {"feature_dir": "plans/example_feature", "no_acceptance_criteria": False},
                id="explicit-false",
            ),
            pytest.param(
                FULLSEND_NO_AC_REVIEW,
                False,
                {"feature_dir": "plans/example_feature", "no_acceptance_criteria": True},
                id="no-acceptance-criteria",
            ),
        ],
    )
    def test_passes_when_agent_result_agrees(self, tmp_path: Path, review: str, plan: bool, reported: dict) -> None:
        repo = tmp_path / "workspace"
        _write_feature(repo, review=review, plan=plan)
        iteration = tmp_path / "iteration-1"
        _write_agent_result(iteration, reported)

        result = _run_validator(iteration, repo, CREATE_TASK)

        assert result.returncode == 0, result.stderr
        assert "matches the workspace-derived result" in result.stdout
        assert _result(iteration) == reported

    @pytest.mark.parametrize(
        ("task", "review", "plan", "reported"),
        [
            pytest.param(
                CREATE_TASK, FULLSEND_READY_REVIEW, True, {"feature_dir": "plans/other_feature"}, id="feature-dir"
            ),
            pytest.param(
                CREATE_TASK,
                FULLSEND_READY_REVIEW,
                True,
                {"feature_dir": "plans/example_feature", "no_acceptance_criteria": True},
                id="claims-no-acceptance-criteria",
            ),
            pytest.param(
                CREATE_TASK,
                FULLSEND_NO_AC_REVIEW,
                False,
                {"feature_dir": "plans/example_feature"},
                id="omits-no-acceptance-criteria",
            ),
            pytest.param(
                CASES_TASK,
                FULLSEND_READY_REVIEW,
                True,
                {"feature_dir": "plans/example_feature", "no_acceptance_criteria": True},
                id="create-cases-no-acceptance-criteria",
            ),
        ],
    )
    def test_fails_when_agent_result_disagrees(
        self, tmp_path: Path, task: str, review: str, plan: bool, reported: dict
    ) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo, review=review, plan=plan)
        if task == CASES_TASK:
            _complete_cases_run(feature)
        iteration = tmp_path / "iteration-1"
        _write_agent_result(iteration, reported)

        result = _run_validator(iteration, repo, task)

        assert result.returncode != 0
        assert "disagrees with the workspace-derived result" in result.stderr
        assert _result(iteration) == reported

    def test_fails_when_agent_result_breaks_schema(self, tmp_path: Path) -> None:
        repo = tmp_path / "workspace"
        _write_feature(repo)
        iteration = tmp_path / "iteration-1"
        _write_agent_result(iteration, {"feature_dir": "plans/example_feature", "extra": 1})

        result = _run_validator(iteration, repo, CREATE_TASK)

        assert result.returncode != 0
        assert "Additional properties are not allowed" in result.stderr


class TestCaseRunEvidence:
    """/test-plan-create-cases succeeds only when this run updated the plan and README and wrote valid cases."""

    def test_index_only_run_fails(self, tmp_path: Path) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo)
        (feature / BASELINE_NAME).write_text(json.dumps(_digests(feature)), encoding="utf-8")
        (feature / "test_cases").mkdir()
        (feature / "test_cases" / "INDEX.md").write_text(FULLSEND_CASES_INDEX, encoding="utf-8")
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, CASES_TASK)

        assert result.returncode != 0
        assert "case generation did not update plans/example_feature/TestPlan.md" in result.stderr
        assert not (iteration / "output" / "agent-result.json").exists()

    def test_index_without_test_case_files_fails_even_when_plan_and_readme_changed(self, tmp_path: Path) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo)
        _complete_cases_run(feature)
        (feature / "test_cases" / "TC-E2E-001.md").unlink()
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, CASES_TASK)

        assert result.returncode != 0
        assert "no TC-*.md test case" in result.stderr
        assert not (iteration / "output" / "agent-result.json").exists()

    def test_unchanged_readme_fails(self, tmp_path: Path) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo)
        _complete_cases_run(feature)
        baseline = json.loads((feature / BASELINE_NAME).read_text(encoding="utf-8"))
        (feature / "README.md").write_text("# Feature\n", encoding="utf-8")
        assert baseline["README.md"] == _digests(feature)["README.md"]
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, CASES_TASK)

        assert result.returncode != 0
        assert "case generation did not update plans/example_feature/README.md" in result.stderr

    def test_plan_without_index_link_fails(self, tmp_path: Path) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo)
        _complete_cases_run(feature)
        (feature / "TestPlan.md").write_text("# Test plan\nedited\n", encoding="utf-8")
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, CASES_TASK)

        assert result.returncode != 0
        assert "TestPlan.md does not link test_cases/INDEX.md" in result.stderr

    def test_missing_baseline_fails(self, tmp_path: Path) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo)
        _complete_cases_run(feature, baseline=False)
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, CASES_TASK)

        assert result.returncode != 0
        assert f"{BASELINE_NAME} is missing or unreadable" in result.stderr

    @pytest.mark.parametrize(
        ("case_text", "index_text", "message"),
        [
            pytest.param(FULLSEND_TEST_CASE.replace("TC-E2E-001", "TC-E2E-002", 1), None, "test_case_id", id="id"),
            pytest.param(
                FULLSEND_TEST_CASE.replace("objectives: [1]", "objectives: []"), None, "objectives", id="objectives"
            ),
            pytest.param(FULLSEND_TEST_CASE.replace("priority: P0", "priority: high"), None, "priority", id="priority"),
            pytest.param(FULLSEND_TEST_CASE, "# Test cases\n", "does not list it", id="unindexed"),
        ],
    )
    def test_invalid_test_case_fails(
        self, tmp_path: Path, case_text: str, index_text: str | None, message: str
    ) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo)
        _complete_cases_run(feature)
        (feature / "test_cases" / "TC-E2E-001.md").write_text(case_text, encoding="utf-8")
        if index_text is not None:
            (feature / "test_cases" / "INDEX.md").write_text(index_text, encoding="utf-8")
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, CASES_TASK)

        assert result.returncode != 0
        assert "invalid test case plans/example_feature/test_cases/TC-E2E-001.md" in result.stderr
        assert message in result.stderr

    @pytest.mark.parametrize(
        "case_text",
        [
            pytest.param(FULLSEND_TEST_CASE.replace("TC-E2E-001\nsource", '"TC-E2E-001"\nsource', 1), id="quoted-id"),
            pytest.param(FULLSEND_TEST_CASE.replace("priority: P0", 'priority: "P0"'), id="quoted-priority"),
            pytest.param(FULLSEND_TEST_CASE.replace("priority: P0", "priority: P0  # note"), id="priority-comment"),
            pytest.param(FULLSEND_TEST_CASE.replace("objectives: [1]", "objectives:\n  - 1\n  - 2"), id="block-list"),
            pytest.param(FULLSEND_TEST_CASE.replace("objectives: [1]", "objectives:\n- 1"), id="flush-block-list"),
            pytest.param(
                FULLSEND_TEST_CASE.replace("objectives: [1]", "objectives: [ 1, 2 ]  # all"), id="flow-comment"
            ),
        ],
    )
    def test_yaml_equivalent_frontmatter_passes(self, tmp_path: Path, case_text: str) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo)
        _complete_cases_run(feature)
        (feature / "test_cases" / "TC-E2E-001.md").write_text(case_text, encoding="utf-8")
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, CASES_TASK)

        assert result.returncode == 0, result.stderr
        assert _result(iteration) == {"feature_dir": "plans/example_feature"}

    def test_empty_block_objectives_fail(self, tmp_path: Path) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo)
        _complete_cases_run(feature)
        case_text = FULLSEND_TEST_CASE.replace("objectives: [1]", "objectives:")
        (feature / "test_cases" / "TC-E2E-001.md").write_text(case_text, encoding="utf-8")

        result = _run_validator(tmp_path / "iteration-1", repo, CASES_TASK)

        assert result.returncode != 0
        assert "objectives" in result.stderr

    def _regenerate(self, feature: Path, *, rewrite_case: bool) -> None:
        """Leave a feature that already had cases, record the baseline, then rerun with identical summaries."""
        _complete_cases_run(feature, baseline=False)
        (feature / BASELINE_NAME).write_text(
            json.dumps(
                {
                    **_digests(feature),
                    "test_cases": {
                        name: hashlib.sha256((feature / "test_cases" / name).read_bytes()).hexdigest()
                        for name in ("INDEX.md", "TC-E2E-001.md")
                    },
                }
            ),
            encoding="utf-8",
        )
        if rewrite_case:
            case = feature / "test_cases" / "TC-E2E-001.md"
            case.write_text(case.read_text(encoding="utf-8") + "\nRegenerated.\n", encoding="utf-8")

    def test_regeneration_with_identical_summaries_passes_when_a_case_changed(self, tmp_path: Path) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo)
        self._regenerate(feature, rewrite_case=True)
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, CASES_TASK)

        assert result.returncode == 0, result.stderr
        assert _result(iteration) == {"feature_dir": "plans/example_feature"}

    def test_regeneration_that_changes_nothing_fails(self, tmp_path: Path) -> None:
        repo = tmp_path / "workspace"
        feature = _write_feature(repo)
        self._regenerate(feature, rewrite_case=False)

        result = _run_validator(tmp_path / "iteration-1", repo, CASES_TASK)

        assert result.returncode != 0
        assert "case generation did not update plans/example_feature/TestPlan.md" in result.stderr


class TestPreHook:
    """pre-test-plan.sh inspects the task before the agent starts."""

    @pytest.mark.parametrize("output_dir", ["plans", "./plans", "plans/./"])
    def test_create_rejects_a_preexisting_feature_without_publishing_it(self, tmp_path: Path, output_dir: str) -> None:
        repo = _fake_checkout(tmp_path / "checkout")
        _write_feature(repo)
        task = f"/test-plan-create RHAISTRAT-123 --output-dir {output_dir}"

        pre = _run_pre_hook(repo, task)

        # No agent ran, so the validation loop and the post-hook are never reached.
        assert pre.returncode != 0
        assert "--output-dir already holds feature directories from an earlier run: plans/example_feature" in pre.stderr
        assert not (repo / ".claude").exists()
        assert (repo / "plans" / "example_feature" / "TestPlanReview.md").read_text() == FULLSEND_READY_REVIEW

    def test_old_plan_alone_would_otherwise_pass_validation(self, tmp_path: Path) -> None:
        """Why the pre-hook is needed: the validator alone accepts a lone old plan and the post-hook publishes it."""
        repo = tmp_path / "workspace"
        _write_feature(repo)
        output_base = tmp_path / "host output"
        iteration = output_base / "sandbox" / "iteration-1"

        validation = _run_validator(iteration, repo, CREATE_TASK)
        post = _run_post_hook(iteration, repo, CREATE_TASK)

        assert validation.returncode == 0, validation.stderr
        assert post.returncode == 0, post.stderr
        assert (output_base / "plans" / "example_feature" / "TestPlanReview.md").exists()

    def test_create_accepts_an_output_dir_without_feature_directories(self, tmp_path: Path) -> None:
        repo = _fake_checkout(tmp_path / "checkout")
        partial = repo / "plans" / "partial_feature"
        partial.mkdir(parents=True)
        (partial / "TestPlanReview.md").write_text(FULLSEND_READY_REVIEW, encoding="utf-8")

        pre = _run_pre_hook(repo, CREATE_TASK)

        assert pre.returncode == 0, pre.stderr
        assert (repo / ".claude" / "skills" / "test-plan-create").is_symlink()

    def test_cases_records_the_plan_and_readme_digests(self, tmp_path: Path) -> None:
        repo = _fake_checkout(tmp_path / "checkout")
        feature = _write_feature(repo)

        pre = _run_pre_hook(repo, "/test-plan-create-cases ./plans/example_feature")

        assert pre.returncode == 0, pre.stderr
        assert json.loads((feature / BASELINE_NAME).read_text(encoding="utf-8")) == _digests(feature)

    def test_regeneration_baseline_records_the_existing_cases(self, tmp_path: Path) -> None:
        repo = _fake_checkout(tmp_path / "checkout")
        feature = _write_feature(repo)
        _complete_cases_run(feature, baseline=False)

        pre = _run_pre_hook(repo, CASES_TASK)

        assert pre.returncode == 0, pre.stderr
        recorded = json.loads((feature / BASELINE_NAME).read_text(encoding="utf-8"))
        expected = {
            name: hashlib.sha256((feature / "test_cases" / name).read_bytes()).hexdigest()
            for name in ("INDEX.md", "TC-E2E-001.md")
        }
        assert recorded["test_cases"] == expected

    def test_cases_requires_an_existing_feature_directory(self, tmp_path: Path) -> None:
        repo = _fake_checkout(tmp_path / "checkout")

        pre = _run_pre_hook(repo, CASES_TASK)

        assert pre.returncode != 0
        assert "the workspace has no feature directory plans/example_feature/" in pre.stderr

    @pytest.mark.parametrize(
        "task", ["/test-plan-create-cases ../x", "/test-plan-create RHAISTRAT-1 --output-dir ./.."]
    )
    def test_dot_dot_stays_rejected(self, tmp_path: Path, task: str) -> None:
        repo = _fake_checkout(tmp_path / "checkout")

        pre = _run_pre_hook(repo, task)

        assert pre.returncode != 0
        assert "path must be relative and inside the target workspace" in pre.stderr

    def test_completed_cases_run_publishes_a_real_case_without_an_agent_result(self, tmp_path: Path) -> None:
        repo = _fake_checkout(tmp_path / "checkout")
        feature = _write_feature(repo)
        task = "/test-plan-create-cases ./plans/example_feature"
        assert _run_pre_hook(repo, task).returncode == 0
        # The agent now does the work of /test-plan-create-cases but writes no agent-result.json.
        _complete_cases_run(feature, baseline=False)
        output_base = tmp_path / "host output"
        iteration = output_base / "sandbox" / "iteration-1"

        validation = _run_validator(iteration, repo, task)
        post = _run_post_hook(iteration, repo, task)

        assert validation.returncode == 0, validation.stderr
        assert post.returncode == 0, post.stderr
        assert _result(iteration) == {"feature_dir": "plans/example_feature"}
        published = output_base / "plans" / "example_feature" / "test_cases"
        assert (published / "TC-E2E-001.md").read_text(encoding="utf-8") == FULLSEND_TEST_CASE

    def test_index_only_cases_run_fails_and_publishes_nothing(self, tmp_path: Path) -> None:
        repo = _fake_checkout(tmp_path / "checkout")
        feature = _write_feature(repo)
        assert _run_pre_hook(repo, CASES_TASK).returncode == 0
        (feature / "test_cases").mkdir()
        (feature / "test_cases" / "INDEX.md").write_text(FULLSEND_CASES_INDEX, encoding="utf-8")
        output_base = tmp_path / "host output"
        iteration = output_base / "sandbox" / "iteration-1"

        validation = _run_validator(iteration, repo, CASES_TASK)

        assert validation.returncode != 0
        assert "did not update" in validation.stderr
        assert not (iteration / "output" / "agent-result.json").exists()
        assert not (output_base / "plans").exists()
