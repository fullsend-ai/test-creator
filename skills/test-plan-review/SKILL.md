---
name: test-plan-review
description: Reviews a generated test plan for completeness, consistency, and quality using a 5-criteria rubric. Scores, auto-revises, and re-scores (max 2 cycles). Use for automated quality assessment and iterative improvement of generated test plans.
user-invocable: false
model: claude-opus-4-6
allowedTools:
  - Read
  - Write
  - Bash
  - Glob
  - Skill
---

# Test Plan Reviewer

Internal orchestrator: scores five criteria (0–2 each), then auto-revises and re-scores failing plans up to twice.

## Usage

This skill is not user-invocable. It is called by:
- `test-plan.create` (Step 4)
- orchestrator flows that need score + auto-revision

## Inputs

### From arguments
Parse `$ARGUMENTS` to extract:
1. **Feature directory** (required): path to directory containing `TestPlan.md`

### Auto-detection
If `test-plan.create` just generated a plan this session and no arguments were given, use its feature directory.

## Process

### Model selection for review forks

For every score, review, and revise `Agent` call, including repeated cycles,
omit the `model` parameter so normal runtime resolution uses the active model
for this review skill. Never pass a per-call `inherit` value, model ID, or
family alias as a model override.

### Step 0: Python dependencies

Install the test-plan package (scripts are then importable anywhere):
```bash
bash "${CLAUDE_SKILL_DIR}/../../scripts/bootstrap.sh" --layout "${CLAUDE_SKILL_DIR}" || exit 1
(cd "$(cd -P "${CLAUDE_SKILL_DIR}/../.." && pwd -P)" && uv sync --extra dev)
```

If installation fails, inform the user and do NOT proceed.

### Step 1: Read Test Plan and Resolve Source Strategy

1. Read `<feature_dir>/TestPlan.md`
2. Read frontmatter to extract `source_key`:
   ```bash
   source_key=$(cd "$(cd -P "${CLAUDE_SKILL_DIR}/../.." && pwd -P)" && \
                uv run python scripts/frontmatter.py read <feature_dir>/TestPlan.md source_key)
   ```
3. Resolve the strategy with the shared snapshot-primary resolver: use
   `<feature_dir>/.source-strategy.md` if saved by `test-plan.create`; otherwise fetch from Jira and
   save it. Fail if neither source is available.
   ```bash
   repo_root=$(cd -P "${CLAUDE_SKILL_DIR}/../.." && pwd -P)
   resolve_result=$(cd "$repo_root" && uv run python scripts/resolve_strategy.py <feature_dir> "$source_key")
   resolve_exit=$?

   if [ "$resolve_exit" -ne 0 ]; then
       echo "ERROR: scripts/resolve_strategy.py failed to resolve the source strategy — stopping review." >&2
       echo "$resolve_result" >&2
       exit 1
   fi

   strategy_file_path=$(printf '%s\n' "$resolve_result" | jq -r '.strategy_file')
   ```

   Jira access is read-only; the resolver returns stable `jira_fetch_failed` and never accepts partial strategies.

   Keep `strategy_file_path` as a persistent local snapshot: never remove it, including at Step 5 or
   between cycles; reuse it unchanged for every Step 4e re-score.

