# Runway Trends

## Handover

**15 December 2026 · Phase 17.5.** The software now supports a private recognition baseline and repeatable comparisons. Review the proposed checkpoint before publication. Phase 18 remains a proposal.

**Development evidence.** Count published gallery positions until appearances and order are confirmed. Automated outputs remain unreviewed. A reproducible run cannot establish recognition accuracy, line eligibility or rights. Check the local workspace instructions and private history for pilot-specific permissions and exclusions.

**Next research priorities, when authorized**

1. Review detached patches and distinguish arms and carried objects from garment edges. Sample finer color and motif details, compare partially visible components and measure missing coverage by gallery. Preserve disagreements and collect separate judgments before tuning.
2. Verify rights for each use before formal intake. Reconcile appearances, views and sequence. Require documented line eligibility before comparing womenswear rates. Keep later additions and other lines separate.
3. Keep Maison Margiela mainline ready-to-wear SS27 separate as the methodology pilot. A reviewed census, fresh calibration and independent evaluation remain open.

**Open proposals** include composite prominence and styling scores and the evidence standard for industry-wide fiber claims.

## Choose the workflow

Resolve paths from the repository root. If a project skill is missing from the picker, read its linked instructions directly.

- [`$runway-analysis`](.agents/skills/runway-analysis/SKILL.md) for collection questions, evidence, comparison, interpretation and review priorities.
- [`$runway-development`](.agents/skills/runway-development/SKILL.md) for software, migrations, tests and integration.
- [`$fashion-methodology-research`](.agents/skills/fashion-methodology-research/SKILL.md) for vocabulary, visual boundaries, measurement design and recording approved decisions.

The [decision register](methodology/README.md) and linked chapters define the method. [Edition 5](methodology/README.md#status-and-history) covers 222 accepted decisions through Chapter 18. Read relevant chapters first, or all chapters once when resuming the full vocabulary project. Track acceptance, specification, implementation and independent validation separately.

Use English in chat. Research, audits and plans are read-only. Apply existing rules autonomously. Raise consequential new choices with numbered recommendations, evidence and trade-offs.

Keep proposal numbers stable. Check the register and outstanding proposals before assigning the next number. Distinguish proposals from approvals awaiting documentation. When asked to record decisions, update only the approved scope across chapters, register, cases and history. Verify each decision has one matching entry and a working link.

## Architecture

| Task | Entry points |
|---|---|
| Legacy inventory and source import | [Inventory guide](README.md), `runway.py`, `label_search.py`, `schema.sql`, `collect_vogue.py` (permitted saved HTML via `--html`) |
| Work databases and recovery | [Migrations](migrations/) and [runway_core](runway_core/) modules `db`, `recovery`, `runs` |
| Evidence and review | `evidence` for sources, permissions and matches, `observations` for revisions, `visual` and `values` for drafts, `inspection` for coverage, `measurement` and `dependencies` for counts and support |
| Analysis and evaluation | `collection` for one event, `compare` for two, `trends` for binary histories, `evaluation` for independent review design and rehearsal |
| Exploratory workflows | `gallery` for annotations, `photo` for image measurements and supplied readings, [recognition](runway_core/recognition/__init__.py) for local CPU drafts with separate dependencies and pinned weights |
| Examples and checks | [Research prototypes](research/), [synthetic rehearsal](tests/rehearsal/), [tests](tests/) |

## Research limits

- Apply the [evidence rules](methodology/04-evidence-and-reliability.md). Link observations to matched sources. Separate visible form, construction, styling, attributed claims and interpretation. Check each component, layer and region against the whole look, including geometry and movement in usable video. Retain visible cues when ownership is uncertain.
- Count each eligible unit once across views. Report the denominator, exclusions, coverage and uncertainty bounds. Retain unresolved eligible units. Missing evidence and detector negatives cannot prove absence. Keep [illustrations](methodology/05-visual-cases.md), publisher hints, machine drafts and human reviews distinct.
- Follow the [statistical framework](methodology/07-statistical-inference.md). Separate a census from inference. Check eligibility, weighting, design grouping and order alternatives. A gallery contrast cannot establish persistence across seasons or consumer adoption.
- Track exposure by feature, capture, appearance and family. Keep linked views together. Reserve unseen groups and complete sequences for relevant blind tests. Freeze predictions before review. Keep operator queues away from reviewers. Audit omissions as well as proposed labels.

## Offline checks

Run from the repository root with Python 3.9+ and SQLite. Use synthetic inputs and disposable databases only. Core checks need no model or private files.

```sh
python3 -B -E -S -m unittest tests.test_integration_workflow
python3 -B -E -S -m unittest discover
python3 -B -E -S -m tests.rehearsal
```

Always pass `--db` for database work. Legacy commands can default to the live inventory. `init` imports legacy records. Test migrations in a fresh directory.

```sh
scratch=$(mktemp -d) &&
python3 -B runway.py --db "$scratch/test.sqlite" migrate &&
python3 -B runway.py --db "$scratch/test.sqlite" db-status
```

Keep backups with their checksums. Restore to a new file and verify fingerprints. Pin inputs, versions and revisions. Check run status before resuming. Recheck current support and replay dependent findings after changes. Raw SQL alone can miss invalidations.

For authorized private comparisons, see [baseline setup](runway_core/baseline/__init__.py) and `python3 -B -m runway_core.baseline --help`. Use `capture` on a saved recognition draft, then `compare` on two captures. Preserve originals and check for changes in population or method before interpreting differences.

## Parallel work and completion

1. Run independent tasks in parallel. Agree on interfaces, assign non-overlapping files and reserve shared changes for the coordinator. Protect concurrent edits, live inventory, manifests, media and existing drafts. Implementation, collection processing, inventory changes, validation and publication each need authorization.
2. The coordinator monitors each stream through completion, reads final reports and verifies the integrated result. Review the scoped diff and run focused and combined checks. Report changes, checks, failures and limits. Refresh this handover with next tasks, open proposals and approvals awaiting documentation.
3. The repository is public. Keep private inputs, results, model files, personal paths and conversation details out of shared files. Verify the public version before describing released capabilities. Before publishing, obtain approval for the exact content and destination. Check the branch and changes, select only approved files and verify the remote result.

**Private history.** The ignored local archive `work/handovers/through-phase17.md` preserves earlier instructions and pilot procedures. Resolve its historical links from the repository root. Keep the archive private.
