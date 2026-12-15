"""Contracts for the Fullsend test-plan validation script (.fullsend/test-plan/validate-output-schema.sh)."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.consts.fullsend_constants import FULLSEND_NO_AC_REVIEW, FULLSEND_READY_REVIEW, FULLSEND_SOURCE_STRATEGY

HARNESS_DIR = Path(__file__).resolve().parents[2] / ".fullsend" / "test-plan"
VALIDATOR = HARNESS_DIR / "validate-output-schema.sh"
POST_HOOK = HARNESS_DIR / "post-test-plan.py"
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
        _write_feature(repo, review=review, plan=plan)
        iteration = tmp_path / "iteration-1"

        result = _run_validator(iteration, repo, task)

        assert result.returncode == 0, result.stderr
        assert _result(iteration) == expected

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
            (feature / "test_cases").mkdir()
            (feature / "test_cases" / "INDEX.md").write_text("# Cases\n", encoding="utf-8")
        output_base = tmp_path / "host output"
        iteration = output_base / "sandbox" / "iteration-1"

        validation = _run_validator(iteration, repo, task)
        post = subprocess.run(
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

        assert validation.returncode == 0, validation.stderr
        assert post.returncode == 0, post.stderr
        published = output_base / "plans" / "example_feature"
        assert (published / "TestPlanReview.md").read_text(encoding="utf-8") == review
        assert (published / "TestPlan.md").exists() is plan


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
        _write_feature(repo, review=review, plan=plan)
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