4. Compute interface coverage, AC/NFR citation validity, bidirectional scope coverage, and
   actionability evidence deterministically (not as LLM judgments). [`scripts/build_citation_inputs.py`](../../scripts/build_citation_inputs.py)
   derives `ac_count`/`nfr_categories` from `strategy_file_path` and calls the validators:

   ```bash
   gate_result=$(cd "$repo_root" && uv run python scripts/build_citation_inputs.py <feature_dir> --strategy-file "$strategy_file_path") || {
       echo "ERROR: scripts/build_citation_inputs.py failed to construct citation gate inputs — stopping review." >&2
       echo "$gate_result" >&2
       exit 1
   }

   interface_coverage_result=$(printf '%s\n' "$gate_result" | jq -c '.interface_coverage_result')
   ac_citations_result=$(printf '%s\n' "$gate_result" | jq -c '.ac_citations_result')
   ac_coverage_result=$(printf '%s\n' "$gate_result" | jq -c '.ac_coverage_result')
   scope_coverage_result=$(printf '%s\n' "$gate_result" | jq -c '.scope_coverage_result')
   actionability_result=$(printf '%s\n' "$gate_result" | jq -c '.actionability_result')
   ```

   On nonzero exit, stop: gate-input construction failed (for example, unreadable strategy or parser
   bug), an execution failure, not plan data; never fall back to degraded mode. Before create-cases, `valid: true` is expected: blank Section 9.2 Test Cases and unpopulated Section 6.2
   are skipped. Once Section 6.2 is populated, each populated row needs a `TC-E2E-*` or `TC-UI-*`
   reference. `missing_e2e_or_ui_in_6_2` identifies declared non-pending interfaces with populated
   rows lacking either reference;
   `missing_in_6_2` identifies absent, blank, or placeholder rows. Actionability `valid` covers only
   blocking `bare_tbd`/`missing_details`; `advisory_gaps` records missing/vague versions and
   incomplete test-data examples. Pass both to the score agent. Section 3.1 needs substantive
   environment/configuration evidence; headings and vague/unavailable-only statements block. The
   same occurrence-level TBD classifier applies to Sections 3.1–3.3: grounded
   `TBD — Resolution: ...`, including `derive` from a named overlay, is allowed; bare/unresolved TBD
   blocks. RBAC needs a role, permissions, and concrete resource (`all`/`any`/`every` collections and
   wildcard resources are not concrete). Count examples only in explicit example labels/table
   columns or `e.g.`/`for example` clauses.

5. Have Python read TestPlan.md frontmatter, validate `additional_docs` paths, and read those files;
   never trust the LLM to resolve paths:

   ```bash
   additional_docs_raw=$(cd "$repo_root" && uv run python scripts/resolve_additional_docs.py <feature_dir>) || {
       echo "ERROR: scripts/resolve_additional_docs.py failed — stopping review." >&2
       echo "$additional_docs_raw" >&2
       exit 1
   }

   additional_docs_result=$(printf '%s\n' "$additional_docs_raw" | jq -c '.docs')
   ```

6. Run deterministic scope (Section 2.1) and boilerplate (Sections 1.3/2.3/8) checks; results feed
   SCOPE FIDELITY and SPECIFICITY without an LLM call. Resolve team pattern overrides from
   TestPlan.md `components`, mapped to `COMPONENT_TEST_DIR_MAP` names by
   `get_component_test_dir.py --teams-only`:

   ```bash
   team_list=$(cd "$repo_root" && uv run python scripts/get_component_test_dir.py --teams-only <feature_dir>) || {
       echo "ERROR: scripts/get_component_test_dir.py --teams-only failed — stopping review." >&2
       echo "$team_list" >&2
       exit 1
   }

   scope_check_result=$(cd "$repo_root" && uv run python scripts/validate_test_scope.py <feature_dir>/TestPlan.md \
       --include-teams="$team_list" --checks-dir=scripts/checks) || {
       echo "ERROR: scripts/validate_test_scope.py failed — stopping review." >&2
       echo "$scope_check_result" >&2
       exit 1
   }

   boilerplate_result=$(cd "$repo_root" && uv run python scripts/detect_boilerplate.py <feature_dir>/TestPlan.md \
       --include-teams="$team_list" --checks-dir=scripts/checks) || {
       echo "ERROR: scripts/detect_boilerplate.py failed — stopping review." >&2
       echo "$boilerplate_result" >&2
       exit 1
   }
   ```

   `validate_test_scope.py`/`detect_boilerplate.py` return JSON and always exit 0. Nonzero means a
   script failure (such as bad path/config); stop as for other Step 1 execution failures.

### Step 2: Score (fork)

Load calibration examples and stop on nonzero exit. On a Step 4e re-score, use the 4e JSON's
`team_list` for `--include-teams` and its results for every substitution below, never earlier-cycle
or shell-carried values. Add pairs under `calibration/core/`, optional
`calibration/ui/`, or `calibration/<team>/`; do not edit this skill for examples.

