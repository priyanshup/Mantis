"""Card pass (tools/cardpass.py, tools/knowledge/cardpass_check.py): code drafts, one stubbed call proposes, code checks, apply writes only the bytes shown.
Synthetic fixtures in a temp folder; the model is always a stub (onecall.CALL), so nothing is sent."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import base64, json, os, tempfile, unittest
from pathlib import Path
from unittest import mock

import cardpass, onecall; from knowledge import cards; from knowledge import cardpass_check as chk; from knowledge import knowledge_log

D = "MANTIS" + "-DOC-"
A, B, U = D + "0001", D + "0011", D + "0021"   # two linked sources and one that is not linked

CARD = f"""---
feature: widget
title: Widget
source_documents: []
match_topics: [widget]
updated: 2026-01-01
---
## In one paragraph

Widget lets Acme stores upload stock. The import is planned for March 2026.

## Business rules agreed so far

- Rows are checked first.
- Rows are checked first.
- Only Sam Lee can upload.

{cards.MARK}

generated
"""


def digest(topic, body):
    return f"---\ntopics: [{topic}]\noriginal_title: \"Acme notes\"\ngenerated_on: 2026-12-20\n---\n{body}\n## Change Log\n- 2026-12-20: created\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        dig, feat, top = root / "mantis" / "02_digests", root / "mantis" / "knowledge" / "features", root / "mantis" / "knowledge" / "topics"
        for p in (dig, feat, top):
            p.mkdir(parents=True)
        (dig / f"{A}.md").write_text(digest("widget", "## Summary\nSam Lee says the import rejects the whole file when one SKU is missing.\n\n"
                                           "## 2026-11-16\nThe import is Ready For Deployment after peer testing.\n\n"
                                           "## Business Rules\n- A missing SKU rejects the whole file.\n"), encoding="utf-8", newline="\n")
        (dig / f"{B}.md").write_text(digest("widget", "## Summary\nThe upload page may show a template download.\n"), encoding="utf-8", newline="\n")
        (dig / f"{U}.md").write_text(digest("other", "## Summary\nSomething else entirely, released 2026-10-01.\n"), encoding="utf-8", newline="\n")
        self.card = feat / "widget.md"
        self.card.write_text(CARD, encoding="utf-8", newline="\n")
        self.log = root / "history.jsonl"
        for obj, name, value in ((cards, "DIGESTS", dig), (cards, "FOLDERS", {"features": feat, "topics": top}), (cardpass, "ROOT", root),
                                 (cardpass, "PROPOSALS", root / "proposals"), (cardpass, "BACKUP", lambda p: None),
                                 (knowledge_log, "LOG", self.log), (onecall, "CALL", None)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop("MANTIS_UNATTENDED", None)
        self.addCleanup(os.environ.pop, "MANTIS_UNATTENDED", None)
        self.text = self.card.read_text(encoding="utf-8")

    def check(self, **edit):
        e = {"section": "Business rules agreed so far", "old_text": "", "new_text": "x", "cites": [A]}
        e.update(edit)
        return chk.check(e, self.text, [A, B], cardpass.source_text, {"product_names": {"Widget Pro": ["WPro"]}})

    def stub(self, edits):
        self.calls = []
        def fn(prompt, role, model=None):
            self.calls.append(role)
            return json.dumps(edits), {"input": 10, "output": 5, "cache_read": 0, "cache_write": 0, "cost_usd": 0.0, "wall": 1, "model": "stub"}
        onecall.CALL = fn


class Validation(Base):
    def test_a_sourced_edit_passes_and_gets_its_citation(self):
        ok, why, e = self.check(new_text='- A missing SKU "rejects the whole file".')
        self.assertTrue(ok, why)
        self.assertIn(f"({A})", e["new_text"])

    def test_an_invented_date_is_refused(self):
        ok, why, _ = self.check(new_text=f"- The import goes out on 2026-12-01 ({A}).")
        self.assertFalse(ok)
        self.assertIn("date 2026-12-01", why)

    def test_a_date_the_source_states_passes_in_either_form(self):
        self.assertTrue(self.check(new_text=f"- Checked on 16 November 2026 ({A}).")[0])

    def test_an_uncited_claim_is_refused(self):
        ok, why, _ = self.check(new_text="- Uploads are instant.", cites=[])
        self.assertFalse(ok)
        self.assertIn("uncited", why)

    def test_a_citation_to_an_unlinked_digest_is_refused(self):
        ok, why, _ = self.check(new_text=f"- Something else ({U}).", cites=[U])
        self.assertFalse(ok)
        self.assertIn("not linked", why)

    def test_naming_a_source_without_citing_it_is_refused(self):
        self.assertIn("without citing", self.check(new_text=f"- See {B}.")[1])

    def test_old_text_that_is_not_unique_is_refused(self):
        ok, why, _ = self.check(old_text="- Rows are checked first.", new_text=f"- Rows are checked first ({A}).")
        self.assertFalse(ok)
        self.assertIn("not unique", why)

    def test_old_text_that_is_missing_or_in_another_section_is_refused(self):
        self.assertIn("not in the card", self.check(old_text="- Nobody wrote this.")[1])
        self.assertIn("not in section", self.check(old_text="Widget lets Acme stores upload stock.")[1])

    def test_a_quote_not_in_the_cited_source_is_refused(self):
        ok, why, _ = self.check(new_text='- Sam Lee said "the file is always accepted anyway".')
        self.assertFalse(ok)
        self.assertIn("quote not found", why)

    def test_a_status_no_source_states_is_refused(self):
        ok, why, _ = self.check(new_text=f"- The import is released ({A}).")
        self.assertFalse(ok)
        self.assertIn("status 'released'", why)
        self.assertTrue(self.check(new_text=f"- The import is Ready For Deployment ({A}).")[0])

    def test_a_dropped_hedge_is_refused(self):
        ok, why, _ = self.check(section="In one paragraph", old_text="The import is planned for March 2026.",
                                new_text=f"The import is in March 2026 ({A}).")
        self.assertFalse(ok)
        self.assertIn("hedge 'planned'", why)

    def test_generated_and_unknown_sections_are_refused(self):
        self.assertIn("generated", self.check(section="Sources (auto)")[1])
        self.assertIn("not on the card", self.check(section="Made up")[1])
        self.assertTrue(self.check(section="Changes of 16 November 2026", new_text=f"Ready For Deployment ({A}).")[0])
        self.assertIn("date", self.check(section="Changes of 2 December 2026", new_text=f"Ready For Deployment ({A}).")[1])

    def test_product_names_are_normalised_not_refused(self):
        ok, _, e = self.check(new_text=f"- WPro and widget pro reject the whole file ({A}).")
        self.assertTrue(ok)
        self.assertEqual(e["new_text"].count("Widget Pro"), 2)
        self.assertEqual(len(e["normalised"]), 2)


class Proposing(Base):
    def test_one_call_and_an_exact_proposal_with_refusals_listed(self):
        self.stub([{"section": "Business rules agreed so far", "old_text": "- Only Sam Lee can upload.",
                    "new_text": f"- Only Sam Lee can upload; a missing SKU rejects the whole file ({A}).", "cites": [A]},
                   {"section": "Business rules agreed so far", "old_text": "", "new_text": "- Goes out 2026-12-24.", "cites": [A]}])
        prop = cardpass.propose("widget", settings={})
        self.assertEqual(self.calls, ["cardpass"])
        self.assertEqual((len(prop["accepted"]), len(prop["rejected"])), (1, 1))
        self.assertIn("date 2026-12-24", prop["rejected"][0]["reason"])
        data = base64.b64decode(prop["proposed_b64"])
        self.assertEqual(cardpass.sha(data), prop["proposed_sha"])
        self.assertEqual(cardpass.sha(self.card.read_bytes()), prop["base_sha"])
        self.assertEqual(self.card.read_text(encoding="utf-8"), self.text)   # proposing writes no card
        self.assertIn(f"source_documents: [{A}]", data.decode("utf-8"))
        self.assertIn("+- Only Sam Lee can upload; a missing SKU", prop["diff"])
        self.assertIn("--sha " + prop["proposed_sha"][:16], cardpass.report(prop))

    def test_the_self_rating_is_kept_beside_the_proposal_and_never_written_into_the_card(self):
        self.stub({"edits": [{"section": "Business rules agreed so far", "old_text": "", "new_text": f"- A missing SKU rejects the whole file ({A}).", "cites": [A]}],
                   "self_rating": {"score": 8.5, "reason": "one sourced rule", "uncertainty": "whether it is final", "blocker": ""}})
        prop = cardpass.propose("widget", settings={})
        self.assertEqual(prop["self_rating"]["score"], 8.5)
        self.assertNotIn("one sourced rule", base64.b64decode(prop["proposed_b64"]).decode("utf-8"))
        self.assertIn("Self-rating 8.5/10: one sourced rule", cardpass.report(prop))
        self.assertIn("self_rating", cardpass.pack(cardpass.draft("widget")))

    def test_nothing_new_makes_no_call(self):
        self.card.write_text(CARD.replace("source_documents: []", f"source_documents: [{A}, {B}]"), encoding="utf-8", newline="\n")
        self.stub([])
        self.assertEqual(cardpass.propose("widget", settings={})["status"], "nothing new")
        self.assertEqual(self.calls, [])

    def test_a_failing_model_gives_a_proposal_with_no_edits(self):
        def boom(*a, **k):
            raise SystemExit("not signed in")
        onecall.CALL = boom
        prop = cardpass.propose("widget", settings={})
        self.assertEqual(prop["accepted"], [])
        self.assertIn("not signed in", prop["model_error"])

    def test_the_draft_names_sections_sources_and_dates(self):
        d = cardpass.draft("widget")
        self.assertEqual([s["id"] for s in d["sources"]], [B, A])
        self.assertIn({"section": "Changes of 16 November 2026", "cites": [A], "dates": ["2026-11-16"], "how": "new section"}, d["candidates"])
        self.assertIn("ready for deployment", next(s for s in d["sources"] if s["id"] == A)["statuses"])


class Applying(Base):
    def propose(self):
        self.stub([{"section": "Business rules agreed so far", "old_text": "", "new_text": f"- A missing SKU rejects the whole file ({A}).", "cites": [A]}])
        return cardpass.propose("widget", settings={})

    def test_apply_writes_exactly_the_proposed_bytes_and_logs_it(self):
        prop = self.propose()
        cardpass.apply("widget", prop["proposed_sha"][:16])
        self.assertEqual(cardpass.sha(self.card.read_bytes()), prop["proposed_sha"])
        row = json.loads(self.log.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual((row["route"], row["approval"]), ("cardpass.apply", "sha256:" + prop["proposed_sha"][:16]))
        with self.assertRaises(SystemExit):   # applied once only
            cardpass.apply("widget", prop["proposed_sha"][:16])

    def test_apply_writes_the_card_under_the_card_lock(self):
        """M8 (2026-12-29): the card is replaced while the card-write lock is held, so a rebuild's write cannot land in between and undo it."""
        import contextlib
        prop = self.propose()
        state, seen, real_lock, real_replace = {"in": False}, [], cards.card_lock, os.replace

        @contextlib.contextmanager
        def spy(wait=30):
            with real_lock(wait):
                state["in"] = True
                try:
                    yield
                finally:
                    state["in"] = False

        def replace(src, dst):
            if Path(dst) == self.card:
                seen.append(state["in"])
            return real_replace(src, dst)

        with mock.patch.object(cards, "card_lock", spy), mock.patch.object(os, "replace", replace):
            cardpass.apply("widget", prop["proposed_sha"][:16])
        self.assertEqual(seen, [True])

    def test_apply_refuses_when_the_card_changes_after_the_check(self):
        """M8: a write that lands after the sha check but before the lock is taken is never overwritten."""
        prop = self.propose()
        real_backup = cardpass.BACKUP
        def backup_then_edit(path):   # the build rewrites the card while the backup runs
            self.card.write_text(self.text + "\nlanded meanwhile\n", encoding="utf-8", newline="\n")
        with mock.patch.object(cardpass, "BACKUP", backup_then_edit):
            with self.assertRaises(SystemExit) as e:
                cardpass.apply("widget", prop["proposed_sha"][:16])
        self.assertIn("card changed", str(e.exception.code))
        self.assertIn("landed meanwhile", self.card.read_text(encoding="utf-8"))

    def test_apply_refuses_when_the_card_changed_since_the_proposal(self):
        prop = self.propose()
        self.card.write_text(self.text + "\nhand edit\n", encoding="utf-8", newline="\n")
        before = self.card.read_bytes()
        with self.assertRaises(SystemExit) as e:
            cardpass.apply("widget", prop["proposed_sha"][:16])
        self.assertIn("card changed", str(e.exception.code))
        self.assertEqual(self.card.read_bytes(), before)

    def test_apply_refuses_when_the_bytes_differ_from_the_sha_shown(self):
        prop = self.propose()
        p = Path(prop["file"])
        saved = json.loads(p.read_text(encoding="utf-8"))
        saved["proposed_b64"] = base64.b64encode(base64.b64decode(saved["proposed_b64"]) + b"extra").decode("ascii")
        p.write_text(json.dumps(saved), encoding="utf-8")
        with self.assertRaises(SystemExit) as e:
            cardpass.apply("widget", prop["proposed_sha"][:16])
        self.assertIn("no longer match", str(e.exception.code))
        self.assertEqual(self.card.read_text(encoding="utf-8"), self.text)

    def test_apply_refuses_a_wrong_or_short_sha(self):
        prop = self.propose()
        for given in ("", prop["proposed_sha"][:8], "0" * 16):
            with self.assertRaises(SystemExit) as e:
                cardpass.apply("widget", given)
            self.assertIn("sha given", str(e.exception.code))
        self.assertEqual(self.card.read_text(encoding="utf-8"), self.text)

    def test_apply_never_runs_unattended(self):
        prop = self.propose()
        os.environ["MANTIS_UNATTENDED"] = "1"
        with self.assertRaises(SystemExit) as e:
            cardpass.apply("widget", prop["proposed_sha"][:16])
        self.assertIn("unattended", str(e.exception.code))
        self.assertEqual(self.card.read_text(encoding="utf-8"), self.text)


