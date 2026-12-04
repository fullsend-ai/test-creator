"""Unit tests for scripts/parse_strat.py — STRAT section extraction."""

import json
import tempfile
from pathlib import Path

import pytest

from scripts.parse_strat import _load_strat_content, main
from scripts.utils.strat_utils import (
    gate_inputs,
    parse_acceptance_criteria,
    parse_nfr,
    parse_out_of_scope,
    workflow_inputs,
)
from tests.consts.strategy_constants import (
    STRATEGY_WITHOUT_AC,
    STRATEGY_WITH_UNFETCHED_ATTACHMENT,
    STRAT_AC_INDENTED_DASH,
    STRAT_AC_INDENTED_DASH_WITH_NESTED,
    STRAT_AC_INDENTED_NUMBERED,
    STRAT_AC_JIRA_HASH_WITH_MARKDOWN_NUMBERS,
    STRAT_AC_JIRA_HASH_WRAPPED_PARAGRAPHS,
    STRAT_AC_MARKDOWN_DASH,
    STRAT_AC_MARKDOWN_LIST_THEN_PARAGRAPH,
    STRAT_AC_MARKDOWN_LIST_THEN_PARAGRAPHS,
    STRAT_AC_MARKDOWN_LIST_WITH_CONTINUATIONS,
    STRAT_AC_MARKDOWN_NUMBERED,
    STRAT_AC_PARAGRAPH_WITH_DASH_EXAMPLES,
    STRAT_NFR_BOLD_WITHOUT_COLON,
    STRAT_NFR_COLON_INSIDE_BOLD,
    STRAT_NFR_EMPTY_CATEGORY_TEXT,
)
from tests.helpers import strat_with_testability_heading
from tests.constants import (
    STRAT_AC_H2_PREFIX_COLLISION,
    STRAT_AC_H3_PREFIX_COLLISION,
    STRAT_AC_NUMBERED_LIST,
    STRAT_AC_NUMBERED_MULTI_PARAGRAPH,
    STRAT_AC_NUMBERED_NO_BLANK_LINES,
    STRAT_AC_NUMBERED_SINGLE_LINE,
    STRAT_AC_STAR_BULLETS_NO_BLANK_LINES,
    STRAT_NFR_WRAPPED_BULLET,
    STRAT_OOS_EM_DASH,
    STRAT_OOS_MIXED,
    STRAT_OOS_PLAIN_TEXT,
    STRAT_TESTABILITY_DEDUPED_AGAINST_MAIN_AC,
    STRAT_TESTABILITY_FOLDED_INTO_AC,
    STRAT_TESTABILITY_WITHOUT_MAIN_AC_SECTION,
)

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"