```bash
calibration_raw=$(cd "$repo_root" && uv run python scripts/load_calibration.py \
    "${CLAUDE_SKILL_DIR}/calibration" --include-teams="$team_list") || {
    echo "ERROR: scripts/load_calibration.py failed — stopping review." >&2
    echo "$calibration_raw" >&2
    exit 1
}

calibration_text=$(printf '%s\n' "$calibration_raw" | jq -r '.calibration_text')
printf '%s\n' "$calibration_raw" | jq -r '.warnings[]?' >&2
```

Read the score agent prompt from `${CLAUDE_SKILL_DIR}/prompts/score-agent.md`.

Launch a **forked** score agent (omit Agent `model`, per Model selection above) with these substitutions:
- `{FEATURE_DIR}` = feature directory path
- `{TEST_PLAN_PATH}` = `<feature_dir>/TestPlan.md`
- `{STRATEGY_FILE_PATH}` = `strategy_file_path` from Step 1
- `{CALIBRATION_TEXT}` = `calibration_text` from `load_calibration.py` above
- `{INTERFACE_COVERAGE_RESULT}` = JSON from Step 1 (`interface_coverage_result`)
- `{AC_CITATIONS_RESULT}` = JSON from Step 1 (`ac_citations_result`)
- `{AC_COVERAGE_RESULT}` = JSON from Step 1 (`ac_coverage_result`)
- `{SCOPE_COVERAGE_RESULT}` = JSON from Step 1 (`scope_coverage_result`)
- `{ACTIONABILITY_RESULT}` = JSON from Step 1 (`actionability_result`)
- `{ADDITIONAL_DOCS_CONTENT}` = JSON from Step 1 (`additional_docs_result`)
- `{SCOPE_CHECK_RESULT}` = JSON from Step 1 (`scope_check_result`)
- `{BOILERPLATE_RESULT}` = JSON from Step 1 (`boilerplate_result`)

The score agent returns rubric scores and a grounding cross-reference table.

**Completeness checks performed by the score agent:**

| Section | Check |
|---------|-------|
| 1.1 Purpose | Does it clearly state what is being tested and why? |
| 1.2 Scope | Are in-scope and out-of-scope explicitly defined? |
| 1.3 Test Objectives | Is there at least one objective per STRAT acceptance criterion (every AC covered), plus grounded NFR objectives where applicable? |
| 2.1 Test Levels | Are the selected levels appropriate for the feature type? |
| 2.3 Priorities | Are P0/P1/P2 definitions specific to this feature, not generic? |
| 3.1 Cluster Config | Is substantive environment/configuration evidence present, with versions/dependencies specified or unknowns recorded with an explicit resolution path? Vague/unavailable-only content and bare/unresolved TBDs are blocking; missing/vague versions remain advisory when the section is otherwise substantive. |
| 3.2 Test Data | Are test-data requirements concrete enough to act on, with incomplete format/examples retained as advisory gaps? |
| 4 Interfaces Under Test | Are entries grounded in source documents, not fabricated? |
| 6.1 E2E Scenarios | Is the E2E Scenario Summary populated with TC-E2E-* entries? (empty until create-cases runs) |
| 6.2 E2E Coverage | Does each non-pending interface from Section 4 have at least one `TC-E2E-*` or `TC-UI-*` reference in each populated Section 6.2 row? Checked deterministically via `interface-coverage` (Step 1). (Empty until create-cases runs) |
| 7.1 Disconnected | Addressed with testing considerations or explicitly marked Not Applicable with justification? |
| 7.2 Upgrade | Addressed with testing considerations or explicitly marked Not Applicable with justification? |
| 7.3 Performance | Addressed with testing considerations or explicitly marked Not Applicable with justification? |
| 7.4 RBAC | Addressed with testing considerations or explicitly marked Not Applicable with justification? |
| 7.5 Security | Addressed with testing considerations or explicitly marked Not Applicable with justification? |
| 8 Risks | Are risks specific to this feature, not boilerplate? |
| 9 Environment | Is there enough detail to set up a test environment? |

### Step 3: Review (fork)

Read the review agent prompt from `${CLAUDE_SKILL_DIR}/prompts/review-agent.md`.

Launch a **forked** review agent (omit Agent `model`, per Model selection above) with these substitutions:
- `{CLAUDE_SKILL_DIR}` = `${CLAUDE_SKILL_DIR}` (the selected review skill directory)
- `{FEATURE_DIR}` = feature directory path
- `{ASSESSMENT_TEXT}` = full output from the score agent (Step 2)
- `{FIRST_PASS}` = `true` (first assessment cycle)
- `{CYCLE}` = `0` on the first pass; `reassess_cycle` on Step 4f re-reviews