G, G2 = "MANTIS" + "-GAP-0001", "MANTIS" + "-GAP-0011"   # an open question on this card, and one on another card
RULE = {"section": "Business rules agreed so far", "old_text": "", "new_text": f"- A missing SKU rejects the whole file ({A}).", "cites": [A]}


class Actions(Base):
    """Question statuses and to-dos: proposed by the same call, checked by code, applied only with the sha that covers them."""
    def setUp(self):
        super().setUp()
        root = cardpass.ROOT
        (root / "mantis" / "knowledge" / "map").mkdir(parents=True)
        (root / "mantis" / "knowledge" / "map" / "open-items.json").write_text(json.dumps([
            {"id": G, "kind": "gap", "status": "Open", "status_full": "Open", "topic": "What happens to a file with a missing SKU", "features": ["widget"]},
            {"id": G2, "kind": "gap", "status": "Open", "status_full": "Open", "topic": "Something on another card", "features": ["other"]}]), encoding="utf-8")
        self.status, self.written, self.suggested, self.followed = {G: "Open", G2: "Open"}, [], [], []
        def status(rid):
            if rid not in self.status:
                raise SystemExit(f"Not found: {rid}")
            return root / f"{rid}.md", self.status[rid]
        def fail_or(fn):
            return lambda x: (_ for _ in ()).throw(RuntimeError("disk full")) if getattr(self, "failing", "") == fn else getattr(self, fn).append(x)
        for name, value in (("ENTRY_STATUS", status), ("SET_STATUS", lambda rid, st: self.written.append((rid, st))),
                            ("SUGGEST", fail_or("suggested")), ("FOLLOWUP", fail_or("followed")), ("FOLLOWUP_OPEN", lambda a: False)):
            p = mock.patch.object(cardpass, name, value)
            p.start()
            self.addCleanup(p.stop)

    def q(self, **kw):
        q = {"id": G, "strength": "Strong", "evidence": "Sam Lee says the import rejects the whole file when one SKU is missing",
             "quote": "rejects the whole file", "cites": [A]}
        q.update(kw)
        return q

    def propose(self, edits=(), questions=(), todos=()):
        self.stub({"edits": list(edits), "questions": list(questions), "todos": list(todos)})
        return cardpass.propose("widget", settings={})

    def test_the_pack_lists_the_cards_open_questions_only(self):
        pk = cardpass.pack(cardpass.draft("widget"))
        self.assertIn(f"- {G} [Open]: What happens to a file with a missing SKU", pk)
        self.assertNotIn(G2, pk)

    def test_a_card_with_many_open_questions_shows_the_most_related_and_says_how_many_are_not_shown(self):
        many = [{"id": f"MANTIS-GAP-{i + 10:03d}1", "kind": "gap", "status": "Open", "topic": f"Unrelated thing number {i}", "features": ["widget"]} for i in range(20)]
        many.insert(19, {"id": G, "kind": "gap", "status": "Open", "topic": "What happens to a file with a missing SKU", "features": ["widget"]})
        (cardpass.ROOT / "mantis" / "knowledge" / "map" / "open-items.json").write_text(json.dumps(many), encoding="utf-8")
        d = cardpass.draft("widget")
        self.assertEqual((len(d["open"]), d["open_not_shown"]), (cardpass.MAX_OPEN, 21 - cardpass.MAX_OPEN))
        self.assertEqual(next(iter(d["open"])), G)   # it shares "missing" and "file" with the new source, so it comes first
        self.assertIn(f"{21 - cardpass.MAX_OPEN} more open questions on this card are not listed", cardpass.pack(d))
        self.stub({"edits": []})
        self.assertIn("Open questions not shown to the model: 6", cardpass.report(cardpass.propose("widget", settings={})))

    def test_a_sourced_question_status_is_a_potential_resolution_written_by_code(self):
        prop = self.propose([RULE], [self.q(evidence="The question is closed and answered: rejects the file")])
        self.assertEqual(prop["actions"], [])   # "closed" is a status no cited source states
        self.assertIn("status 'closed'", prop["refused_actions"][0]["reason"])
        prop = self.propose([RULE], [self.q()])
        a = prop["actions"][0]
        self.assertEqual((a["id"], a["was"]), (G, "Open"))
        self.assertRegex(a["status"], r"^Potential Resolution \(\d{4}-\d\d-\d\d: Sam Lee says .*; source " + A + r"\)$")
        self.assertIn(f"{G} status: \"Open\" becomes \"Potential Resolution", cardpass.report(prop))

    def test_question_statuses_that_fail_a_check_are_refused_with_the_reason(self):
        cases = [(self.q(id=G2), "not an open question on this card"), (self.q(strength="Weak"), "Strong or Moderate"),
                 (self.q(quote="the import is cancelled for good"), "quote not found"), (self.q(cites=[A, B]), "exactly one source"),
                 (self.q(cites=[U]), "not linked"), (self.q(evidence="It goes out on 2026-12-01"), "date 2026-12-01"),
                 (self.q(evidence=f"See {A} for the rule"), "record ID")]
        prop = self.propose([], [c for c, _ in cases])
        self.assertEqual(prop["actions"], [])
        reasons = [x["reason"] for x in prop["refused_actions"]]
        for (_, why), got in zip(cases[:cardpass.MAX_QUESTIONS], reasons):
            self.assertIn(why, got)
        self.assertIn(f"more than {cardpass.MAX_QUESTIONS} question statuses", reasons[-1])   # the seventh is not read, and says so
        self.assertEqual(len(reasons), len(cases))

    def test_todos_need_a_linked_source_and_people_the_source_names(self):
        prop = self.propose([], [], [{"kind": "followup", "title": "Ask about the SKU rule", "why": "", "who": "Dana Ortiz", "cites": [A]},
                                     {"kind": "suggestion", "title": "Check the import before 2026-12-01", "why": "", "who": "", "cites": [A]},
                                     {"kind": "followup", "title": "Confirm the missing SKU rule", "why": "The import rejects the whole file.", "who": "Sam Lee", "direction": "wait", "cites": [A]},
                                     {"kind": "suggestion", "title": "Decide on the template download", "why": "", "who": "", "cites": [B]}])
        self.assertEqual([x["reason"][:24] for x in prop["refused_actions"]], ["names Dana Ortiz, whom n", "brings in the date 2026-"])
        self.assertEqual([(a["type"], a.get("person", a.get("title"))) for a in prop["actions"]], [("followup", "Sam Lee"), ("suggestion", "Decide on the template download")])
        self.assertEqual(prop["actions"][0]["kind"], "wait")

    def test_apply_needs_the_sha_that_covers_the_actions_and_then_does_them(self):
        prop = self.propose([RULE], [self.q()], [{"kind": "suggestion", "title": "Decide on the template download", "why": "", "who": "", "cites": [B]}])
        self.assertNotEqual(prop["approval_sha"], prop["proposed_sha"])
        self.assertIn("--sha " + prop["approval_sha"][:16], cardpass.report(prop))
        with self.assertRaises(SystemExit) as e:   # the card's own sha does not approve the actions
            cardpass.apply("widget", prop["proposed_sha"][:16])
        self.assertIn("sha given", str(e.exception.code))
        self.assertEqual((self.written, self.card.read_text(encoding="utf-8")), ([], self.text))
        cardpass.apply("widget", prop["approval_sha"][:16])
        self.assertEqual(cardpass.sha(self.card.read_bytes()), prop["proposed_sha"])
        self.assertEqual(self.written, [(G, prop["actions"][0]["status"])])
        self.assertEqual([s["title"] for s in self.suggested[0]], ["Decide on the template download"])
        row = json.loads(self.log.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(row["approval"], "sha256:" + prop["approval_sha"][:16])

    def test_an_action_edited_after_the_proposal_is_refused(self):
        prop = self.propose([], [self.q()])
        p = Path(prop["file"])
        saved = json.loads(p.read_text(encoding="utf-8"))
        saved["actions"][0]["status"] = "Closed (by the model)"
        p.write_text(json.dumps(saved), encoding="utf-8")
        with self.assertRaises(SystemExit) as e:
            cardpass.apply("widget", prop["approval_sha"][:16])
        self.assertIn("sha given", str(e.exception.code))
        self.assertEqual(self.written, [])

    def test_apply_refuses_when_a_question_changed_since_the_proposal(self):
        prop = self.propose([RULE], [self.q()])
        self.status[G] = "Closed (2026-12-27 by the owner: answered; source x)"
        with self.assertRaises(SystemExit) as e:
            cardpass.apply("widget", prop["approval_sha"][:16])
        self.assertIn("changed since the proposal", str(e.exception.code))
        self.assertEqual((self.written, self.card.read_text(encoding="utf-8")), ([], self.text))

    def test_actions_alone_change_only_the_record_of_sources_read(self):   # since M9 (2026-12-29) the sources read are recorded on the card
        import re
        prop = self.propose([], [], [{"kind": "suggestion", "title": "Decide on the template download", "why": "", "who": "", "cites": [B]}])
        self.assertIn("+reviewed_documents: [", cardpass.report(prop))
        cardpass.apply("widget", prop["approval_sha"][:16])
        self.assertEqual(re.sub(r"(?m)^reviewed_documents:.*\n", "", self.card.read_text(encoding="utf-8")), self.text)
        self.assertEqual(len(self.suggested), 1)

    def test_a_failure_part_way_says_what_was_done_and_blocks_a_repeat(self):
        prop = self.propose([RULE], [self.q()], [{"kind": "followup", "title": "Confirm the missing SKU rule", "why": "", "who": "Sam Lee", "cites": [A]}])
        self.failing = "followed"
        with self.assertRaises(SystemExit) as e:
            cardpass.apply("widget", prop["approval_sha"][:16])
        self.assertIn("Stopped part-way", str(e.exception.code))
        self.assertIn(f"{G}: Potential Resolution", str(e.exception.code))
        self.assertEqual(json.loads(self.log.read_text(encoding="utf-8").splitlines()[-1])["outcome"], "partial")
        with self.assertRaises(SystemExit) as e:
            cardpass.apply("widget", prop["approval_sha"][:16])
        self.assertIn("refused", str(e.exception.code).lower())
        self.assertEqual(len(self.written), 1)


    # bug hunt 2026-12-29 ------------------------------------------------------------------
    FU = {"kind": "followup", "title": "Confirm the missing SKU rule", "why": "The import rejects the whole file.", "who": "Sam Lee", "direction": "wait", "cites": [A]}

    def test_a_followup_already_open_is_refused_at_propose(self):   # M10
        import followups, people
        root = cardpass.ROOT
        for obj, name, value in ((followups, "FILE", root / "followups.json"), (followups, "LOCK", root / "followups.lock"), (people, "find", lambda *a, **k: None),
                                 (cardpass, "FOLLOWUP_OPEN", cardpass._followup_open)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        followups.add("Sam Lee", "Confirm the missing SKU rule", card="widget", kind="wait")
        prop = self.propose([], [], [self.FU])
        self.assertEqual(prop["actions"], [])
        self.assertIn("already an open follow-up", prop["refused_actions"][0]["reason"])


    def test_after_apply_the_sources_read_are_no_longer_new(self):   # M9: an actions-only pass
        prop = self.propose([], [], [self.FU])
        with mock.patch("builtins.print"):
            cardpass.apply("widget", prop["approval_sha"][:16])
        self.assertEqual(cardpass.draft("widget")["sources"], [])   # nothing new: the next pass makes no call
        self.stub({"edits": []})
        self.assertEqual(cardpass.propose("widget", settings={})["calls"], 0)
        self.assertEqual(sorted(prop["marked_read"]), sorted([A, B]))


    def test_an_approved_suggestion_is_saved_when_today_already_has_ten(self):   # L29
        from datetime import date
        from daily import tasks_store
        d = cardpass.ROOT / "tasks"
        d.mkdir()
        for name, value in (("DIR", d), ("TASKS", d / "tasks.json"), ("ARCHIVE", d / "archive.json"), ("SUGGEST", d / "suggestions.json"), ("LOCK", d / ".lock"),
                            ):
            p = mock.patch.object(tasks_store, name, value)
            p.start()
            self.addCleanup(p.stop)
        (d / "suggestions.json").write_text(json.dumps({"date": date.today().isoformat(), "items": [
            {"id": f"{date.today()}-{i}", "title": f"Existing {i}", "why": "", "who": "", "say": "", "questions": [], "estimate": 15, "priority": "medium",
             "source": "", "task_id": ""} for i in range(1, 11)]}), encoding="utf-8")
        p = mock.patch.object(cardpass, "SUGGEST", cardpass._suggest)   # the real one
        p.start()
        self.addCleanup(p.stop)
        prop = self.propose([], [], [{"kind": "suggestion", "title": "Decide on the template download", "why": "", "who": "", "cites": [B]}])
        with mock.patch("builtins.print"):
            cardpass.apply("widget", prop["approval_sha"][:16])
        titles = [s["title"] for s in json.loads((d / "suggestions.json").read_text(encoding="utf-8"))["items"]]
        self.assertIn("Decide on the template download", titles)

class ReadSources(Base):
    """M9 (bug hunt 2026-12-29): a pass records the sources it read, so the next pass reaches older ones and never pays twice."""
    def test_a_pass_with_nothing_to_add_marks_its_sources_so_the_next_pass_reaches_older_ones(self):
        ids = [D + f"{n:04d}" for n in range(101, 108)]   # seven more linked sources: nine in all, six per pass
        for i in ids:
            (cards.DIGESTS / f"{i}.md").write_text(digest("widget", "## Summary\nNothing new for the card.\n"), encoding="utf-8", newline="\n")
        self.stub({"edits": []})
        first = cardpass.propose("widget", settings={})
        self.assertEqual(len(first["sources"]), cardpass.MAX_SOURCES)
        with mock.patch("builtins.print"):
            try:
                cardpass.apply("widget", first["approval_sha"][:16])
            except SystemExit:   # before the fix: "Nothing to apply", so the six read are never recorded
                pass
        self.stub({"edits": []})
        second = cardpass.propose("widget", settings={})
        self.assertFalse(set(second["sources"]) & set(first["sources"]))
        self.assertEqual(sorted(second["sources"]), sorted(first["left_for_next_pass"]))
        self.assertIn("nothing to add", first["status"])

    def test_a_failed_model_call_marks_nothing(self):
        def fail(prompt, role, model=None):
            raise SystemExit("The model did not answer: not signed in")
        onecall.CALL = fail
        prop = cardpass.propose("widget", settings={})
        self.assertEqual(prop.get("marked_read", []), [])
        self.assertNotIn("reviewed_documents", base64.b64decode(prop["proposed_b64"]).decode("utf-8"))

    def test_a_reply_with_no_json_marks_nothing(self):
        self.calls = []
        onecall.CALL = lambda prompt, role, model=None: ("I could not do this.", {"output": 3})
        prop = cardpass.propose("widget", settings={})
        self.assertEqual(prop.get("marked_read", []), [])


class Prompt(unittest.TestCase):
    def test_the_instructions_say_to_keep_the_earlier_source_when_a_claim_changes(self):   # M6, the prompt part (the check is cardpass_check's)
        text = " ".join(cardpass.INSTRUCTIONS.split())
        self.assertIn("keep the earlier claim's source id", text)
        self.assertIn("cite both", text)


if __name__ == "__main__":
    unittest.main()
