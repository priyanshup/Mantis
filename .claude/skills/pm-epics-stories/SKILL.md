---
name: pm-epics-stories
description: Write Jira epics and user stories with acceptance criteria, and the requirements part of a PRD. Use when creating or reviewing an epic, splitting it into stories, or writing acceptance criteria or testable requirements. To review an existing PRD, use prd-reviewer.
---

# Epics and stories

Templates: `mantis/TEMPLATES/epic.md` and `mantis/TEMPLATES/user-story.md`. Reference: the team's epic and story named in `CLAUDE.local.md`.

**Epic**
1. Problem, persona with responsibilities, numbered jobs, then acceptance criteria per job.
2. Each job gets an MVP or Post MVP label, one stem ("Given <context>, when <action>, then:") and a list of outcomes a tester can pass or fail one at a time.
3. No "?" on a label and no "defined limit" without the value. Write [TBC] and propose an open question (`docs/rules/workflow/drafting.md`, "Drafts only").
4. A technical or design choice in an epic is either agreed (cite who and where recorded) or listed as **Proposed** with the trigger that would change it, never written as a requirement.

**Stories**
1. One story per job. Split a job if it fails Small or Testable.
2. Use "As a <persona>, I want to <action>, so that <outcome>", then Background and problem statement (link the epic, don't repeat it), criteria, edge cases, out of scope and open questions. Story criteria are plain one-liners with no Given/When/Then stem, as in the team's live story; the stem is for the epic only (owner, 2026-11-02).
3. Keep criteria inside the story's job: a download story carries no upload criteria.
4. Check INVEST: Independent, Negotiable, Valuable, Estimable, Small, Testable. Say which letter fails and how to fix it.
5. Run pm-edge-cases on every story.
6. Keep open questions and drafting notes out of the criteria. When the live Jira ticket exists, compare the copy with it and say if the copy is stale.

Method: INVEST, Bill Wake, 2003 (https://xp123.com/invest-in-good-stories-and-smart-tasks/). Given/When/Then comes from behaviour-driven development.
