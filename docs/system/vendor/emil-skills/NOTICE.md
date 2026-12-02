# Notice: skills derived from emilkowalski/skills

Four skills in `.claude/skills/` come from https://github.com/emilkowalski/skills, which is published under the MIT licence (text in `LICENSE` beside this file,
copied verbatim from the repository's LICENSE file on 2026-12-02). The licence requires its notice to travel with copies; this file and `LICENSE` are that notice.

| Mantis skill | Upstream skill | Local changes |
|---|---|---|
| `emil-design-eng` | `emil-design-eng` | one frontmatter line added: `disable-model-invocation: true` (runs only when named) |
| `break-ui` | `break-ui` | none: identical to the upstream version below |
| `review-animations` | `review-animations` | none: identical to the upstream versions below |
| `apple-motion` | `apple-design` | renamed on 2026-10-10 so it does not shadow the user-level HIG reviewer; `disable-model-invocation: true` added |

Confirmed: the upstream repository is public, its LICENSE (MIT, Copyright (c) 2026 Emil Kowalski) was first added on 2026-06-29, before every upstream version the local files match, and the text above is copied
verbatim from it. Compared against the upstream git history on 2026-12-02 (a full clone):

| Local file | Equals upstream content at |
|---|---|
| `break-ui/SKILL.md`, `break-ui/CATALOG.md` | commit e8a175d (2026-10-02) |
| `review-animations/SKILL.md` | commit 85e8e23 (2026-09-15) |
| `review-animations/STANDARDS.md` | commit 86cf9f7 (2026-07-21) |
| `emil-design-eng/SKILL.md` | commit 85e8e23 plus one added frontmatter line (`disable-model-invocation: true`) |
| `apple-motion/SKILL.md` | upstream `apple-design` at commit 85e8e23 with the rename and that same added line |

Not confirmed: when or from where the local copies were taken (no commit was recorded then), so the commits above show which content the files equal, not an original source commit. Current upstream main
(`cdc447ac47ade70daa931b5134a56f9ba0b26e95`, 2026-11-29) is newer and differs from all of them.
