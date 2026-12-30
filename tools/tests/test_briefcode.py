"""Code-first briefs (tools/briefcode.py), the one-call gate (tools/onecall.py) and the measurement helpers (tools/algomeasure.py).
Synthetic data in temp folders; every model call is a stub. The setting is off by default and the old agent path is then unchanged."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, os, tempfile, unittest
from datetime import date
from pathlib import Path
from unittest import mock

import algomeasure, brief, briefcode, jobs, onecall, people
from daily import tasks_store as T

TODAY = date(2026, 12, 1)


def data():
    return {"tasks": [{"id": "t1", "title": "Send Acme the Widget plan", "status": "todo", "due": "2026-11-30"},
                      {"id": "t2", "title": "Someday", "status": "todo", "due": ""}],
            "followups": {"Sam Lee": {"items": [{"id": "f1", "topic": "Widget pricing answer", "kind": "wait", "created": "2026-11-21",
                                                 "chase": "2026-12-01", "card": "widget"}], "steps": []}},
            "meetings": [{"name": "Widget sync", "time": "10:00", "attendees": ["Sam Lee"], "cards": ["widget"], "purpose": "plan"}],
            "open_items": [{"id": "q1", "topic": "Does Widget need a template?", "status": "Open", "features": ["widget"]}],
            "changes": [{"date": "2026-11-30", "kind": "source", "title": "Acme notes", "card": "widget"}], "last": "2026-11-30"}


def boom(*a, **k):
    raise SystemExit("the stub refuses")


def reply(obj):
    return lambda prompt, role, model=None: (json.dumps(obj), {"input": 100, "output": 20, "cost_usd": 0.01, "wall": 2, "model": "stub"})


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = Path(self.tmp.name)
        for obj, name, value in ((T, "DIR", d), (T, "TASKS", d / "tasks.json"), (T, "ARCHIVE", d / "archive.json"), (T, "SUGGEST", d / "suggestions.json"),
                                 (T, "LOCK", d / ".lock"), (brief, "DIR", d / "briefs"), (onecall, "CALL", None), (people, "find", lambda *a, **k: None)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)

    def suggestions(self):
        return json.loads((Path(self.tmp.name) / "suggestions.json").read_text(encoding="utf-8"))


class Daily(Base):
    def test_facts_are_written_by_code_with_references(self):
        secs = briefcode.daily_facts(TODAY, data())
        names = [s["name"] for s in secs]
        self.assertEqual(names[:4], ["Today's meetings", "Open questions per meeting", "Due tasks", "Waiting on others"])
        refs = [b["ref"] for s in secs for b in s["bullets"]]
        self.assertEqual(refs, [f"F{i}" for i in range(1, len(refs) + 1)])
        due = next(s for s in secs if s["name"] == "Due tasks")["bullets"]
        self.assertEqual([b["text"] for b in due], ["Send Acme the Widget plan"])
        self.assertIn("chase today", next(s for s in secs if s["name"] == "Waiting on others")["bullets"][0]["detail"])

    def test_the_brief_still_renders_when_the_model_stub_raises(self):
        onecall.CALL = boom
        r = briefcode.daily(today=TODAY, data=data())
        s = self.suggestions()
        self.assertFalse(s["summary_generated"])
        self.assertIn("not generated", s["summary_note"])
        self.assertIn("the stub refuses", s["summary_note"])
        self.assertTrue(s["facts"] and s["items"])
        self.assertEqual(s["items"][0]["title"], "Send Acme the Widget plan")
        self.assertTrue(r["no_model_call"])

    def test_not_allowed_makes_no_call(self):
        calls = []
        onecall.CALL = lambda *a, **k: calls.append(1)
        briefcode.daily(today=TODAY, data=data(), allowed=False)
        self.assertEqual(calls, [])
        self.assertFalse(self.suggestions()["summary_generated"])

    def test_one_call_picks_points_and_bad_ones_are_dropped(self):
        onecall.CALL = reply({"points": [{"text": "Chase Sam Lee on Widget pricing", "why": "open ten days", "who": "Sam Lee", "refs": ["F4"]},
                                         {"text": "Invented", "refs": ["F99"]},
                                         {"text": "Meet on 2026-12-09", "refs": ["F1"]}]})
        r = briefcode.daily(today=TODAY, data=data())
        s = self.suggestions()
        self.assertTrue(s["summary_generated"])
        self.assertEqual([i["title"] for i in s["items"]], ["Chase Sam Lee on Widget pricing"])
        self.assertEqual(len(s["dropped"]), 2)
        self.assertEqual(r["usage"]["output"], 20)

    def test_the_self_rating_is_shown_beside_the_brief_not_in_it(self):
        onecall.CALL = reply({"points": [{"text": "Chase Sam Lee on Widget pricing", "why": "open ten days", "refs": ["F4"]}],
                              "self_rating": {"score": 7, "reason": "facts are thin", "uncertainty": "pricing owner", "blocker": "no due date"}})
        r = briefcode.daily(today=TODAY, data=data())
        s = self.suggestions()
        self.assertEqual(s["self_rating"]["score"], 7.0)
        self.assertNotIn("facts are thin", json.dumps(s["items"]))
        self.assertIn("Self-rating 7/10: facts are thin", r["summary"])

    def test_a_missing_source_is_said_plainly(self):
        onecall.CALL = boom
        briefcode.daily(today=TODAY, data=dict(data(), missing=["open questions"]))
        self.assertIn("Incomplete: no open questions could be read", self.suggestions()["summary_note"])

    def test_out_writes_a_file_and_not_the_live_suggestions(self):
        onecall.CALL = boom
        out = Path(self.tmp.name) / "run.json"
        briefcode.daily(today=TODAY, data=data(), out=out)
        self.assertTrue(out.exists())
        self.assertFalse((Path(self.tmp.name) / "suggestions.json").exists())


GATHER = """BRIEF for: Widget sync. Today 2026-12-01 (Tuesday).
Meeting: Widget sync, tue 10:00, attendees Sam Lee; next 2026-12-01.
PERSON Sam Lee: role Lead.
  FOLLOW-UP [f1] wait: Widget pricing answer (open 10 days, raised 1x, card widget)