class TestParseAcceptanceCriteria:
    """Tests for acceptance criteria extraction from fetched STRAT content."""

    def test_extracts_acs_from_real_strat(self):
        content = (FIXTURES_DIR / "strat-1737.md").read_text()

        result = parse_acceptance_criteria(content)

        assert result["found"] is True
        assert result["count"] == 10
        assert all("Given" in ac["text"] or "given" in ac["text"] for ac in result["acceptance_criteria"])

    def test_no_ac_section(self):
        content = "h2. Strategy\n\nh3. Requirements\n\nSome text.\n\nh3. Risks\n\nSome risks.\n"

        result = parse_acceptance_criteria(content)

        assert result["found"] is False
        assert result["count"] == 0
        assert result["acceptance_criteria"] == []

    def test_empty_ac_section(self):
        content = "h3. Acceptance Criteria (Proposed -- requires PM/Engineering validation)\n\nh3. Effort Estimate\n"

        result = parse_acceptance_criteria(content)

        assert result["found"] is True
        assert result["count"] == 0

    @pytest.mark.parametrize(
        ("heading", "bullet", "next_heading"),
        [
            ("h3. Acceptance criteria", "*", "h3. Other information"),
            ("h2. Acceptance criteria", "#", "h2. Risks"),
            ("h2. Acceptance Criteria", "*", "h2. Risks"),
        ],
    )
    def test_jira_acceptance_heading_variants(self, heading, bullet, next_heading):
        content = (
            f"{heading}\n\n"
            f"{bullet} First criterion\n"
            f"{bullet} Second criterion\n\n"
            f"{next_heading}\n\n"
            "This is outside the acceptance criteria.\n"
        )

        result = workflow_inputs(content)

        assert result["status"] == "ok"
        assert result["ac_count"] == 2
        assert [item["text"] for item in result["ac_json"]["acceptance_criteria"]] == [
            "First criterion",
            "Second criterion",
        ]

    @pytest.mark.parametrize(
        ("content", "expected_texts"),
        [
            pytest.param(
                "h3. Acceptance Criteria (Proposed — requires PM/Engineering validation)\n\n"
                "# Given repeated image content, then cache affinity routes to the pod with the cached blocks\n\n"
                "h3. Effort Estimate\n\nSome effort.\n",
                ["Given repeated image content, then cache affinity routes to the pod with the cached blocks"],
                id="qualified-heading",
            ),
            pytest.param(
                "h3. Acceptance Criteria - Draft\n\n* An existing criterion\n",
                ["An existing criterion"],
                id="prefixed-qualifier",
            ),
            pytest.param(
                "h2. Acceptance criteria discussion\n\n* An open question\n",
                [],
                id="unrelated-h2-heading",
            ),
            pytest.param(
                "h3. Acceptance criteria discussion\n\n* An open question\n",
                [],
                id="unrelated-h3-heading",
            ),
            pytest.param(
                "h3. Feature\n\n"
                "*Done - Acceptance Criteria*\n\n"
                "* A criterion written under a bold label\n\n"
                "*Out of Scope*\n\n"
                "* An excluded item\n",
                [],
                id="bold-done-label",
            ),
            pytest.param(
                "h2. *Acceptance Criteria*\n\n"
                "h3. *Pipeline Execution*\n\n"
                "* Pipeline runs with MLflow logging\n\n"
                "h3. Strategy Acceptance Criteria\n\n"
                "* Given a pipeline completes, then MLflow contains its metrics\n\n"
                "h3. Effort Estimate\n\n"
                "* Excluded effort detail\n",
                ["Given a pipeline completes, then MLflow contains its metrics"],
                id="bold-heading-and-strategy-ac",
            ),
            pytest.param(
                "h3. Feature\n\n"
                "*Acceptance Criteria*\n\n"
                "* A criterion written under a bold label\n\n"
                "* A criterion ends with *bold text*\n\n"
                "*Out of Scope*\n\n"
                "* An excluded item\n",
                ["A criterion written under a bold label", "A criterion ends with *bold text*"],
                id="exact-bold-label",
            ),
        ],
    )
    def test_qualified_and_unsupported_headings(self, content, expected_texts):
        result = workflow_inputs(content)

        assert result["status"] == ("ok" if expected_texts else "no_acceptance_criteria")
        assert result["ac_json"]["count"] == len(expected_texts)
        assert [item["text"] for item in result["ac_json"]["acceptance_criteria"]] == expected_texts

    def test_multiline_ac_parsed_as_single_item(self):
        content = (FIXTURES_DIR / "strat-1737.md").read_text()

        result = parse_acceptance_criteria(content)

        first_ac = result["acceptance_criteria"][0]["text"]
        assert "Given" in first_ac
        assert "measured by" in first_ac

    def test_acceptance_criteria_have_sequential_num(self):
        result = parse_acceptance_criteria(STRAT_AC_NUMBERED_LIST)

        assert [ac["num"] for ac in result["acceptance_criteria"]] == [1, 2, 3]

    def test_numbered_list_acs_joined(self):
        result = parse_acceptance_criteria(STRAT_AC_NUMBERED_LIST)

        assert result["found"] is True
        assert result["count"] == 3
        assert "Given a user opens" in result["acceptance_criteria"][0]["text"]
        assert "measured by rendering" in result["acceptance_criteria"][0]["text"]
        assert "Given a user clicks" in result["acceptance_criteria"][1]["text"]
        assert "measured by card count" in result["acceptance_criteria"][1]["text"]

    def test_numbered_list_acs_single_line(self):
        result = parse_acceptance_criteria(STRAT_AC_NUMBERED_SINGLE_LINE)

        assert result["found"] is True
        assert result["count"] == 2

    def test_numbered_list_acs_three_paragraphs_merged(self):
        result = parse_acceptance_criteria(STRAT_AC_NUMBERED_MULTI_PARAGRAPH)

        assert result["found"] is True
        assert result["count"] == 2
        first = result["acceptance_criteria"][0]["text"]
        assert "registers a vector store" in first
        assert "measured by API response" in first

    def test_numbered_list_acs_no_blank_lines_between_entries(self):
        result = parse_acceptance_criteria(STRAT_AC_NUMBERED_NO_BLANK_LINES)

        assert result["found"] is True
        assert result["count"] == 3
        assert "Given a user opens" in result["acceptance_criteria"][0]["text"]
        assert "Given a user clicks" in result["acceptance_criteria"][1]["text"]
        assert "Given the dialog is open" in result["acceptance_criteria"][2]["text"]

    def test_star_bulleted_acs_no_blank_lines_between_entries(self):
        result = parse_acceptance_criteria(STRAT_AC_STAR_BULLETS_NO_BLANK_LINES)

        assert result["found"] is True
        assert result["count"] == 3
        assert "Given a user opens the form" in result["acceptance_criteria"][0]["text"]
        assert "Given a user submits invalid input" in result["acceptance_criteria"][1]["text"]
        assert "Given a duplicate name is submitted" in result["acceptance_criteria"][2]["text"]

    def test_markdown_numbered_acs_are_split(self):
        result = parse_acceptance_criteria(STRAT_AC_MARKDOWN_NUMBERED)

        assert result["found"] is True
        assert result["count"] == 3
        assert [ac["num"] for ac in result["acceptance_criteria"]] == [1, 2, 3]
        texts = [ac["text"] for ac in result["acceptance_criteria"]]
        assert "Attachment wins" in texts[0]
        assert "Inline description" in texts[1]
        assert "Fallback snapshot" in texts[2]
        assert texts[0] != texts[1]
        assert "Inline description" not in texts[0]
        assert gate_inputs(STRAT_AC_MARKDOWN_NUMBERED)["ac_count"] == 3

    def test_markdown_dash_acs_are_split(self):
        result = parse_acceptance_criteria(STRAT_AC_MARKDOWN_DASH)

        assert result["found"] is True
        assert result["count"] == 3
        assert "opens a session" in result["acceptance_criteria"][0]["text"]
        assert "clicks the tile" in result["acceptance_criteria"][1]["text"]
        assert "dialog is open" in result["acceptance_criteria"][2]["text"]

    def test_jira_hash_still_wins_over_markdown_numbers(self):
        result = parse_acceptance_criteria(STRAT_AC_JIRA_HASH_WITH_MARKDOWN_NUMBERS)

        assert result["found"] is True
        assert result["count"] == 2
        assert "opens a session" in result["acceptance_criteria"][0]["text"]
        assert "markdown item must not split" in result["acceptance_criteria"][0]["text"]
        assert "clicks the tile" in result["acceptance_criteria"][1]["text"]

    def test_dash_examples_inside_paragraph_keep_paragraph_mode(self):
        result = parse_acceptance_criteria(STRAT_AC_PARAGRAPH_WITH_DASH_EXAMPLES)

        assert result["count"] == 2
        assert [ac["text"] for ac in result["acceptance_criteria"]] == [
            "The export must support: - CSV - JSON",
            "The import must reject malformed files.",
        ]

    @pytest.mark.parametrize("marker", ["-", "1."], ids=["dash", "numbered"])
    @pytest.mark.parametrize(
        ("indent", "paragraph_indent"),
        [
            pytest.param("", "", id="unindented"),
            pytest.param("  ", "  ", id="same-indent"),
            pytest.param("  ", "", id="dedented"),
        ],
    )
    def test_markdown_list_trailing_paragraph_is_separate_ac(self, marker, indent, paragraph_indent):
        content = STRAT_AC_MARKDOWN_LIST_THEN_PARAGRAPH.format(
            marker=marker, indent=indent, paragraph_indent=paragraph_indent
        )

        result = parse_acceptance_criteria(content)

        assert result["count"] == 2
        assert result["acceptance_criteria"] == [
            {"num": 1, "text": "Exports must preserve row order."},
            {"num": 2, "text": "Imports must reject malformed files."},
        ]
        assert gate_inputs(content)["ac_count"] == 2
        workflow = workflow_inputs(content)
        assert workflow["ac_count"] == 2
        assert workflow["ac_json"] == result

    @pytest.mark.parametrize("marker", ["-", "1."], ids=["dash", "numbered"])
    def test_markdown_list_trailing_paragraphs_keep_order(self, marker):
        result = parse_acceptance_criteria(STRAT_AC_MARKDOWN_LIST_THEN_PARAGRAPHS.format(marker=marker))

        assert result["count"] == 4
        assert result["acceptance_criteria"] == [
            {"num": 1, "text": "Exports must preserve row order."},
            {"num": 2, "text": "Exports must preserve column names."},
            {"num": 3, "text": "Imports must reject malformed files."},
            {"num": 4, "text": "Imports must support: - CSV - JSON"},
        ]

    @pytest.mark.parametrize("marker", ["-", "1."], ids=["dash", "numbered"])
    def test_markdown_list_continuations_stay_in_their_item(self, marker):
        result = parse_acceptance_criteria(STRAT_AC_MARKDOWN_LIST_WITH_CONTINUATIONS.format(marker=marker))

        assert result["count"] == 2
        assert result["acceptance_criteria"] == [
            {
                "num": 1,
                "text": "Exports must preserve row order. This includes filtered exports. "
                "Export details stay with this criterion. - CSV exports - JSON exports",
            },
            {"num": 2, "text": "Imports must reject malformed files."},
        ]

    def test_indented_numbered_list_splits_every_item(self):
        result = parse_acceptance_criteria(STRAT_AC_INDENTED_NUMBERED)

        assert result["count"] == 3
        assert [ac["text"] for ac in result["acceptance_criteria"]] == [
            "Given A when B then C",
            "Given D when E then F",
            "Given G when H then I",
        ]
        assert gate_inputs(STRAT_AC_INDENTED_NUMBERED)["ac_count"] == 3
        assert workflow_inputs(STRAT_AC_INDENTED_NUMBERED)["ac_count"] == 3

    def test_indented_dash_list_splits_every_item(self):
        result = parse_acceptance_criteria(STRAT_AC_INDENTED_DASH)

        assert result["count"] == 3
        assert [ac["text"] for ac in result["acceptance_criteria"]] == [
            "Given A when B then C",
            "Given D when E then F",
            "Given G when H then I",
        ]

    def test_nested_markdown_bullets_are_not_promoted_to_acs(self):
        result = parse_acceptance_criteria(STRAT_AC_INDENTED_DASH_WITH_NESTED)

        assert [ac["text"] for ac in result["acceptance_criteria"]] == [
            "Given A when B then C - nested detail for A",
            "Given D when E then F",
        ]

    def test_jira_hash_wrapped_paragraphs_stay_one_ac(self):
        result = parse_acceptance_criteria(STRAT_AC_JIRA_HASH_WRAPPED_PARAGRAPHS)

        assert [ac["text"] for ac in result["acceptance_criteria"]] == [
            "Given A when B then C - wrapped detail for the first item second paragraph of the first item",
            "Given D when E then F",
        ]

    def test_testability_edge_cases_folded_in_with_continued_numbering(self):
        result = parse_acceptance_criteria(STRAT_TESTABILITY_FOLDED_INTO_AC)

        assert result["found"] is True
        assert result["count"] == 4
        assert [ac["num"] for ac in result["acceptance_criteria"]] == [1, 2, 3, 4]
        assert result["acceptance_criteria"][2]["text"].startswith("Unverified status: Given")
        assert result["acceptance_criteria"][3]["text"].startswith("Malformed secret: Given")

    def test_testability_duplicate_of_main_ac_is_not_double_counted(self):
        result = parse_acceptance_criteria(STRAT_TESTABILITY_DEDUPED_AGAINST_MAIN_AC)

        assert result["found"] is True
        # 1 main AC + 1 unique Testability item; the literal duplicate is dropped.
        assert result["count"] == 2
        texts = [ac["text"] for ac in result["acceptance_criteria"]]
        assert sum("dialog opens, then samples are shown" in t for t in texts) == 1
        assert any(t.startswith("Unverified status: Given") for t in texts)

    def test_testability_without_main_ac_section_is_not_found(self):
        result = parse_acceptance_criteria(STRAT_TESTABILITY_WITHOUT_MAIN_AC_SECTION)

        assert result["found"] is False
        assert result["count"] == 0
        assert result["acceptance_criteria"] == []


