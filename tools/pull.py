"""Pull: what changed in Jira, Confluence and the inbox since the last pull, digested card by card (MANTIS-IMP-094).

The owner starts a pull ("pull" in chat, or the site's button). Code does steps 1 to 3 and 6. The AI does
only step 4, once per card, reading the changes alone (docs/rules/workflow/pull.md).

    python tools/pull.py                        1-3: fetch the active filters, set noise aside, print the plan
    python tools/pull.py plan [--rebuild]       the plan again without fetching (--rebuild first: after inbox digests)
    python tools/pull.py packet SLUG            4: one card's changes, compact, saved for citing ("none": items with no card)
    python tools/pull.py done SLUG [ID ...]     clear what the card pass digested (all the card's items, or the IDs given), only as this pull's packets showed them
    python tools/pull.py skip ID [ID ...]       clear items that need no digest (unrelated to any card), only as this pull's packets showed them
    python tools/pull.py headline SLUG "text"   the card's line for the brief, plain words (" | " between two lines)
    python tools/pull.py needs "text"           a line for "Needs you" in the brief
    python tools/pull.py decide "question" --option "label | evidence | consequence" --option "..." [--source KEY ...] [--recommend "label"] [--unsure "text"]
                                                a decision for the owner, shown first in the report with each option's evidence and consequence
    python tools/pull.py next "text"            a line for "What happens next" in the report
    python tools/pull.py unmapped [KEY] [--page N]   the tickets no card owns, in groups (read only: maps and skips nothing)
    python tools/pull.py backlog [GROUP] [--page N]   the pending backlog in batches, current work first, with the reason for each (read only)
    python tools/pull.py approve "owner's words"     record the owner's "apply" for this pull (needed for done and finish while the pull job is paused)
    python tools/pull.py approval               whether this pull has an approval
    python tools/pull.py finish                 6: rebuild once and write the Since-last-pull brief
    python tools/pull.py brief                  the last brief
    python tools/pull.py filters                the filters: label, type, value, active, last run, what it found
    python tools/pull.py filter add jira|confluence "Label" "value" [--off]
    python tools/pull.py filter set ID [--label X] [--value V] [--on | --off]
    python tools/pull.py filter remove ID
    python tools/pull.py filter test ID         how many items the filter selects now (one call, nothing saved)

Noise is set aside by code and never reaches the AI: a ticket whose only changes are its status,
parent or attachments, and a page edit that changed formatting only. The brief still counts them.
"""

import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import noconsole; noconsole.install()   # no console windows from background work (tools/noconsole.py)
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from atlassian import atl_client
from pullkit.brief import load_brief, pending_counts, print_brief, status as pull_status
from pullkit import approval, unmapped_review
from pullkit.commands import cmd_decide, cmd_done, cmd_fetch, cmd_finish, cmd_headline, cmd_needs, cmd_next, cmd_packet, cmd_plan, comments_tail
from pullkit.filters import cmd_filter, cmd_filters, list_filters, set_filter, test_filter
from pullkit.grouping import map_ticket, unmapped
from pullkit.state import cards, cmd_skip, state

# Other tools and the site use these names from pull (pull.cards, pull.set_filter, ...); they now live in pullkit/.
__all__ = ["cards", "comments_tail", "list_filters", "load_brief", "map_ticket", "pending_counts", "pull_status", "set_filter", "test_filter", "unmapped"]


def main(a):
    sys.stdout.reconfigure(errors="replace")
    try:
        if not a:
            cmd_fetch()
        elif a[0] == "plan":
            cmd_plan(rebuild="--rebuild" in a)
        elif a[0] == "packet" and len(a) == 2:
            cmd_packet(a[1])
        elif a[0] == "done" and len(a) >= 2:
            s = state()
            approval.require("pull.py done", s["run"].get("started"), rows=approval.waiting(s))
            cmd_done(a[1], a[2:])
        elif a[0] == "skip" and len(a) >= 2:
            cmd_skip(a[1:])
        elif a[0] == "headline" and len(a) == 3:
            cmd_headline(a[1], a[2])
        elif a[0] == "needs" and len(a) == 2:
            cmd_needs(a[1])
        elif a[0] == "decide" and len(a) >= 2:
            opts, src, rec, uns, i = [], [], "", "", 2
            while i < len(a):
                flag, val = a[i], (a[i + 1] if i + 1 < len(a) else "")
                if flag == "--option":
                    opts.append(val)
                elif flag == "--source":
                    src.append(val)
                elif flag == "--recommend":
                    rec = val
                elif flag == "--unsure":
                    uns = val
                else:
                    raise ValueError(f"unknown option {flag}")
                i += 2
            cmd_decide(a[1], opts, src, rec, uns)
        elif a[0] == "next" and len(a) == 2:
            cmd_next(a[1])
        elif a[0] == "unmapped":
            from atlassian import atl_store
            rest = [x for x in a[1:]]
            page = int(rest[rest.index("--page") + 1]) if "--page" in rest else 1
            rest = [x for x in rest if x != "--page" and not x.isdigit()]
            idx = atl_store.load_index("jira")
            return unmapped_review.one(unmapped(), rest[0], idx, page) if rest else unmapped_review.overview(unmapped(), idx, page) or 0
        elif a[0] == "backlog":
            from pullkit import backlog
            return backlog.main(a[1:], state())
        elif a[0] == "approve" and len(a) == 2:
            from atlassian import atl_updates
            s = state()
            approval.record(a[1], s["run"].get("started"), atl_updates.now(), approval.waiting(s))
            print("Approval recorded for this pull and the changes waiting now.")
        elif a[0] == "approval":
            s = state()
            ok = approval.current(s["run"].get("started"))
            late = approval.unseen(ok, approval.waiting(s)) if ok else []
            print(f"Approved: {ok['words']!r} at {ok['at']}" + (f"; {len(late)} waiting change(s) came after it and need a new approval" if late else "") if ok
                  else ("No approval for this pull." + (" The pull job is paused, so done and finish are refused." if approval.paused() else "")))
        elif a[0] == "finish":
            s = state()
            approval.require("pull.py finish", s["run"].get("started"), rows=approval.waiting(s))
            cmd_finish()
        elif a[0] == "brief":
            print_brief(load_brief().get("last"))
        elif a[0] == "filters":
            cmd_filters()
        elif a[0] == "filter":
            cmd_filter(a[1:])
        else:
            print(__doc__)
            return 1
    except (atl_client.AtlassianError, ValueError) as exc:
        print(f"Error: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
