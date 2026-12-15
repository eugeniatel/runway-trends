---
name: runway-development
description: "Plan, implement, test and integrate Runway Trends software changes. Use for scoped parallel development, offline regressions, private baseline tracking and release preparation in this repository."
---

# Runway Development

Read the [project instructions](../../../AGENTS.md) and check the current code and tests from the repository root. Resolve links from this skill’s real directory. The [decision register](../../../methodology/README.md) owns the rules. Route definition changes to [`$fashion-methodology-research`](../fashion-methodology-research/SKILL.md) and collection findings to [`$runway-analysis`](../runway-analysis/SKILL.md).

## Divide the work

- Confirm the requested outcome and limits. Keep plans and audits read-only. Inspect existing changes, untracked files and local instructions before editing. Preserve unrelated work, inventory drafts, existing outputs and private inputs. Never reset a shared checkout to obtain a clean test run.
- For independent tasks, agree on interfaces and split by nonoverlapping files, including tests. Give each worker an objective, owned paths, exclusions, dependencies, acceptance check and reporting destination. Reserve shared files and cross-package tests for one named owner. Raise conflicts before editing another assignment.
- Workers report directly to the coordinator in chat with changed paths, behavior, checks and results, risks, blockers and proposed follow-up. The coordinator monitors through completion, reviews each diff and tests the combined result. Keep shared records and release preparation with the designated owner.

## Test without private inputs

Use synthetic fixtures and fresh temporary databases. For database tests, replace `WORK` with a new disposable path, run `python3 -B runway.py --db WORK migrate` and check `python3 -B runway.py --db WORK db-status`. Avoid legacy defaults and the live inventory. Test changed behavior, failure cases and affected workflows. Check that corrections withdraw stale results while retaining prior revisions.

For a portable check, copy `runway.py`, `label_search.py`, `collect_vogue.py`, `schema.sql`, `migrations/`, `runway_core/`, `methodology/`, `tests/` and the Python and SQL sources from `research/` into a temporary directory. Exclude Git metadata, local environments, databases, `data/`, `work/`, media and weights. From that copy run the relevant focused tests, then the combined checks with standard Python and SQLite.

```sh
python3 -B -E -S -m unittest -v tests.test_integration_workflow
python3 -B -E -S -m tests.rehearsal
python3 -B -E -S -m unittest discover
```

The [rehearsal](../../../tests/rehearsal/workflow.py) generates its own fixtures. Verify that the correction changes dependent findings. Report the runtime, actual tests run, failures, skips and anything left untested.

## Protect the baseline and release

Use `python3 -B -m runway_core.baseline --help` for new tracking. For an authorized private comparison, preserve the original input order, hashes, settings, model and [recognition drafts](../../../runway_core/recognition/__init__.py). Run `capture DRAFT.json` on each full draft and save each output to a fresh private file. Run `compare BEFORE.json AFTER.json` on those captures. Check status, changed inputs, skipped groups and changed outputs before interpreting differences in coverage, abstentions or disagreements. Equal counts can hide changed readings. Keep permissions and mixed-gallery eligibility explicit.

Treat previously seen examples as development material. Replay checks reproducibility. Accuracy claims require [independent evaluation](../../../methodology/04-evidence-and-reliability.md) with frozen predictions, unexposed groups, blind references, coverage and errors including omissions. Keep implementation, calibration, validation and publication decisions separate.

Before publication, inspect the exact proposed files and diff for private material, local paths, conversation identifiers and unsupported claims. Obtain approval for the exact content and destination. If authorized to publish, select only approved files, verify the remote result and report any remaining gaps.
