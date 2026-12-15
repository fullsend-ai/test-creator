"""Workspace fixtures for the Fullsend test-plan harness scripts."""

FULLSEND_READY_REVIEW = (
    "---\nfeature: example_feature\nsource_key: RHAISTRAT-123\nscore: 10\nverdict: Ready\n---\n# Review\n"
)
FULLSEND_NO_AC_REVIEW = (
    "---\nfeature: example_feature\nsource_key: RHAISTRAT-123\nscore: 0\npass: false\nverdict: Rework\n---\n"
    "Strategy has no acceptance criteria. Cannot generate AC-traced test plan.\n"
)
FULLSEND_SOURCE_STRATEGY = "# Strategy\nValid strategy.\n"
