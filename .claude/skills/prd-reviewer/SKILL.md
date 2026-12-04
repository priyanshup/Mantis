---
name: prd-reviewer
description: Review a product requirements document or spec against what Mantis knows and a fixed checklist, and return findings, not a rewrite. Use when the owner says "review this PRD", "check this spec", "is this ready for refinement", or accepts the suggestion after a PRD arrives. Do not use to write or edit a PRD, epic or story (pm-epics-stories) or to find edge cases only (pm-edge-cases).
---

# PRD reviewer

Follow `docs/rules/workflow/drafting.md`. Template: `mantis/TEMPLATES/prd-review.md`. Read the document in full first (an inbox file: `python tools/extract.py`, then the extracted text).

## Checklist (each answered from the document, with the line quoted)

1. Problem and who has it, with evidence. 2. Persona and primary job (`pm-personas`, `pm-jtbd`). 3. Outcome and measure: baseline, target, guardrail, decision rule (`pm-success-metrics`).
4. Scope: in, out, no-gos. 5. Requirements that can be tested: behaviour, data, rules, acceptance. 6. Edge cases and failure paths (`pm-edge-cases`). 7. Dependencies, owners, dates.
8. Risks and open questions with owners. 9. Every technical or product recommendation: status (proposed or approved, by whom), alternatives on one measure, what would change it; unsourced cost, ROI or dates are findings. 10. Terms: match the glossary and product names (`mantis/knowledge/glossary.md`).

## Compare with Mantis

Look up the feature card and its sources (`python tools/search.py "<topic>"`, `python tools/contradictions.py context --card <slug>`). A statement that disagrees with a
card or source on a date, number, scope, owner or meaning is a finding with both sides quoted and cited. Do not settle it; the owner does.

## Write

A table: *severity* (blocker, should fix, nit) · *where* (section or quoted line) · *finding* · *why it matters* · *suggested question*. Facts about the document apart from what Mantis
knows apart from your opinion. At most 5 questions for the author, ranked. The document is not edited and nothing is sent.
