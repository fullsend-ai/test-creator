"""
Regression tests for skill SKILL.md frontmatter keys.

Claude Code recognizes only the hyphenated ``allowed-tools`` key and silently
ignores unknown keys such as camelCase ``allowedTools`` (issue #131).
"""

import pytest

from scripts.utils.frontmatter_utils import read_frontmatter
from tests.constants import REPO_ROOT

SKILL_FRONTMATTER_DOCUMENTS = sorted((REPO_ROOT / "skills").glob("*/SKILL.md"))


class TestSkillAllowedToolsKey:
    def test_skill_documents_discovered(self):
        assert SKILL_FRONTMATTER_DOCUMENTS, "no skills/*/SKILL.md files found"

    @pytest.mark.parametrize("skill_md", SKILL_FRONTMATTER_DOCUMENTS, ids=lambda path: path.parent.name)
    def test_skill_uses_hyphenated_allowed_tools(self, skill_md):
        data, _ = read_frontmatter(skill_md)
        assert "allowedTools" not in data
        assert data.get("allowed-tools")