The review agent writes rubric scores, feedback, and validated frontmatter to
`<feature_dir>/TestPlanReview.md`.

**Consistency checks performed by the review agent:**
- Do the interfaces in Section 4 align with the scope in Section 1.2?
- Do the test levels in Section 2.1 match the interface types in Section 4?
- Are priority assignments in Section 6.1 consistent with the definitions in Section 2.3?
- Does Section 9.2 list all interfaces from Section 4? (deterministic, from Step 1 `interface-coverage`)
- Are NFR categories in Section 7 consistent with the feature scope? (e.g., a feature that pulls images should not mark Disconnected as N/A)
- Does Section 6.2 E2E Coverage Matrix include all non-pending interfaces from Section 4 and at least one `TC-E2E-*` or `TC-UI-*` reference per populated interface row? (deterministic, from `missing_in_6_2`/`missing_e2e_or_ui_in_6_2`; unpopulated until create-cases runs)

### Step 3.5: Enforce Citation Gate

Reapply Scope Fidelity/Specificity caps and the Actionability correction deterministically.
`enforce_citation_gate.py` always exits 0 and reports JSON: blocking evidence caps Actionability
above 1 to 1/2; valid evidence with no blocking gaps raises 0/1 to 2/2. `actionability_capped` /
`actionability_raised` is true only if that correction changes the score.

```bash
repo_root=$(cd -P "${CLAUDE_SKILL_DIR}/../.." && pwd -P)
gate_result=$(cd "$repo_root" && uv run python scripts/enforce_citation_gate.py <feature_dir> \
    --ac-citations-result "$ac_citations_result" --ac-coverage-result "$ac_coverage_result" \
    --scope-check-result "$scope_check_result" --boilerplate-result "$boilerplate_result" \
    --scope-coverage-result "$scope_coverage_result" --actionability-result "$actionability_result")
gate_status=$(printf '%s\n' "$gate_result" | jq -r '.status')

case "$gate_status" in
    overridden|ok|skip) ;;
    *)
        echo "ERROR: scripts/enforce_citation_gate.py failed — stopping review." >&2
        echo "$gate_result" >&2
        exit 1
        ;;
esac
gate_next=$(printf '%s\n' "$gate_result" | jq -r '.next')
```

If `overridden`, Step 4 uses the corrected scores/feedback. Any status besides `overridden`/`ok`/`skip` is a gate failure; stop.
Every non-error result carries `next` (`revise`/`proceed`): the `filter_for_revision.py` decision on
the corrected scores.

### Step 4: Check Criteria and Revise (max 2 cycles)

Branch **only** on `gate_next` from Step 3.5. Do not decide from the verdict, total, or your own
reading of the scores — a Ready verdict with any `scores.*` below 2 still requires revision.

- `proceed` → go to Step 5. The result can be Ready with non-empty
  `actionability_result.advisory_gaps`; these are follow-ups, not revision failures.
- `revise` → enter the Revision Loop. Missing/vague OpenShift/RHOAI versions or incomplete
  test-data format/examples in `advisory_gaps` alone do not trigger revision.

#### Revision Loop

Initialize cycle counter: `reassess_cycle=0`

The cap limits revise launches, not scoring: every revision that changes `TestPlan.md`, including
the last, is re-scored (4d–4h) so the final review matches the shipped plan.

**4a. Revision decision:** Continue only if `reassess_cycle < 2` and the latest script decision says
revise — `gate_next` from Step 3.5 on the first cycle, the 4h `filter_for_revision.py` output
afterwards. Otherwise stop the loop and proceed to Step 5.

**4b. Launch revise agent (fork):**

Increment `reassess_cycle`, then record the plan checksum. Shell variables do not survive between
Bash calls, so the command prints the value; note it as `plan_sum_before` for 4c:

```bash
if plan_sum_before=$(cksum < <feature_dir>/TestPlan.md); then echo "plan_sum_before=${plan_sum_before}"; else echo "plan_sum_before=READ_FAILED"; fi
```

