"""Questions and Meetings without overload (review finding B2, 2026-12-24), on the real app scripts with synthetic data.

Node loads the app files into one context (as the browser does, without a page) and renders the agenda and the questions
list. Checked: five per section or group, the rest in the page behind "N more" (nothing lost), and the order.
python -m unittest tests.test_overload_screens   (from tools/)
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "site_assets" / "app"

HARNESS = r"""
const vm = require("vm"), fs = require("fs"), path = require("path");
const [app, dataFile] = process.argv.slice(2), data = JSON.parse(fs.readFileSync(dataFile, "utf8"));
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const ctx = vm.createContext({ console, esc, window: { __LIVE: { extra: { meetings: data.meetings } } }, document: { addEventListener() {} },
  UI: { widget() {}, action() {}, onShow() {}, empty: (s) => s }, S: {}, ST: { raised: new Set(), qGroup: "Who" }, MEET: data.MEET, LV: { nextM: data.nextM },
  QALL: data.QALL, QF: { who: "Anyone", feat: "All features", pri: "Any priority" }, QOPT: { who: ["Anyone"], feat: ["All features"], pri: ["Any priority"] },
  NEXTM: {}, CK: "", CHEV: "", REAL: { today: "2026-12-24" }, TODAYD: new Date("2026-12-24T12:00:00"), WEEK: ["Mon", "Tue", "Wed", "Thu", "Fri"], DATES: {}, TODAY_D: "Thu" });
