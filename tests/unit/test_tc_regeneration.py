"""Unit tests for scripts/tc_regeneration.py"""

import pytest

from scripts import tc_regeneration


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Start every test from an interactive environment."""
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("CLAUDE_NON_INTERACTIVE", raising=False)


def _make_test_cases(feature_dir, count=3):
    test_cases_dir = feature_dir / "test_cases"
    test_cases_dir.mkdir()
    for i in range(1, count + 1):
        (test_cases_dir / f"TC-E2E-{i:03d}.md").write_text(f"# TC-E2E-{i:03d}\n")


class TestTCRegenerationCheck:
    """Tests for tc_regeneration.py check command."""

    def test_create_mode_no_test_cases_dir(self, tmp_path, run_cli):
        """Returns create mode when test_cases directory doesn't exist."""
        exit_code, result = run_cli(tc_regeneration.main, ["check", str(tmp_path)])

        assert exit_code == 0
        assert result == {"mode": "create", "existing_count": 0, "files": [], "next": "proceed"}

    def test_create_mode_empty_test_cases_dir(self, tmp_path, run_cli):
        """Returns create mode when test_cases directory has no TC files."""
        (tmp_path / "test_cases").mkdir()

        exit_code, result = run_cli(tc_regeneration.main, ["check", str(tmp_path)])

        assert exit_code == 0
        assert result["mode"] == "create"
        assert result["next"] == "proceed"

    def test_regenerate_mode_with_existing_tcs(self, tmp_path, run_cli):
        """Returns regenerate mode and prompts when TC files exist in an interactive session."""
        _make_test_cases(tmp_path)

        exit_code, result = run_cli(tc_regeneration.main, ["check", str(tmp_path)])

        assert exit_code == 0
        assert result["mode"] == "regenerate"
        assert result["existing_count"] == 3
        assert len(result["files"]) == 3
        assert all("TC-" in f for f in result["files"])
        assert result["next"] == "prompt_user"

    @pytest.mark.parametrize(
        "env_vars, expected_next",
        [
            pytest.param({}, "prompt_user", id="interactive"),
            pytest.param({"CI": "true"}, "proceed", id="ci"),
            pytest.param({"CLAUDE_NON_INTERACTIVE": "true"}, "proceed", id="non-interactive-true"),
            pytest.param({"CLAUDE_NON_INTERACTIVE": "false"}, "prompt_user", id="non-interactive-false"),
            pytest.param({"CLAUDE_NON_INTERACTIVE": "false", "CI": "true"}, "proceed", id="non-interactive-false-ci"),
        ],
    )
    def test_regenerate_mode_next_follows_interactivity(self, tmp_path, run_cli, monkeypatch, env_vars, expected_next):
        _make_test_cases(tmp_path)
        for name, value in env_vars.items():
            monkeypatch.setenv(name, value)

        exit_code, result = run_cli(tc_regeneration.main, ["check", str(tmp_path)])

        assert exit_code == 0
        assert result["mode"] == "regenerate"
        assert result["next"] == expected_next

    @pytest.mark.parametrize(
        "env_vars",
        [
            pytest.param({}, id="interactive"),
            pytest.param({"CI": "true"}, id="ci"),
            pytest.param({"CLAUDE_NON_INTERACTIVE": "true"}, id="non-interactive-true"),
            pytest.param({"CLAUDE_NON_INTERACTIVE": "false"}, id="non-interactive-false"),
        ],
    )
    def test_create_mode_never_prompts(self, tmp_path, run_cli, monkeypatch, env_vars):
        for name, value in env_vars.items():
            monkeypatch.setenv(name, value)

        exit_code, result = run_cli(tc_regeneration.main, ["check", str(tmp_path)])

        assert exit_code == 0
        assert result["mode"] == "create"
        assert result["next"] == "proceed"