class TestParseNfr:
    """Tests for non-functional requirements extraction from fetched STRAT content."""

    def test_extracts_nfrs_from_real_strat(self):
        content = (FIXTURES_DIR / "strat-1737.md").read_text()

        result = parse_nfr(content)

        assert result["found"] is True
        categories = [nfr["category"] for nfr in result["requirements"]]
        assert "Performance" in categories
        assert "Security" in categories
        assert "Backwards Compatibility" in categories
        assert "Scalability" in categories

    def test_no_nfr_section(self):
        content = "h3. Requirements\n\nSome text.\n\nh3. Risks\n\nSome risks.\n"

        result = parse_nfr(content)

        assert result["found"] is False
        assert result["requirements"] == []

    def test_wrapped_bullet_not_truncated(self):
        result = parse_nfr(STRAT_NFR_WRAPPED_BULLET)

        assert result["found"] is True
        security = next(nfr for nfr in result["requirements"] if nfr["category"] == "Security")
        assert "namespace isolation" in security["text"]
        assert "with all other BFF endpoints" in security["text"]
        # A stray "*" bullet that is not a "* *Cat*: text" NFR must not be merged into Security.
        assert "stray bullet" not in security["text"]

    def test_colon_inside_bold_category_is_kept(self):
        result = parse_nfr(STRAT_NFR_COLON_INSIDE_BOLD)

        assert result["found"] is True
        categories = [nfr["category"] for nfr in result["requirements"]]
        assert categories == ["Performance", "Security"]
        performance = result["requirements"][0]
        assert performance["text"] == "The strategy fetch completes within the request timeout"

    def test_bold_category_without_colon_is_not_an_nfr(self):
        result = parse_nfr(STRAT_NFR_BOLD_WITHOUT_COLON)

        assert [nfr["category"] for nfr in result["requirements"]] == ["Performance"]
        assert "Note" not in gate_inputs(STRAT_NFR_BOLD_WITHOUT_COLON)["nfr_categories"]

    def test_empty_category_bullet_is_not_a_requirement(self):
        result = parse_nfr(STRAT_NFR_EMPTY_CATEGORY_TEXT)

        assert [nfr["category"] for nfr in result["requirements"]] == ["Performance"]
        assert all(nfr["text"] != ":" for nfr in result["requirements"])
        assert "Security" not in gate_inputs(STRAT_NFR_EMPTY_CATEGORY_TEXT)["nfr_categories"]

    def test_whitespace_only_category_is_not_a_requirement(self):
        content = "h3. Non-Functional Requirements\n\n* * :* Response must complete within two seconds"

        assert parse_nfr(content)["requirements"] == []
        assert gate_inputs(content)["nfr_categories"] == []  # main ignored this malformed bullet