QUESTION THEY CAN ANSWER (named in a note) [Open] on widget: Does Widget need a template?
DECISION 2026-11-30: Acme keeps the old import.

OUTSIDE THIS MEETING'S SCOPE (2): leave out unless the objective or written agenda touches one.
  - Sam Lee follow-up [f9] raise: something else
Write the brief as JSON (format in tools/brief.py)"""


class Meeting(Base):
    def test_facts_come_from_the_gather_lines(self):
        title, secs = briefcode.meeting_facts("Widget sync", gather=lambda who: print(GATHER))
        self.assertEqual(title, "Widget sync")
        self.assertEqual([s["name"] for s in secs], ["Meetings", "Due and waiting", "Open questions", "Changes since the last brief", "Left out"])
        self.assertIn("2 item(s) outside this meeting's scope", secs[-1]["bullets"][0]["text"])
        fu = secs[1]["bullets"][0]
        self.assertEqual((fu["followup"], fu["card"], fu["detail"]), ("f1", "widget", "about Sam Lee"))

    def test_the_meeting_brief_renders_and_saves_when_the_model_stub_raises(self):
        onecall.CALL = boom
        r = briefcode.meeting("Widget sync", gather=lambda who: print(GATHER))
        saved = list((Path(self.tmp.name) / "briefs").glob("*-meeting.json"))
        self.assertEqual(len(saved), 1)
        b = json.loads(saved[0].read_text(encoding="utf-8"))
        self.assertEqual(b["sections"][0]["name"], "Summary")
        self.assertIn("not generated", b["sections"][0]["bullets"][0]["text"])
        self.assertIn("Due and waiting", [s["name"] for s in b["sections"]])
        self.assertFalse(r["generated"])

    def test_top_points_and_decide_together_from_one_call(self):
        onecall.CALL = reply({"points": [{"text": "Ask Sam Lee for the pricing answer", "why": "ten days open", "refs": ["F2"]}],
                              "decide": [{"text": "Whether a template is needed", "refs": ["F3"]}]})
        r = briefcode.meeting("Widget sync", gather=lambda who: print(GATHER))
        names = [s["name"] for s in r["brief"]["sections"]]
        self.assertEqual(names[:2], ["Top points", "Decide together"])
        self.assertEqual(r["brief"]["sections"][0]["bullets"][0]["followup"], "f1")


class Setting(unittest.TestCase):
    def test_off_by_default_and_only_true_turns_it_on(self):
        for s, on in (({}, False), ({"code_first_briefs": "yes"}, False), ({"code_first_briefs": 1}, False), ({"code_first_briefs": True}, True)):
            self.assertEqual(briefcode.enabled(s), on)

    def run_job(self, setting):
        agent, code = [], []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(jobs, "DIR", Path(d)), \
                mock.patch("local_config.load", return_value=setting), \
                mock.patch.object(jobs, "_run_agent", lambda job: agent.append(job["type"])), \
                mock.patch.object(briefcode, "run_job", lambda t, a="": code.append(t) or
                                  {"summary": "ok", "usage": None, "no_model_call": True}), mock.patch.object(jobs, "_prune", lambda: None):
            for t in ("daily-brief", "meeting-brief"):
                jobs.run({"id": f"x-{t}", "type": t, "arg": "Sam Lee"})
        return agent, code

    def test_setting_off_leaves_the_old_agent_path_unchanged(self):
        self.assertEqual(self.run_job({}), (["daily-brief", "meeting-brief"], []))

    def test_setting_on_takes_the_code_first_path(self):
        self.assertEqual(self.run_job({"code_first_briefs": True}), ([], ["daily-brief", "meeting-brief"]))

    def test_the_call_uses_its_own_role_so_the_agent_jobs_model_setting_is_untouched(self):
        roles = []
        out = Path(tempfile.gettempdir()) / "briefcode-role-test.json"
        with mock.patch.object(onecall, "CALL", lambda p, role, model=None: roles.append(role) or ("{}", None)):
            briefcode.daily(today=TODAY, data=data(), out=out)
        out.unlink(missing_ok=True)
        self.assertEqual(roles, ["brief-points"])


class OneCall(unittest.TestCase):
    def test_no_model_switch_blocks_the_real_call(self):
        with mock.patch.object(onecall, "CALL", None), mock.patch.dict(os.environ, {"MANTIS_NO_MODEL": "1"}), \
                mock.patch.object(onecall, "_real", lambda *a, **k: self.fail("a real call was attempted")):
            r = onecall.call("p", "cardpass")
        self.assertFalse(r["ok"])
        self.assertIn("switched off", r["error"])

    def test_a_raising_stub_is_a_failure_not_a_crash(self):
        with mock.patch.object(onecall, "CALL", lambda *a, **k: 1 / 0):
            r = onecall.call("p", "cardpass")
        self.assertFalse(r["ok"])
        self.assertIn("ZeroDivisionError", r["error"])


class Measure(unittest.TestCase):
    def test_price_uses_the_report_fit(self):
        self.assertEqual(algomeasure.price({"input": 25000, "output": 5000}), 0.3)
        self.assertEqual(algomeasure.price({"input": 25000, "output": 5000}, "claude-sonnet-5-5"), 0.15)
        self.assertEqual(algomeasure.price({"cache_read": 1_000_000}), 0.2)

    def test_compare_against_the_card_baseline(self):
        r = algomeasure.compare({"input": 9000, "output": 3000, "cost_usd": 0.14, "wall": 30, "model": "stub"}, "card")
        self.assertEqual(r["vs_baseline"]["cost_saving_pct"], 67)
        self.assertEqual(r["vs_baseline"]["seconds_ratio"], 0.3)
        self.assertTrue(r["vs_baseline"]["within_estimate"])
        self.assertIn("note", algomeasure.compare({}, "daily-brief")["baseline"])

    def test_sizes(self):
        self.assertEqual(algomeasure.size("x" * 40), {"chars": 40, "tokens_chars4": 10, "tokens_chars2": 20})


class SavingTwice(unittest.TestCase):
    """brief.save and followups.add (bug hunt 2026-12-29): a re-save never doubles follow-ups (M10)."""
    def setUp(self):
        import followups
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        for obj, name, value in ((brief, "DIR", self.dir / "briefs"), (followups, "FILE", self.dir / "followups.json"),
                                 (followups, "LOCK", self.dir / "followups.lock"), (people, "find", lambda *a, **k: None)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch("builtins.print")
        p.start()
        self.addCleanup(p.stop)

    def items(self):
        return json.loads((self.dir / "followups.json").read_text(encoding="utf-8"))["items"]

    def test_saving_a_brief_twice_keeps_one_followup(self):
        f = self.dir / "b.json"
        f.write_text(json.dumps({"for": "Sam", "sections": [{"name": "Ask", "bullets": [{"text": "Ask about X"}]}],
                                 "new_followups": [{"topic": "Chase the SKU rule"}]}), encoding="utf-8")
        brief.save(f)
        brief.save(f)   # after a REPEATS warning, or a re-run the same day
        self.assertEqual([i["topic"] for i in self.items()], ["Chase the SKU rule"])

    def test_the_same_followup_in_other_words_of_spacing_or_case_is_one(self):
        import followups
        a = followups.add("Sam", "Chase the SKU rule", card="widget")
        b = followups.add("Sam", "  chase the  SKU rule ", card="widget")
        self.assertEqual(a["id"], b["id"])
        self.assertTrue(b.get("duplicate"))
        self.assertEqual(len(self.items()), 1)

    def test_a_followup_done_earlier_can_be_added_again(self):
        import followups
        a = followups.add("Sam", "Chase the SKU rule")
        followups.update(a["id"], "done")
        followups.add("Sam", "Chase the SKU rule")
        self.assertEqual(len(self.items()), 2)

    def test_a_same_day_rerun_keeps_the_window_from_the_last_earlier_meeting_brief(self):   # L7
        from datetime import timedelta
        today = date.today()
        (self.dir / "briefs").mkdir()
        for when, kind in ((10, "meeting"), (3, "handover"), (0, "meeting")):
            day = (today - timedelta(days=when)).isoformat()
            (self.dir / "briefs" / f"{day}-sam-{kind}.json").write_text(json.dumps({"for": "Sam", "kind": kind, "date": day}), encoding="utf-8")
        self.assertEqual(brief.last_brief("Sam", today)["date"], (today - timedelta(days=10)).isoformat())

    def test_another_person_or_card_is_another_followup(self):
        import followups
        followups.add("Sam", "Chase the SKU rule", card="widget")
        followups.add("Dana", "Chase the SKU rule", card="widget")
        followups.add("Sam", "Chase the SKU rule", card="other")
        self.assertEqual(len(self.items()), 3)


if __name__ == "__main__":
    unittest.main()
