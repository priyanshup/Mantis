---
name: pm-plain-writing
description: Make product documents easy to read, non-repetitive and plain. Use on every feature page, epic, story, PRD, answer, summary, slide, deck, talk, leadership message, plan or meeting preparation before running the humanizer.
---

# Plain writing

1. **Point first.** The first line of the page and of each section gives the answer, its business implication and the decision or action wanted. A senior reader should follow the logic in one pass; keep material uncertainty beside the claim it limits.
2. **Say it once.** Each fact lives in one section. Elsewhere, refer to it. Delete recaps, "key takeaways" and repeated status. There is no word limit: cut repetition, not substance.
3. **Short sentences.** Split any sentence over 25 words. One idea per bullet.
4. **Plain words.** Write "buy" not "purchase", "help" not "assist", "use" not "leverage". Spell out acronyms or link the glossary.
5. **Active voice and named people.** "Sam sends the list", not "the list will be shared".
6. **Show the shape.** Comparisons go in a table, sequences in numbered steps, flows in a diagram. Don't describe a table in prose.
7. **Read it as an outsider.** Would an engineer new to the team understand it without asking? Remove anything they would skip.
8. **Reader first.** Name the reader and the question they are asking before you write; use their words, not system terms; show what is unsettled where they will see it (`docs/rules/workflow/drafting.md`, "Before drafting for a reader").
9. Run the `humanizer` skill after these rules, once the text is final (then `tools/repeats.py` where the page rules ask for it), and check every citation survived.
10. **Rate it before handing over.** Check the work against its purpose, audience, accuracy, completeness and clarity, fix what you can, then give the owner a score out of 10 with the reason, any uncertainty and any blocker, outside the text to be sent (`docs/rules/OUTPUTS_GUIDE.md`, "Quality bar and self-rating").

Method: GOV.UK clear language (https://guidance.publishing.service.gov.uk/writing-to-gov-uk-standards/writing-guidelines/clear-language/). Mantis rules: docs/rules/OUTPUTS_GUIDE.md.