for (const f of ["today-features-layout.js", "screens-questions-growth.js", "widgets-meetings-questions.js"]) vm.runInContext(fs.readFileSync(path.join(app, f), "utf8"), ctx, { filename: f });
vm.runInContext("QALL.forEach(() => QCTX.push(['', []]))", ctx);
const out = {};
for (const [k, code] of Object.entries(data.run)) out[k] = vm.runInContext(code, ctx);
process.stdout.write(JSON.stringify(out));
"""


def ag(n, label):
    return [[f"{label} {k}", ""] for k in range(1, n + 1)]


def section(name, n):
    return {"name": name, "items": [{"text": f"{name} {k}"} for k in range(1, n + 1)]}


def q(text, pri="None", meet="Not on an agenda", who="You"):
    return {"q": text, "who": who, "feat": "General", "fa": "", "fs": [], "pri": pri, "how": "", "st": "Open", "meet": meet}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Screens(unittest.TestCase):
    def render(self, run, MEET=(), meetings=(), QALL=(), nextM=None):
        with tempfile.TemporaryDirectory() as d:
            h, f = Path(d) / "harness.js", Path(d) / "data.json"
            h.write_text(HARNESS, encoding="utf-8")
            f.write_text(json.dumps({"MEET": list(MEET), "meetings": list(meetings), "QALL": list(QALL), "nextM": nextM, "run": run}), encoding="utf-8")
            r = subprocess.run(["node", str(h), str(APP), str(f)], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            return json.loads(r.stdout)

    # ---- the agenda ----
    def agenda(self, sections):
        flat = [[it["text"], ""] for s in sections for it in s["items"]]
        return self.render({"html": "meetAgendaHtml(0)"}, MEET=[{"id": "m1", "n": "Synthetic", "ag": flat, "w": []}],
                           meetings=[{"id": "m1", "name": "Synthetic", "agenda": sections}])["html"]

    def test_each_section_shows_five_and_keeps_the_rest_one_press_away(self):
        html = self.agenda([section("Decide", 2), section("Ask", 7), section("Chase", 11)])
        self.assertEqual(html.count('data-raise="'), 20, "every stored item is in the page")
        self.assertEqual(sorted(set(x.split('"')[0] for x in html.split('data-raise="0-')[1:]), key=int), [str(k) for k in range(20)])
        parts = html.split('<div class="qg agsec">')[1:]
        self.assertEqual(len(parts), 3)
        for part, name, n in zip(parts, ["Decide", "Ask", "Chase"], [2, 7, 11]):
            shown = part.split('<div class="acc more-acc">')[0]
            self.assertIn(f">{name}<small>{n} items</small>", part)
            self.assertEqual(shown.count('data-raise="'), min(n, 5))
            self.assertEqual(part.count("data-more"), 1 if n > 5 else 0)
            if n > 5:
                self.assertIn(f">Show all {n}</button>", part)

    def test_rows_keep_the_agenda_order_across_sections(self):
        html = self.agenda([section("Decide", 6), section("Ask", 1)])
        self.assertLess(html.index("Decide 6"), html.index("Ask 1"))
        self.assertIn('data-raise="0-6"', html.split("Ask 1")[0][-400:])   # the Ask row keeps its flat index, the key "Mark as raised" uses

    def test_sections_that_do_not_match_the_rows_show_one_list_without_headings(self):
        html = self.render({"html": "meetAgendaHtml(0)"}, MEET=[{"id": "m1", "n": "S", "ag": ag(8, "Item"), "w": []}],
                           meetings=[{"id": "m1", "agenda": [section("Ask", 3)]}])["html"]
        self.assertEqual(html.count('data-raise="'), 8)
        self.assertNotIn("<h3", html)
        self.assertIn(">Show all 8</button>", html)

    def test_an_empty_agenda_says_so(self):
        html = self.render({"html": "meetAgendaHtml(0)"}, MEET=[{"id": "m1", "n": "S", "ag": [], "w": []}])["html"]
        self.assertIn("No discussion items are recorded", html)

    # ---- the questions list ----
    QS = [q("low a", "Low"), q("none next", meet="Next sync"), q("high b", "High"), q("none later", meet="Later sync"), q("none off"),
          q("medium c", "Medium"), q("none off 2"), q("high d", "High", meet="Later sync"), q("none next 2", meet="Next sync")]
    MS = [{"id": "a", "name": "Next sync", "agenda": []}, {"id": "b", "name": "Later sync", "agenda": []}]

    def questions(self, setup=""):
        return self.render({"html": f"ST.qOwn='all'; ST.qView='All'; {setup} qList()"}, QALL=self.QS, meetings=self.MS, nextM={"n": "Next sync"})["html"]

    def test_the_list_shows_five_then_n_more_with_nothing_lost(self):
        html = self.questions()
        self.assertEqual(html.count('class="qrh"'), 9)
        shown = html.split('<div class="acc more-acc')[0]
        self.assertEqual(shown.count('class="qrh"'), 5)
        self.assertIn(">Show all 9</button>", html)

    def test_order_is_priority_then_the_sooner_meeting_then_as_built(self):
        html = self.questions()
        order = [t for t in (x.split("<")[0] for x in html.split('<span class="t clamp">')[1:])]
        self.assertEqual(order, ["high d", "high b", "medium c", "low a", "none next", "none next 2", "none later", "none off", "none off 2"])

    def test_a_group_opened_before_a_redraw_stays_open(self):
        html = self.questions("ST.qMore = new Set(['Who:You']);")
        self.assertIn('<div class="acc more-acc open">', html)
        self.assertIn(">Show fewer</button>", html)

    def test_relevance_reason_is_a_separate_panel(self):
        html = self.render({"html": "ST.qOwn='all'; ST.qView='Relevant'; qList()"},
                           QALL=self.QS, meetings=self.MS, nextM={"n": "Next sync"})["html"]
        self.assertIn('<div class="t">Showing 2 of 9<details class="why">', html)
        self.assertIn('<div class="why-panel"><p>High priority, or on the agenda of Next sync.', html)

    def test_a_short_group_has_no_more_button(self):
        html = self.render({"html": "ST.qOwn='all'; ST.qView='All'; qList()"}, QALL=self.QS[:3], meetings=self.MS)["html"]
        self.assertNotIn("data-more", html)

    def test_grouped_by_meeting_the_next_meeting_comes_first_and_no_agenda_last(self):
        html = self.questions("ST.qGroup='Meeting';")
        heads = [x.split("<")[0] for x in html.split('<div class="qgh"><span class="t">')[1:]]
        self.assertEqual(heads, ["Next sync", "Later sync", "Not on an agenda"])


if __name__ == "__main__":
    unittest.main()
