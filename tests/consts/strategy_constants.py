"""Strategy fixtures for overflow-marker fetch failures and STRAT section parsing."""

from scripts.strategy_source import OVERFLOW_MARKER

STRATEGY_WITH_UNFETCHED_ATTACHMENT = f"""# TEST-999: Overflow strategy

## Metadata

- **Type**: Feature
- **Status**: Open

## Description

The full strategy {OVERFLOW_MARKER} and is stored as an attachment: {{{{TEST-999-strategy.md}}}}.
The TL;DR is shown below for quick reference.
"""

STRATEGY_WITHOUT_AC = """# TEST-998: Strategy without acceptance criteria

## Metadata

- **Type**: Feature
- **Status**: Open

## Description

h3. Risks

The strategy has no acceptance criteria section.
"""

# Heading-normalized overflow attachments keep markdown list markers (`1.` / `-`).
# Parser input looks like this after `_normalize_strategy_headings` rewrites `###` → `h3.`.
STRAT_AC_MARKDOWN_NUMBERED = (
    "h3. Acceptance Criteria\n\n"
    "1. *Attachment wins*: Given overflow When fetched Then the newest attachment is parsed\n"
    "2. *Inline description*: Given a short strategy When fetched Then the body is parsed\n"
    "3. *Fallback snapshot*: Given no live issue When a snapshot exists Then it is parsed\n"
    "\nh3. Effort Estimate\n"
)

STRAT_AC_MARKDOWN_DASH = (
    "h3. Acceptance Criteria\n\n"
    "- Given a user opens a session, when the page loads, then a tile is visible.\n"
    "- Given a user clicks the tile, when the dialog opens, then samples are shown.\n"
    "- Given the dialog is open, when the user selects a filter, then results update.\n"
    "\nh3. Effort Estimate\n"
)

STRAT_AC_JIRA_HASH_WITH_MARKDOWN_NUMBERS = (
    "h3. Acceptance Criteria\n\n"
    "# Given a user opens a session, when the page loads, then a tile is visible.\n"
    "1. This markdown item must not split the Jira numbered list.\n"
    "# Given a user clicks the tile, when the dialog opens, then samples are shown.\n"
    "\nh3. Effort Estimate\n"
)

STRAT_AC_PARAGRAPH_WITH_DASH_EXAMPLES = """h3. Acceptance Criteria

The export must support:
- CSV
- JSON

The import must reject malformed files."""

STRAT_AC_MARKDOWN_LIST_THEN_PARAGRAPH = """h3. Acceptance Criteria

{indent}{marker} Exports must preserve row order.

{paragraph_indent}Imports must reject malformed files."""

STRAT_AC_MARKDOWN_LIST_THEN_PARAGRAPHS = """h3. Acceptance Criteria

{marker} Exports must preserve row order.
{marker} Exports must preserve column names.

Imports must reject malformed files.

Imports must support:
- CSV
- JSON"""

STRAT_AC_MARKDOWN_LIST_WITH_CONTINUATIONS = """h3. Acceptance Criteria

{marker} Exports must preserve row order.
This includes filtered exports.

    Export details stay with this criterion.

    - CSV exports
    - JSON exports

{marker} Imports must reject malformed files."""

STRAT_AC_INDENTED_NUMBERED = """h3. Acceptance Criteria

  1. Given A when B then C
  2. Given D when E then F
  3. Given G when H then I"""

STRAT_AC_INDENTED_DASH = """h3. Acceptance Criteria

  - Given A when B then C
  - Given D when E then F
  - Given G when H then I"""

STRAT_AC_INDENTED_DASH_WITH_NESTED = """h3. Acceptance Criteria

  - Given A when B then C
    - nested detail for A
  - Given D when E then F"""

STRAT_AC_JIRA_HASH_WRAPPED_PARAGRAPHS = """h3. Acceptance Criteria

# Given A when B then C
  - wrapped detail for the first item

  second paragraph of the first item
# Given D when E then F"""

STRAT_NFR_COLON_INSIDE_BOLD = (
    "h3. Non-Functional Requirements\n\n"
    "* *Performance:* The strategy fetch completes within the request timeout\n"
    "* *Security*: Auth required\n"
    "\nh3. Out-of-Scope\n"
)

STRAT_NFR_BOLD_WITHOUT_COLON = (
    "h3. Non-Functional Requirements\n\n"
    "* *Performance*: Responses stay under two seconds\n"
    "* *Note* For discussion only\n"
    "\nh3. Out-of-Scope\n"
)

STRAT_NFR_EMPTY_CATEGORY_TEXT = (
    "h3. Non-Functional Requirements\n\n"
    "* *Performance*: Responses stay under two seconds\n"
    "* *Security*:\n"
    "\nh3. Out-of-Scope\n"
)
