---
name: runway-analysis
description: "Apply existing Runway Trends rules to source intake, view matching, visual readings, evidence review and comparisons within or across runway collections. Use for questions about specific evidence and findings."
---

# Runway Analysis

Resolve links from this skill’s real directory. Read the [project scope](../../../AGENTS.md), [decision register](../../../methodology/README.md) and relevant chapters. Run commands from the repository root. Route new definitions, boundary changes and decision records to [`$fashion-methodology-research`](../fashion-methodology-research/SKILL.md) and software work to [`$runway-development`](../runway-development/SKILL.md).

## Establish the evidence

1. Define the question, event, season, line, positioning, eligible population and counting unit. Keep a mixed presentation intact for gallery coverage. Require documented eligibility for a line-specific estimate. Clothing cues alone cannot establish membership.
2. Apply the [evidence rules](../../../methodology/04-evidence-and-reliability.md). Retain source, credit, date, URL or timecode, original position, capture, derivatives and available hashes. Check each source separately for retrieval, storage, derivatives, automated analysis, training, evaluation and publication. Unknown, expired or denied rights block the corresponding use. Preserve any narrower private development scope and disclose unverified rights. Never infer clearance from access.
3. Inspect a synthetic metadata packet with `python3 -B -m runway_core.evidence example`. Preview the proposed packet on a separate migrated work database with `python3 -B -m runway_core.evidence --db WORK preview PACKET.json`. Use `intake` only when authorized. Check `registry EVENT`, `proposals EVENT`, `records EVENT` and `coverage EVENT` separately.
4. Match each subject in a frame using distinctive cues beyond the feature being tested. Group crops, syndicated captures and repeats. Keep candidate links separate from reviewed matches. Count one appearance across its views and states. Preserve unmatched positions, alternative matches and order gaps. Report gallery positions until appearance identity is supported. Verify walk order separately.

## Read and measure

- For [annotated galleries](../../../runway_core/gallery/__init__.py), join by gallery, position and image digest. Use `python3 -B -m runway_core.gallery overview INPUT.json PLAN.json` for counts and `analyze` for the full draft. Keep [image measurements](../../../runway_core/photo/__init__.py), [detector outputs](../../../runway_core/recognition/__init__.py) and visual judgments separate. A similarity score proposes a match. A detector miss cannot establish visual absence.
- Inspect the whole look, then each relevant layer, component, region and side, including beauty, geometry and movement where visible. Record the view, cue, nearest alternative and decisive missing evidence. Retain supported forms when ownership or construction is uncertain. Separate physical identity, appearance, styling, attributed claims and interpretation.
- Require adequate inspection for absence. Keep indeterminate, unobservable, conflicting and unexamined cases unresolved. Disclose inapplicable exclusions. For fixed eligibility, report positives P, absences A, unresolved U and N = P + A + U. Give prevalence bounds P/N to (P + U)/N and resolution coverage (P + A)/N. A zero denominator gives no estimate. Recalculate disputed populations separately.

## Compare and review

For [collection analysis](../../../methodology/13-collection-composition-and-sequence.md), specify whether features co-occur on a look, wearer, item or component. Test alternative orders and design groupings. Separate observed changes from differences between looks. Pin current measurement revisions in the plan for [one event](../../../runway_core/collection/workflow.py), [two named events](../../../runway_core/compare/__init__.py) or [binary traits over comparable seasons](../../../runway_core/trends/__init__.py). Align definitions, units, opportunities and source coverage. Check missing seasons and weighting. A pairwise contrast alone cannot show persistence or adoption.

Use `python3 -B -m runway_core.inspection --db WORK queue EVENT` to locate coverage gaps. Prioritize missing views and disputes that could change the answer. Preserve original readings and disagreements. Separate machine drafts, human review and independent evaluation. Reserve unexposed groups for blind review and withhold operator queues from reviewers. After corrections recheck dependent results against current evidence and rules.

Report in chat with linked supporting and contrary examples, denominators, uncertainty, search and review status, and what remains open. Apply the [inference rules](../../../methodology/07-statistical-inference.md) before generalizing. Keep exploratory findings private pending approval of the exact content and destination.