Read the revise agent prompt from `${CLAUDE_SKILL_DIR}/prompts/revise-agent.md`.

Launch (omit Agent `model`, per Model selection above) with substitutions:
- `{CLAUDE_SKILL_DIR}` = `${CLAUDE_SKILL_DIR}` (the selected review skill directory)
- `{FEATURE_DIR}` = feature directory path
- `{STRATEGY_FILE_PATH}` = `strategy_file_path` from Step 1
- `{ADDITIONAL_DOCS_CONTENT}` = `additional_docs_result` from Step 1 (refreshed by Step 4e on later cycles)
- `{CYCLE}` = `reassess_cycle` (`1` or `2`)

The revise agent edits TestPlan.md (only sections mapped to failing criteria). `auto_revised` is
cumulative: never reset to `false`.

**4c. Check whether the plan changed:**

```bash
if plan_sum_after=$(cksum < <feature_dir>/TestPlan.md); then echo "plan_sum_after=${plan_sum_after}"; else echo "plan_sum_after=READ_FAILED"; fi
```

Compare the two printed values yourself. If both reads succeeded and `plan_sum_after` equals
`plan_sum_before`, stop and proceed to Step 5 (the latest review still describes the plan). If
either read printed `READ_FAILED`, treat the cycle as changed: re-score if `TestPlan.md` is
readable. If it is missing or unreadable, stop with `not_rescored` (see **Not re-scored** after 4h).
Otherwise mark the review revised and continue to 4d — on every cycle, including the last:

```bash
(cd "$(cd -P "${CLAUDE_SKILL_DIR}/../.." && pwd -P)" && uv run python scripts/frontmatter.py set <feature_dir>/TestPlanReview.md auto_revised=true)
```

**4d. Save cumulative state:**

```bash
(cd "$(cd -P "${CLAUDE_SKILL_DIR}/../.." && pwd -P)" && uv run python scripts/preserve_review_state.py save <feature_dir>)
```

**4e. Re-score:**

Delete the existing review file to force a clean re-assessment:
```bash
rm <feature_dir>/TestPlanReview.md
```

Refresh Step 1 items 4–6 against the revised `TestPlan.md`; the revise agent may change Sections 4,
6.2, 9.2, or citations. Pass the saved `strategy_file_path` snapshot from Step 1 explicitly as
`--strategy-file` to `build_citation_inputs.py`. Shell variables do not survive between Bash calls, so
run the same Step 1 item 4–6 commands, with their stop-on-failure handling unchanged, in one Bash call.
Start it with `repo_root=$(cd -P "${CLAUDE_SKILL_DIR}/../.." && pwd -P) || exit 1`, and end it by
emitting the refreshed evidence as one JSON object:

```bash
jq -cn --arg team_list "$team_list" --argjson interface_coverage_result "$interface_coverage_result" \
  --argjson ac_citations_result "$ac_citations_result" --argjson ac_coverage_result "$ac_coverage_result" \
  --argjson scope_coverage_result "$scope_coverage_result" --argjson actionability_result "$actionability_result" \
  --argjson additional_docs_result "$additional_docs_result" --argjson scope_check_result "$scope_check_result" \
  --argjson boilerplate_result "$boilerplate_result" '$ARGS.named'
```

Keep this 4e JSON in context: it supplies this cycle's values to Step 2, the Step 3.5 gate, and the
next revise agent's `{ADDITIONAL_DOCS_CONTENT}`.

Repeat Step 2 with the revised `TestPlan.md` and the 4e JSON; omit Agent `model`.

**4f. Re-review:** Omit Agent `model`.

Repeat Step 3 with `{FIRST_PASS}=false` and `{CYCLE}=reassess_cycle`. Then, before Step 3.5, validate
the replacement review (the gate would otherwise exit on invalid frontmatter first):

```bash
(cd "$(cd -P "${CLAUDE_SKILL_DIR}/../.." && pwd -P)" && uv run python scripts/frontmatter.py validate <feature_dir>/TestPlanReview.md) || echo "REPLACEMENT_REVIEW_INVALID"
```

If the file is missing or this prints `REPLACEMENT_REVIEW_INVALID`, stop with `not_rescored`; skip
Step 3.5 and 4g–4h (a missing review would read as a normal `SKIP`). Otherwise run Step 3.5 with the
flags filled from the 4e JSON (`team_list` and the five validator results), not earlier-cycle values.

