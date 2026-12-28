"""IMP-111 step 7: a file the build reads that the incremental-build fingerprint does not cover is reported; fingerprinted, allowed and outside files are not."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import tempfile, unittest
from pathlib import Path

import inputscheck as ic


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def f(self, rel):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")
        return p

    def test_a_read_outside_the_fingerprint_and_the_allowed_list_is_reported(self):
        a, b = self.f("mantis/knowledge/a.md"), self.f("mantis/newplace/b.md")
        self.assertEqual(ic.undeclared([a, b], [a], self.root, {}), ["mantis/newplace/b.md"])

    def test_an_allowed_folder_a_cache_and_a_file_outside_the_repository_are_not(self):
        opened = [self.f("tools/webserver/x.py"), self.f("tools/__pycache__/x.pyc"), Path(tempfile.gettempdir()) / "elsewhere.txt"]
        self.assertEqual(ic.undeclared(opened, [], self.root, {"tools/webserver/": "server"}), [])

    def test_the_real_allowed_list_gives_a_reason_for_each_entry(self):
        self.assertTrue(all(reason.strip() for reason in ic.ALLOWED.values()))
        self.assertTrue(all(reason.strip() and fns for fns, reason in ic.ALLOWED_READERS.values()))

    # The inbox may be read only by the health report's hash (2026-12-27: the full run listed every waiting file as unfingerprinted).
    READERS = {"mantis/00_inbox/": ({"inbox_outcomes.py:_hash"}, "hash only")}

    def test_an_inbox_file_hashed_by_the_inbox_scan_is_not_reported(self):
        a = self.f("mantis/00_inbox/notes.html")
        self.assertEqual(ic.undeclared({a: {"inbox_outcomes.py:_hash"}}, [], self.root, {}, self.READERS), [])

    def test_an_inbox_file_read_by_anything_else_is_reported_with_its_reader(self):
        a = self.f("mantis/00_inbox/notes.html")
        self.assertEqual(ic.undeclared({a: {"inbox_outcomes.py:_hash", "library.py:rows"}}, [], self.root, {}, self.READERS),
                         ["mantis/00_inbox/notes.html (read by inbox_outcomes.py:_hash, library.py:rows)"])

    def test_an_inbox_read_with_no_known_reader_is_reported(self):
        a = self.f("mantis/00_inbox/notes.html")
        self.assertEqual(ic.undeclared([a], [], self.root, {}, self.READERS), ["mantis/00_inbox/notes.html"])

    def test_the_reader_is_the_nearest_function_in_tools(self):
        self.assertEqual(ic._reader(sys._getframe()), "test_inputscheck.py:test_the_reader_is_the_nearest_function_in_tools")

    def test_each_named_reader_exists(self):
        import importlib
        for fns, _ in ic.ALLOWED_READERS.values():
            for fn in fns:
                mod, name = fn.split(":")
                self.assertTrue(callable(getattr(importlib.import_module(mod[:-3]), name, None)), fn)

    def test_the_inbox_scan_opens_waiting_files_through_its_hash(self):
        """inbox_outcomes.refresh over a disposable inbox opens each waiting file once, from _hash, so the entry above covers it.
        This spies on builtins.open only; the full traced build (python tools/inputscheck.py) is what catches a read by any other route."""
        import inbox_outcomes as io
        from unittest import mock
        inbox = self.root / "mantis" / "00_inbox"
        self.f("mantis/00_inbox/a.html"); self.f("mantis/00_inbox/b.csv")
        seen, real = [], open

        def spy(path, *a, **k):
            if str(path).startswith(str(inbox)):
                seen.append(ic._reader(sys._getframe(1)))
            return real(path, *a, **k)
        with mock.patch.object(io, "INBOX", inbox), mock.patch.object(io, "CONFIG", self.root / "mantis" / "config" / "inbox.json"), \
                mock.patch("builtins.open", spy):
            io.refresh(write=False)
        self.assertEqual(sorted(set(seen)), ["inbox_outcomes.py:_hash"])
        self.assertEqual(len(seen), 2)


if __name__ == "__main__":
    unittest.main()