class TestGateInputs:
    """Tests for gate_inputs — the citation gate's deterministic ac_count + nfr_categories.

    The gate only runs after Step 1.5 confirms ACs exist (it STOPs otherwise), so every case here
    has acceptance criteria; only the NFR section is optional.
    """

    def test_derives_from_real_strat(self):
        content = (FIXTURES_DIR / "strat-1737.md").read_text()

        result = gate_inputs(content)

        assert result["ac_count"] == 10
        cats = result["nfr_categories"]
        assert isinstance(cats, list)
        assert "Performance" in cats
        assert "Security" in cats
        assert len(cats) == len(set(cats))  # de-duplicated

    def test_duplicate_categories_deduplicated_in_order(self):
        content = (
            "h3. Acceptance Criteria\n\n"
            "# Given a user registers a store, then it persists\n"
            "# Given a duplicate name, then it is rejected\n\n"
            "h3. Non-Functional Requirements\n\n"
            "* *Upgrade*: GET endpoints keep their shape\n"
            "* *Upgrade*: also this one\n"
            "* *Security*: namespace-scoped RBAC\n"
        )

        result = gate_inputs(content)

        assert result["ac_count"] == 2
        assert result["nfr_categories"] == ["Upgrade", "Security"]

    def test_no_nfr_section_yields_empty_categories(self):
        content = (
            "h3. Acceptance Criteria\n\n"
            "# Given a user registers a store, then it persists\n\n"
            "h3. Risks\n\nSome risks.\n"
        )

        result = gate_inputs(content)

        assert result["ac_count"] == 1
        assert result["nfr_categories"] == []

    def test_category_containing_comma_is_one_element_not_split(self):
        content = (
            "h3. Acceptance Criteria\n\n"
            "# Given a user opens the form, then it is shown\n\n"
            "h3. Non-Functional Requirements\n\n"
            "* *Security, Privacy*: data must not leave the namespace\n"
        )

        result = gate_inputs(content)

        assert result["nfr_categories"] == ["Security, Privacy"]


class TestWorkflowInputs:
    """Tests for workflow_inputs — test-plan-create's combined pre-generation gate, replacing
    four separate parse_strat.py subcommand calls plus inline jq/bash validation in SKILL.md.
    """

    def test_ok_status_combines_all_sections_from_real_strat(self):
        content = (FIXTURES_DIR / "strat-1737.md").read_text()

        result = workflow_inputs(content)

        assert result["status"] == "ok"
        assert result["ac_json"]["count"] == 10
        assert result["nfr_json"]["found"] is True
        assert result["oos_json"]["found"] is True
        assert result["ac_count"] == 10
        assert "Performance" in result["nfr_categories"]

    @pytest.mark.parametrize(
        "content",
        [
            pytest.param(STRAT_AC_H2_PREFIX_COLLISION, id="h2"),
            pytest.param(STRAT_AC_H3_PREFIX_COLLISION, id="canonical-h3"),
        ],
    )
    def test_prefix_collision_preserves_first_criterion_in_workflow_inputs(self, content):
        result = workflow_inputs(content)

        assert result["status"] == "ok"
        assert result["ac_count"] == 1
        assert result["ac_json"] == {
            "found": True,
            "count": 1,
            "acceptance_criteria": [{"num": 1, "text": "First selected criterion"}],
        }

    def test_no_acceptance_criteria_status_when_section_absent(self):
        content = "h3. Requirements\n\nSome text.\n\nh3. Risks\n\nSome risks.\n"

        result = workflow_inputs(content)

        assert result == {
            "status": "no_acceptance_criteria",
            "ac_json": {"found": False, "count": 0, "acceptance_criteria": []},
        }

    def test_no_acceptance_criteria_status_when_section_present_but_empty(self):
        content = "h3. Acceptance Criteria (Proposed -- requires PM/Engineering validation)\n\nh3. Effort Estimate\n"

        result = workflow_inputs(content)

        assert result["status"] == "no_acceptance_criteria"
        assert result["ac_json"]["found"] is True
        assert result["ac_json"]["count"] == 0

    def test_missing_nfr_and_oos_sections_preserve_found_false_not_squashed(self):
        content = (
            "h3. Acceptance Criteria\n\n"
            "# Given a user registers a store, then it persists\n\n"
            "h3. Risks\n\nSome risks.\n"
        )

        result = workflow_inputs(content)

        assert result["status"] == "ok"
        assert result["nfr_json"] == {"found": False, "requirements": []}
        assert result["oos_json"] == {"found": False, "count": 0, "items": []}
        assert result["ac_count"] == 1
        assert result["nfr_categories"] == []


