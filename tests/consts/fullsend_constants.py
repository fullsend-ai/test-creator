"""Workspace fixtures for the Fullsend test-plan harness scripts."""

FULLSEND_READY_REVIEW = (
    "---\nfeature: example_feature\nsource_key: RHAISTRAT-123\nscore: 10\nverdict: Ready\n---\n# Review\n"
)
FULLSEND_NO_AC_REVIEW = (
    "---\nfeature: example_feature\nsource_key: RHAISTRAT-123\nscore: 0\npass: false\nverdict: Rework\n---\n"
    "Strategy has no acceptance criteria. Cannot generate AC-traced test plan.\n"
)
FULLSEND_SOURCE_STRATEGY = "# Strategy\nValid strategy.\n"
FULLSEND_TEST_CASE = (
    "---\ntest_case_id: TC-E2E-001\nsource_key: RHAISTRAT-123\nobjectives: [1]\npriority: P0\nstatus: Draft\n"
    "automation_status: Not Started\n---\n\n# TC-E2E-001: Example\n"
)
FULLSEND_CASES_INDEX = "# Test cases\n\n| ID | Title |\n| --- | --- |\n| [TC-E2E-001](TC-E2E-001.md) | Example |\n"
FULLSEND_CASES_LINK = "\nTest cases: [index](test_cases/INDEX.md)\n"
