# Run the test-plan producer

## Prerequisites

- Run from a `test-creator` checkout with the Fullsend CLI and OpenShell configured.
- Install `jsonschema>=4.18` in the host Python environment.
- Export `JIRA_URL` and `JIRA_USER`, plus `FULLSEND_JIRA_TOKEN` and `FULLSEND_JIRA_EMAIL` for the
  Jira token and its account email. The harness's local `test-plan/jira-provider.yaml` provider reads
  the token only from `FULLSEND_JIRA_TOKEN`. Without `FULLSEND_JIRA_EMAIL`, a bot-account token falls
  back to Bearer auth and Jira reads fail with 401.
- Export `ANTHROPIC_VERTEX_PROJECT_ID`, `GOOGLE_CLOUD_PROJECT`, `CLOUD_ML_REGION`, and `GOOGLE_APPLICATION_CREDENTIALS`.

## Create a plan

From the producer checkout, set the strategy key and run Fullsend with the checkout as its target:

```bash
RUN_OUTPUT=$(mktemp -d /tmp/fullsend-test-plan.XXXXXX)
export FULLSEND_TASK='/test-plan-create RHAISTRAT-XXX --output-dir plans'
fullsend run test-plan --fullsend-dir .fullsend --target-repo . --output-dir "$RUN_OUTPUT"
```

Replace `RHAISTRAT-XXX` with the strategy issue. If credentials are stored in an env file, add
`--env-file .env`; add `--keep-sandbox` when you need to inspect a failed run.

## Compare without Jira label writes

This still runs inference and creates plan/review artifacts. The comparison harness sets
`TEST_PLAN_DRY_RUN=true` and enforces read-only Jira access; artifacts stay under
`$RUN_OUTPUT/plans/<feature>/`.

The GitLab producer (`test-plan-generator`) runs this harness for both validation and
publishing. The agent writes nothing in either harness: it skips Jira label writes and never
invokes publishing. Publication happens on the runner after the sandbox exits.

```bash
RUN_OUTPUT=$(mktemp -d /tmp/fullsend-test-plan.XXXXXX)
export FULLSEND_TASK='/test-plan-create RHAISTRAT-XXX --output-dir plans'
fullsend run test-plan-dry-run --fullsend-dir .fullsend --target-repo . --output-dir "$RUN_OUTPUT"
```

## Generate cases for an eligible plan

The post-hook prints the absolute feature directory: `$RUN_OUTPUT/plans/<feature>`.
Inspect its `TestPlanReview.md` and proceed only when the verdict is `Ready` and the score is at
least 8.

`test-plan-create` saves `.test-plan-output-dir.json` in the generated feature directory.
`test-plan-create-cases` takes that existing directory, validates the marker, reads `TestPlan.md`
and any gaps, then writes `test_cases/INDEX.md` and `TC-*.md` beneath it. It also updates the plan
and README in place. It does not need a separate cases output directory.

The create skill can invoke cases after review when “Proceed + generate test cases” is selected.
This Fullsend harness chooses review only; its prompt leaves the eligibility decision and separate
cases invocation to the host. A separate Fullsend invocation requires the existing feature directory
inside its sandbox target workspace. `--output-dir` collects host results; it does not supply those
results as input to the next sandbox. The current descriptor does not automate that transfer.
Before running cases, copy `$RUN_OUTPUT/plans/<feature>` to `plans/<feature>` in the checkout passed
to `--target-repo`.

When the feature is available as `plans/<feature>` in the target checkout, run:

```bash
export FULLSEND_TASK='/test-plan-create-cases plans/example_feature'
fullsend run test-plan --fullsend-dir .fullsend --target-repo . --output-dir "$RUN_OUTPUT"
```

Replace `example_feature` with the generated feature name and reuse the create command's
`$RUN_OUTPUT` so both commands collect artifacts in the same feature directory.

Plans, reviews, and handoff files are collected under `$RUN_OUTPUT/plans/<feature>/`.
Generated cases are nested in that feature's `test_cases/` directory.

Fullsend keeps each command's diagnostics under `$RUN_OUTPUT/<sandbox-name>/`, with transcripts
and `output/agent-result.json` in `iteration-N/`. An iteration is an agent attempt in Fullsend's
validation loop. This descriptor sets `max_iterations: 1`, so each command has `iteration-1`;
case generation is a separate command with its own sandbox, not iteration 2 of plan creation.

The agent's `agent-result.json` is a self-report, not the only source of truth.
`validate-output-schema.sh` derives the result from the downloaded workspace. For
`/test-plan-create` it looks for the single feature directory under `--output-dir` with
`TestPlanReview.md` and `.source-strategy.md`, and sets `no_acceptance_criteria` when that
directory has no `TestPlan.md` and the review frontmatter has `score: 0`. For
`/test-plan-create-cases` it uses the directory from the task arguments. Harmless `./` components
in task arguments are dropped (`./plans/./x` becomes `plans/x`); `..` and symlinked components
are still rejected, and the agent's `feature_dir` must be the canonical path without `./`. When
the agent wrote no file, the validator writes the derived result in its place. When the agent's
file disagrees with the derived result, validation fails. Validation also fails when the
workspace has zero or several candidate feature directories.

Two checks tie the result to the current run:

- Before the agent starts, `pre-test-plan.sh` refuses a `/test-plan-create` run whose
  `--output-dir` already holds a feature directory (for example a reused checkout with an old
  plan), because the validator could not tell old output from new. Use a fresh `--output-dir`.
- For `/test-plan-create-cases`, the same script records digests of the feature's `TestPlan.md`
  and `README.md` in `.test-plan-cases-baseline.json` before the run. The validator derives
  success only when both files changed and link `test_cases/INDEX.md`, `INDEX.md` is non-empty,
  and at least one `TC-*.md` exists, is listed in the index, and has a matching `test_case_id`, a
  `P0`/`P1`/`P2` priority and a non-empty `objectives` list (quoted scalars, trailing comments and
  block-style lists are accepted). An index-only run fails. A rerun that leaves the plan and
  README byte-identical also fails, unless it started with cases on disk (a regeneration) and
  rewrote `INDEX.md` or a `TC-*.md`, which the baseline also records.

The post-hook reads the validated attempt and copies its feature artifacts to the shared
`$RUN_OUTPUT/plans/<feature>/` directory. It does not copy outcomes into `--target-repo`.