class TestParseOutOfScope:
    """Tests for out-of-scope extraction from fetched STRAT content."""

    def test_extracts_out_of_scope_from_real_strat(self):
        content = (FIXTURES_DIR / "strat-1737.md").read_text()

        result = parse_out_of_scope(content)

        assert result["found"] is True
        assert result["count"] >= 5
        assert all(item["title"] for item in result["items"])

    def test_plain_text_bullets(self):
        result = parse_out_of_scope(STRAT_OOS_PLAIN_TEXT)

        assert result["found"] is True
        assert result["count"] == 5
        assert "Custom management UI" in result["items"][0]["text"]

    def test_em_dash_separator(self):
        result = parse_out_of_scope(STRAT_OOS_EM_DASH)

        assert result["found"] is True
        assert result["count"] == 1
        assert result["items"][0]["title"] == "Backend API"

    def test_mixed_bold_and_plain_bullets(self):
        result = parse_out_of_scope(STRAT_OOS_MIXED)

        assert result["found"] is True
        assert result["count"] == 3

    def test_no_out_of_scope_section(self):
        content = "h3. Requirements\n\nSome text.\n\nh3. Risks\n\nSome risks.\n"

        result = parse_out_of_scope(content)

        assert result["found"] is False
        assert result["items"] == []


class TestTestabilityHeadingMatch:
    """Tests that only exact or colon-qualified Testability headings fold into ACs."""

    @pytest.mark.parametrize(
        "heading",
        [
            "h3. Testability Concerns",
            "h3. Testability Notes",
        ],
    )
    def test_non_testability_heading_not_folded(self, heading):
        result = parse_acceptance_criteria(strat_with_testability_heading(heading))

        assert result["found"] is True
        assert result["count"] == 2
        ac_texts = [ac["text"] for ac in result["acceptance_criteria"]]
        assert not any("throttled" in t for t in ac_texts)

    @pytest.mark.parametrize(
        "heading",
        [
            "h3. Testability",
            "h3. Testability: Additional Acceptance Criteria",
        ],
    )
    def test_testability_heading_folds(self, heading):
        result = parse_acceptance_criteria(strat_with_testability_heading(heading))

        assert result["found"] is True
        assert result["count"] == 3
        ac_texts = [ac["text"] for ac in result["acceptance_criteria"]]
        assert any("throttled" in t for t in ac_texts)


class TestWorkflowInputsCLI:
    """CLI-level tests for parse_strat.py's workflow-inputs — exercises the strategy-file read
    failure path, which the underlying workflow_inputs() function never sees (it takes content,
    not a path).
    """

    def test_unreadable_strategy_file_exits_one_with_structured_error(self, tmp_path, run_cli, monkeypatch):
        # A directory, placed *inside* the permitted root, so this exercises the OSError-on-read
        # path specifically — distinct from test_strat_file_outside_permitted_roots_is_rejected,
        # which exercises the containment rejection (ValueError) path.
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))
        strat_dir = tmp_path / "artifacts" / "strat-tasks"
        unreadable_dir = strat_dir / "not-a-file.md"
        unreadable_dir.mkdir(parents=True)

        exit_code, output = run_cli(main, ["workflow-inputs", str(unreadable_dir)])

        assert exit_code == 1
        assert output == {"status": "error", "error": "strategy_file_unreadable"}

    def test_strat_file_outside_permitted_roots_is_rejected(self, run_cli):
        # A real, readable file — just not under artifacts/strat-tasks/ or its .tmp/ subdir.
        # Proves containment is enforced by location, not by whether the file happens to exist.
        outside_file = FIXTURES_DIR / "strat-1737.md"

        exit_code, output = run_cli(main, ["workflow-inputs", str(outside_file)])

        assert exit_code == 1
        assert output == {"status": "error", "error": "strategy_file_unreadable"}

    def test_surviving_overflow_marker_fails_instead_of_no_acceptance_criteria(self, tmp_path, run_cli, monkeypatch):
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))
        strat_dir = tmp_path / "artifacts" / "strat-tasks"
        strat_dir.mkdir(parents=True)
        strategy_file = strat_dir / "TEST-999.md"
        strategy_file.write_text(STRATEGY_WITH_UNFETCHED_ATTACHMENT)

        exit_code, output = run_cli(main, ["workflow-inputs", str(strategy_file)])

        assert exit_code == 1
        assert output == {"status": "failed", "error": "strategy_attachment_not_fetched"}

    def test_strategy_without_marker_or_ac_still_reports_no_acceptance_criteria(self, tmp_path, run_cli, monkeypatch):
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))
        strat_dir = tmp_path / "artifacts" / "strat-tasks"
        strat_dir.mkdir(parents=True)
        strategy_file = strat_dir / "TEST-998.md"
        strategy_file.write_text(STRATEGY_WITHOUT_AC)

        exit_code, output = run_cli(main, ["workflow-inputs", str(strategy_file)])

        assert exit_code == 0
        assert output["status"] == "no_acceptance_criteria"
        assert output["ac_json"]["found"] is False


