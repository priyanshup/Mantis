---
name: premortem-release-readiness
description: Run a pre-mortem and a readiness check for a feature nearing release, from its card and sources. Use when the owner asks "are we ready to launch", "what could go wrong with X's release", "premortem for Y", or accepts the suggestion when a feature nears release. Do not use for discovery-stage features (pm-feature-framing), to approve a release, or to write acceptance criteria.
---

# Pre-mortem and release readiness

Follow `docs/rules/workflow/drafting.md`. Template: `mantis/TEMPLATES/premortem.md`.

## Read

The feature card (status, `review_on`, measurement, gaps, conflicts), its open questions and next steps (`python tools/steps.py` for the card's next steps, `python tools/entry.py show <ID>` for each open gap),
`python tools/followups.py list`, decisions (`python tools/decisions.py`), and the last launch-review notes if any.

## Write

1. **Premortem.** "It is a month after launch and it failed." Failure stories, each tied to a fact or marked **Assumed**: users cannot use it, data is wrong, support is not ready, a dependency slips,
   the metric does not move, a market or distributor surprise, rollback is hard. Rank by likelihood × harm, as a judgement labelled as one.
2. **Readiness checks**, each *ready · not ready · unknown*, with the evidence line or "no evidence in Mantis": scope agreed, acceptance and test evidence, data and migration, measurement plan
   with baseline and `review_on`, support and training, communication, rollout and rollback, owners named.
3. **Recommendation** (go, go with conditions, hold), labelled Proposed, with the conditions, each with an owner or "no owner yet", and the trigger that would change it (a result or date, not a general caveat). Compare hold and go-with-conditions on the same measure. The owner decides; the draft records no decision.

Missing evidence is reported as missing, never filled in. At most 5 questions. Offer a follow-up or task for each condition; the owner approves each one before it exists.