**4g. Restore before_scores and revision history:**

```bash
(cd "$(cd -P "${CLAUDE_SKILL_DIR}/../.." && pwd -P)" && uv run python scripts/preserve_review_state.py restore <feature_dir>)
```

**4h. Check criteria again:**

Run after 4g so the score-regression check sees the restored `before_score` (the 4f gate ran before
it, so ignore its `gate_next`):

```bash
(cd "$(cd -P "${CLAUDE_SKILL_DIR}/../.." && pwd -P)" && uv run python scripts/filter_for_revision.py <feature_dir>)
```

Branch only on this output: return to 4a on `REVISE` (4a enforces the cycle cap); otherwise
(`SKIP`) proceed to Step 5.

**Not re-scored.** When 4c or 4f stops with `not_rescored`, return `review_outcome: not_rescored` plus a
one-line reason, skipping Step 5. Never treat it as `SKIP` or present a verdict; an earlier review
(leftover `TestPlanReview.md` or `.review-state.json`) is diagnostic evidence only.

### Step 5: Present Results

Keep persistent `strategy_file_path` for future reviews and re-scores.

Read the final review file and present a summary to the user:

```markdown
## Test Plan Review — {feature_name}

**Score: {score}/10 — Verdict: {verdict}**

| Criterion | Score |
|-----------|-------|
| Specificity | {n}/2 |
| Grounding | {n}/2 |
| Scope Fidelity | {n}/2 |
| Actionability | {n}/2 |
| Consistency | {n}/2 |

{If before_score differs from score:}
**Delta: {before_score} → {score} ({+/-difference})**

{If verdict = Ready:}
The test plan is ready for test case generation; any `actionability_result.advisory_gaps` stay visible
in `TestPlanGaps.md` and do not block. Run `/test-plan-create-cases <feature_dir>`.

{If verdict = Revise (after max cycles):}
The test plan improved but still has issues; see `<feature_dir>/TestPlanReview.md`. Provide source documents (ADR, API spec) for blocking grounding or operational gaps; advisory actionability gaps alone do not require them.

{If verdict = Rework:}
The test plan needs significant rework; the source strategy may lack detail. See `<feature_dir>/TestPlanReview.md` and provide source documents for blocking grounding or operational gaps; advisory actionability gaps alone do not require them.

{If this plan is already in an open PR and reviewer comments exist:}
Use `/test-plan-resolve-feedback <PR_URL>` to triage and apply PR feedback items.
```

## Anti-hallucination Rules

The score agent MUST follow these constraints when reviewing and suggesting improvements:

**NEVER**:
- Invent resolution paths for TBDs (e.g., "check version in ADR section 3" when no ADR exists or that section doesn't specify versions)
- Add specific requirements, API endpoints, or version constraints not present in source documents
- Fabricate documentation references ("see design doc for details" when no design doc exists)
- Assume information exists in documents without verifying, or invent details for specificity

**ALWAYS**:
- For `actionability == 2`, retain a genuinely unknown required value only as `TBD — Resolution: {concrete action} from/with/by/before/after/using {named source or timing}`. The resolution path must be grounded in an actual source or a known owner/timing; `derive` is valid when the named source grounds the derivation. Apply this rule independently to each TBD in Sections 3.1, 3.2, and 3.3. Missing or vague OpenShift/RHOAI versions and incomplete test-data format/examples may remain as advisory gaps and do not by themselves prevent Actionability 2/2.
- Keep bare/unresolved TBDs, missing or non-substantive Section 3.1 environment/configuration, and unusable or broad-collection RBAC evidence as blocking actionability gaps; they must not support an Actionability score of 2/2. Keep advisory gaps visible in TestPlanGaps.md without requesting source documents solely for those advisories.
- Defer unresolved items to TestPlanGaps.md; only suggest changes directly traceable to source material

## What This Skill Does NOT Do

Does NOT generate plans (`/test-plan-create`) or test cases (`/test-plan-create-cases`), modify the
source strategy, submit anything to Jira, or resolve PR comments (`/test-plan-resolve-feedback <PR_URL>`).

$ARGUMENTS