class TestLoadStratContentContainment:
    """Unit tests for _load_strat_content's path-containment guard, shared by all four
    subcommands. Every documented caller passes either a path under artifacts/strat-tasks/ (the
    persistent local cache) or artifacts/strat-tasks/.tmp/ (ephemeral Jira fetches) — never the
    shared system temp dir. Anything else must be rejected before the file is read.
    """

    def test_artifacts_strat_tasks_file_is_permitted(self, tmp_path, monkeypatch):
        strat_dir = tmp_path / "artifacts" / "strat-tasks"
        strat_dir.mkdir(parents=True)
        strat_file = strat_dir / "RHAISTRAT-1746.md"
        strat_file.write_text("h3. Acceptance Criteria\n\n# Given X, then Y\n")
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))

        assert "Given X" in _load_strat_content(str(strat_file))

    def test_artifacts_strat_tasks_tmp_file_is_permitted(self, tmp_path, monkeypatch):
        # The ephemeral-fetch location: artifacts/strat-tasks/.tmp/, created mode-0700 by the
        # SKILL.md writers instead of using the shared system temp dir.
        tmp_dir = tmp_path / "artifacts" / "strat-tasks" / ".tmp"
        tmp_dir.mkdir(parents=True)
        strat_file = tmp_dir / "strategy.abc123.md"
        strat_file.write_text("h3. Acceptance Criteria\n\n# Given X, then Y\n")
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))

        assert "Given X" in _load_strat_content(str(strat_file))

    def test_file_outside_both_permitted_roots_is_rejected(self):
        outside_file = FIXTURES_DIR / "strat-1737.md"

        with pytest.raises(ValueError, match="strategy_file_not_permitted"):
            _load_strat_content(str(outside_file))

    def test_real_system_temp_dir_file_is_no_longer_permitted(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".md") as f:
            f.write("h3. Acceptance Criteria\n\n# Given X, then Y\n")
            f.flush()

            with pytest.raises(ValueError, match="strategy_file_not_permitted"):
                _load_strat_content(f.name)

    def test_no_package_root_is_rejected(self, monkeypatch):
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: None)

        with pytest.raises(ValueError, match="strategy_file_not_permitted"):
            _load_strat_content("/etc/hosts")

    def test_traversal_out_of_artifacts_strat_tasks_is_rejected(self, tmp_path, monkeypatch):
        strat_dir = tmp_path / "artifacts" / "strat-tasks"
        strat_dir.mkdir(parents=True)
        secret_file = tmp_path / "artifacts" / "secret.md"
        secret_file.write_text("top secret")
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))

        with pytest.raises(ValueError, match="strategy_file_not_permitted"):
            _load_strat_content(str(strat_dir / ".." / "secret.md"))

    def test_symlink_pointing_outside_permitted_roots_is_rejected(self, tmp_path, monkeypatch):
        # resolve() dereferences the symlink before the containment check runs, so a symlink
        # sitting inside the permitted root but pointing outside it must still be rejected.
        strat_dir = tmp_path / "artifacts" / "strat-tasks"
        strat_dir.mkdir(parents=True)
        secret_file = tmp_path / "secret.md"
        secret_file.write_text("top secret")
        link = strat_dir / "RHAISTRAT-1746.md"
        link.symlink_to(secret_file)
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))

        with pytest.raises(ValueError, match="strategy_file_not_permitted"):
            _load_strat_content(str(link))

    def test_output_dir_marker_permits_snapshot(self, tmp_path, monkeypatch):
        """A .source-strategy.md under an output dir is permitted when
        .test-plan-output-dir.json records that output dir."""
        output_dir = tmp_path / "plans"
        feature_dir = output_dir / "my_feature"
        feature_dir.mkdir(parents=True)
        snapshot = feature_dir / ".source-strategy.md"
        snapshot.write_text("h3. Acceptance Criteria\n\n# Given X, then Y\n")
        marker = feature_dir / ".test-plan-output-dir.json"
        marker.write_text(json.dumps({"output_dir": str(output_dir)}))
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))

        assert "Given X" in _load_strat_content(str(snapshot))

    def test_missing_output_dir_marker_rejects_snapshot(self, tmp_path, monkeypatch):
        """Without the marker, a snapshot outside artifacts/ is rejected."""
        feature_dir = tmp_path / "plans" / "my_feature"
        feature_dir.mkdir(parents=True)
        snapshot = feature_dir / ".source-strategy.md"
        snapshot.write_text("h3. Acceptance Criteria\n\n# Given X, then Y\n")
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))

        with pytest.raises(ValueError, match="strategy_file_not_permitted"):
            _load_strat_content(str(snapshot))

    @pytest.mark.parametrize(
        "marker_content",
        [
            "null",
            "[]",
            '{"other_key": "value"}',
            '{"output_dir": null}',
            '{"output_dir": 123}',
            '{"output_dir": []}',
        ],
    )
    def test_malformed_marker_ignored_snapshot_rejected(self, tmp_path, monkeypatch, marker_content):
        """Malformed marker JSON is ignored; snapshot outside artifacts/ is rejected."""
        self._setup_snapshot_outside_artifacts(tmp_path, monkeypatch)
        marker = tmp_path / "plans" / "my_feature" / ".test-plan-output-dir.json"
        marker.write_text(marker_content)

        # Malformed marker should be ignored → snapshot not permitted
        with pytest.raises(ValueError, match="strategy_file_not_permitted"):
            _load_strat_content(str(tmp_path / "plans" / "my_feature" / ".source-strategy.md"))

    def test_marker_with_nonexistent_dir_ignored(self, tmp_path, monkeypatch):
        """Marker pointing to nonexistent dir is ignored; snapshot rejected."""
        self._setup_snapshot_outside_artifacts(tmp_path, monkeypatch)
        marker = tmp_path / "plans" / "my_feature" / ".test-plan-output-dir.json"
        marker.write_text(json.dumps({"output_dir": str(tmp_path / "nonexistent")}))

        # Marker points to nonexistent dir → ignored → snapshot not permitted
        with pytest.raises(ValueError, match="strategy_file_not_permitted"):
            _load_strat_content(str(tmp_path / "plans" / "my_feature" / ".source-strategy.md"))

    def _setup_snapshot_outside_artifacts(self, tmp_path, monkeypatch):
        """Helper: create snapshot outside artifacts/ for marker tests."""
        feature_dir = tmp_path / "plans" / "my_feature"
        feature_dir.mkdir(parents=True)
        snapshot = feature_dir / ".source-strategy.md"
        snapshot.write_text("h3. Acceptance Criteria\n\n# Given X, then Y\n")
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))


class TestCmdResolveLocal:
    """CLI-level tests for parse_strat.py's resolve-local — validates a Jira key before
    turning it into a filesystem path, closing the gap where test-plan-create/SKILL.md
    used to splice an unvalidated <JIRA_KEY> directly into artifacts/strat-tasks/<KEY>.md.
    """

    def _run(self, jira_key, tmp_path, monkeypatch, run_cli, create_file=True):
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))
        if create_file:
            strat_dir = tmp_path / "artifacts" / "strat-tasks"
            strat_dir.mkdir(parents=True)
            (strat_dir / f"{jira_key}.md").write_text("content")

        return run_cli(main, ["resolve-local", jira_key])

    def test_valid_key_with_cached_file_resolves(self, tmp_path, monkeypatch, run_cli):
        exit_code, output = self._run("RHAISTRAT-1746", tmp_path, monkeypatch, run_cli)

        assert exit_code == 0
        assert output["found"] is True
        assert output["strategy_file"] == str(tmp_path / "artifacts" / "strat-tasks" / "RHAISTRAT-1746.md")

    def test_valid_key_without_cached_file_fails(self, tmp_path, monkeypatch, run_cli):
        exit_code, output = self._run("RHAISTRAT-9999999", tmp_path, monkeypatch, run_cli, create_file=False)

        assert exit_code == 1
        assert output == {"found": False, "error": "strategy_file_not_found"}

    @pytest.mark.parametrize(
        "jira_key",
        [
            "../../etc/passwd",
            "EVILPROJ-1",  # well-shaped but not one of the three real prefixes
            "rhaistrat-1746",  # lowercase
            "RHAISTRAT-",  # missing number
            "RHAISTRAT-1746; rm -rf /",
        ],
    )
    def test_malformed_or_disallowed_key_is_rejected_before_touching_disk(
        self, jira_key, tmp_path, monkeypatch, run_cli
    ):
        exit_code, output = self._run(jira_key, tmp_path, monkeypatch, run_cli, create_file=False)

        assert exit_code == 1
        assert output == {"found": False, "error": "malformed_jira_key"}


class TestCmdNewStratTmp:
    """CLI-level tests for parse_strat.py's new-strat-tmp — replaces bare `mktemp` in SKILL.md
    writers so ephemeral Jira fetches land in the owned, mode-0700 artifacts/strat-tasks/.tmp/
    directory that _load_strat_content actually trusts, not the shared system temp dir.
    """

    def test_creates_owned_tmp_dir_with_mode_0700(self, tmp_path, monkeypatch, run_cli):
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))

        exit_code, output = run_cli(main, ["new-strat-tmp"])

        assert exit_code == 0
        assert output["created"] is True
        tmp_dir = tmp_path / "artifacts" / "strat-tasks" / ".tmp"
        assert tmp_dir.is_dir()
        assert (tmp_dir.stat().st_mode & 0o777) == 0o700

    def test_returned_file_is_inside_owned_tmp_dir_and_readable_by_load_strat_content(
        self, tmp_path, monkeypatch, run_cli
    ):
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))

        _, output = run_cli(main, ["new-strat-tmp"])

        strategy_file = Path(output["strategy_file"])
        tmp_dir = tmp_path / "artifacts" / "strat-tasks" / ".tmp"
        assert strategy_file.is_relative_to(tmp_dir)
        assert strategy_file.is_file()

        strategy_file.write_text("h3. Acceptance Criteria\n\n# Given X, then Y\n")
        assert "Given X" in _load_strat_content(str(strategy_file))

    def test_repeated_calls_produce_distinct_files(self, tmp_path, monkeypatch, run_cli):
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))

        _, first = run_cli(main, ["new-strat-tmp"])
        _, second = run_cli(main, ["new-strat-tmp"])

        assert first["strategy_file"] != second["strategy_file"]

    def test_no_package_root_fails_cleanly(self, monkeypatch, run_cli):
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: None)

        exit_code, output = run_cli(main, ["new-strat-tmp"])

        assert exit_code == 1
        assert output == {"created": False, "error": "repo_root_not_found"}

    def test_preexisting_symlink_at_tmp_is_rejected_not_followed(self, tmp_path, monkeypatch, run_cli):
        # CWE-59/CWE-367: a path-based mkdir(exist_ok=True) + chmod + mkstemp(dir=...) would
        # silently follow a pre-existing symlink at .tmp, chmod'ing and writing into whatever
        # directory it points at. The O_NOFOLLOW dir_fd chain must reject this outright.
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))
        attacker_dir = tmp_path / "attacker_dir"
        attacker_dir.mkdir()
        strat_dir = tmp_path / "artifacts" / "strat-tasks"
        strat_dir.mkdir(parents=True)
        (strat_dir / ".tmp").symlink_to(attacker_dir)

        exit_code, output = run_cli(main, ["new-strat-tmp"])

        assert exit_code == 1
        assert output == {"created": False, "error": "strategy_tmp_unavailable"}
        assert (attacker_dir.stat().st_mode & 0o777) != 0o700
        assert not list(attacker_dir.iterdir())


class TestCmdSaveSnapshot:
    """CLI-level tests for parse_strat.py's save-snapshot — persists a fetched/cached strategy
    file as <feature_dir>/.source-strategy.md for test-plan-create's snapshot-primary handoff to
    test-plan.review/test-plan.score.
    """

    def test_temp_file_is_moved_not_left_behind(self, tmp_path, monkeypatch, run_cli):
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))
        tmp_dir = tmp_path / "artifacts" / "strat-tasks" / ".tmp"
        tmp_dir.mkdir(parents=True)
        strategy_file = tmp_dir / "strategy.abc123.md"
        strategy_file.write_text("h3. Acceptance Criteria\n\n# Given X, then Y\n")
        feature_dir = tmp_path / "mcp_catalog"

        exit_code, output = run_cli(main, ["save-snapshot", str(strategy_file), str(feature_dir)])

        assert exit_code == 0
        assert output == {
            "status": "ok",
            "strategy_file": str(feature_dir / ".source-strategy.md"),
            "source": "temp",
            "components": [],
        }
        assert not strategy_file.exists()
        assert "Given X" in (feature_dir / ".source-strategy.md").read_text()

    def test_components_are_extracted_from_the_snapshot(self, tmp_path, monkeypatch, run_cli):
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))
        strat_dir = tmp_path / "artifacts" / "strat-tasks"
        strat_dir.mkdir(parents=True)
        strategy_file = strat_dir / "RHAISTRAT-1746.md"
        strategy_file.write_text(
            "# RHAISTRAT-1746: Vector store registration\n\n"
            "## Metadata\n\n"
            "- **Type**: Strategy\n"
            "- **Components**: AI Hub, Model Serving\n"
        )
        feature_dir = tmp_path / "mcp_catalog"

        exit_code, output = run_cli(main, ["save-snapshot", str(strategy_file), str(feature_dir)])

        assert exit_code == 0
        assert output["components"] == ["AI Hub", "Model Serving"]

    def test_cache_file_is_copied_and_never_deleted(self, tmp_path, monkeypatch, run_cli):
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))
        strat_dir = tmp_path / "artifacts" / "strat-tasks"
        strat_dir.mkdir(parents=True)
        strategy_file = strat_dir / "RHAISTRAT-1746.md"
        strategy_file.write_text("h3. Acceptance Criteria\n\n# Given X, then Y\n")
        feature_dir = tmp_path / "mcp_catalog"

        exit_code, output = run_cli(main, ["save-snapshot", str(strategy_file), str(feature_dir)])

        assert exit_code == 0
        assert output["source"] == "cache"
        assert strategy_file.is_file()  # shared cache is never deleted
        assert "Given X" in (feature_dir / ".source-strategy.md").read_text()
        marker = feature_dir / ".test-plan-output-dir.json"
        assert json.loads(marker.read_text()) == {"output_dir": str(feature_dir.parent.resolve())}

    def test_feature_dir_is_created_if_missing(self, tmp_path, monkeypatch, run_cli):
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))
        strat_dir = tmp_path / "artifacts" / "strat-tasks"
        strat_dir.mkdir(parents=True)
        strategy_file = strat_dir / "RHAISTRAT-1746.md"
        strategy_file.write_text("content")
        feature_dir = tmp_path / "not_yet_created"

        exit_code, _ = run_cli(main, ["save-snapshot", str(strategy_file), str(feature_dir)])

        assert exit_code == 0
        assert feature_dir.is_dir()

    def test_strat_file_outside_permitted_roots_is_rejected(self, tmp_path, run_cli):
        outside_file = FIXTURES_DIR / "strat-1737.md"
        feature_dir = tmp_path / "mcp_catalog"

        exit_code, output = run_cli(main, ["save-snapshot", str(outside_file), str(feature_dir)])

        assert exit_code == 1
        assert output == {"status": "error", "error": "strategy_file_not_permitted"}
        assert not feature_dir.exists()

    def test_rejects_preexisting_symlink_at_destination(self, tmp_path, monkeypatch, run_cli):
        # A pre-existing .source-strategy.md symlink could otherwise redirect the write to
        # overwrite an arbitrary file the process has write access to. The kernel must reject
        # this at open() time rather than the write silently following it.
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))
        strat_dir = tmp_path / "artifacts" / "strat-tasks"
        strat_dir.mkdir(parents=True)
        strategy_file = strat_dir / "RHAISTRAT-1746.md"
        strategy_file.write_text("h3. Acceptance Criteria\n\n# Given X, then Y\n")

        feature_dir = tmp_path / "mcp_catalog"
        feature_dir.mkdir()
        secret_file = tmp_path / "secret.md"
        secret_file.write_text("TOP SECRET — must never be overwritten")
        (feature_dir / ".source-strategy.md").symlink_to(secret_file)

        exit_code, output = run_cli(main, ["save-snapshot", str(strategy_file), str(feature_dir)])

        assert exit_code == 1
        assert output == {"status": "error", "error": "snapshot_write_unsafe"}
        assert secret_file.read_text() == "TOP SECRET — must never be overwritten"

    def test_rejects_preexisting_symlink_at_output_dir_marker(self, tmp_path, monkeypatch, run_cli):
        monkeypatch.setattr("scripts.parse_strat._package_root", lambda: str(tmp_path))
        strat_dir = tmp_path / "artifacts" / "strat-tasks"
        strat_dir.mkdir(parents=True)
        strategy_file = strat_dir / "RHAISTRAT-1746.md"
        strategy_file.write_text("h3. Acceptance Criteria\n\n# Given X, then Y\n")

        feature_dir = tmp_path / "mcp_catalog"
        feature_dir.mkdir()
        secret_file = tmp_path / "secret.md"
        secret_file.write_text("TOP SECRET — must never be overwritten")
        (feature_dir / ".test-plan-output-dir.json").symlink_to(secret_file)

        exit_code, output = run_cli(main, ["save-snapshot", str(strategy_file), str(feature_dir)])

        assert exit_code == 1
        assert output == {"status": "error", "error": "snapshot_write_unsafe"}
        assert secret_file.read_text() == "TOP SECRET — must never be overwritten"
