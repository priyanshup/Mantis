"""Recovery, not only writing (tools/backup.py, tools/vault.py; 2026-12-27 review): a copy made while another program holds a file, a restore
that stops partway, two restores in a row, a restore of one pull-state file, and the vault's saves while Health reads it. Every file lives in a
temporary folder; real Windows file locks where the failure depends on them."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json
import os
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import backup
import buildlock
import vault
from atlassian import atl_updates
from tests.test_backup import BackupCase, put
from tests.test_backup_pull_state import PullStateCase


def _hold_bytes(path, start, length):
    """Lock a byte range of path the way another program can on Windows: reads of it fail with PermissionError. Returns the release function."""
    import msvcrt
    fd = os.open(path, os.O_RDWR | getattr(os, "O_BINARY", 0))
    os.lseek(fd, start, os.SEEK_SET)
    msvcrt.locking(fd, msvcrt.LK_NBLCK, length)

    def release():
        os.lseek(fd, start, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, length)
        os.close(fd)
    return release


@unittest.skipUnless(os.name == "nt", "byte-range locks as Windows programs take them")
class AFileHeldWhileTheCopyIsMade(BackupCase):
    """Before: z.write streamed the file, failed partway and left a short entry whose CRC still checked; the copy said nothing."""
    def setUp(self):
        super().setUp()
        self.held = put(self.root, "mantis/knowledge/features/held.md", "a" * 100_000)
        self.release = _hold_bytes(self.held, 50_000, 1000)
        self.addCleanup(lambda: self.release and self.release())

    def test_it_is_left_out_whole_named_in_the_zip_and_shown_on_health(self):
        final, _ = backup.make("2026-12-27")
        with zipfile.ZipFile(final) as z:
            self.assertIsNone(z.testzip())
            self.assertNotIn("mantis/knowledge/features/held.md", z.namelist(), "never stored cut short")
            self.assertEqual(z.read(backup.SKIPPED).decode().splitlines(), ["mantis/knowledge/features/held.md"])
            self.assertEqual(z.read("mantis/tasks/tasks.json"), b'{"tasks": ["a"]}', "the other files are whole")
        self.assertIn("left out 1 file(s)", backup.problem())
        self.assertIn("held.md", backup.problem())

    def test_the_next_copy_after_it_is_let_go_holds_it_whole_and_health_clears(self):
        backup.make("2026-12-27")
        self.release(); self.release = None
        final, _ = backup.make("2026-12-27")
        with zipfile.ZipFile(final) as z:
            self.assertEqual(len(z.read("mantis/knowledge/features/held.md")), 100_000)
            self.assertNotIn(backup.SKIPPED, z.namelist())
        self.assertNotIn("left out", backup.problem())
        self.held.write_text("damaged", encoding="utf-8")
        backup.restore("mantis/knowledge/features/held.md")
        self.assertEqual(len(self.held.read_bytes()), 100_000, "and it restores whole")


class AnUnreadableNewestZip(BackupCase):
    def test_health_says_the_newest_copy_cannot_be_opened(self):
        self.dir.mkdir(parents=True)
        (self.dir / "mantis-2026-12-27.zip").write_bytes(b"not a zip")
        self.assertIn("cannot be opened", backup.problem())


class RestoringOneFile(BackupCase):
    def test_two_restores_in_a_row_keep_what_the_file_held_before_the_first(self):
        tasks = self.root / "mantis/tasks/tasks.json"
        backup.make("2026-12-26")
        tasks.write_text("today's work", encoding="utf-8")
        backup.restore("mantis/tasks/tasks.json")
        backup.restore("mantis/tasks/tasks.json")   # a second restore (another date, or by mistake)
        kept = [p.read_text(encoding="utf-8") for p in tasks.parent.glob("tasks.json*.before-restore")]
        self.assertIn("today's work", kept, "before: the second restore overwrote the only copy of it")
        self.assertEqual(tasks.read_text(encoding="utf-8"), '{"tasks": ["a"]}')

    def test_a_restore_that_cannot_replace_the_file_leaves_it_whole_and_no_temporary_file(self):
        tasks = self.root / "mantis/tasks/tasks.json"
        backup.make("2026-12-26")
        tasks.write_text("today's work", encoding="utf-8")
        with mock.patch.object(backup, "_replace", side_effect=PermissionError("held")):
            with self.assertRaises(PermissionError):
                backup.restore("mantis/tasks/tasks.json")
        self.assertEqual(tasks.read_text(encoding="utf-8"), "today's work")
        self.assertEqual([p.name for p in tasks.parent.glob("*.tmp")], [])
        with mock.patch.object(backup, "_replace", side_effect=PermissionError("held")):
            self.assertEqual(backup.main(["restore", "mantis/tasks/tasks.json"]), 1, "the command says so instead of a traceback")


class RestoringOnePullStateFile(PullStateCase):
    def test_an_index_inventory_or_skip_record_alone_is_refused_and_named_with_the_set_command(self):
        (self.mirror / "inventory.json").write_text("{}", encoding="utf-8")
        (self.mirror / "skip-undo.json").write_text("{}", encoding="utf-8")
        backup.make("2026-12-26")
        for rel in ("mantis/mirror/jira/index.json", "mantis/mirror/inventory.json", "skip-undo.json"):
            before = {p: p.read_bytes() for p in self.mirror.rglob("*.json")}
            with self.assertRaises(ValueError) as e:
                backup.restore(rel)
            self.assertIn("restore mantis/mirror/state.json", str(e.exception))
            self.assertEqual({p: p.read_bytes() for p in self.mirror.rglob("*.json")}, before, "nothing was written")

    def test_the_atlassian_settings_wait_for_a_pull_holding_its_state(self):
        backup.make("2026-12-26")
        lock = buildlock.Lock(self.mirror / "state.lock"); lock.acquire(wait_seconds=5)
        try:
            t = threading.Thread(target=backup.restore, args=("mantis/config/atlassian.json",)); t.start(); t.join(0.5)
            self.assertTrue(t.is_alive(), "the settings, with the checkpoints record_runs writes, are not replaced mid-save")
        finally:
            lock.release()
        t.join(10)
        self.assertFalse(t.is_alive())


class ARestoreThatStopsPartway(PullStateCase):
    """Before: the waiting list went back first. Stopped at the next file, the old list sat beside the live index and checkpoints, and every
    change since the copy was neither waiting nor fetched again. Now the list goes back after them."""
    def setUp(self):
        super().setUp()
        backup.make("2026-12-26")        # the copy: CUD-0 waiting, indexed, checkpoint t0
        for i in (1, 2, 3):
            self.step(i)                 # later changes: waiting, indexed, checkpoint t3
        self.real = backup._replace

    def fail_at(self, name):
        def replace(src, dst):
            if Path(dst).name == name and str(src).endswith(".restore.tmp"):
                raise PermissionError(f"{name} is held")
            return self.real(src, dst)
        return mock.patch.object(backup, "_replace", side_effect=replace)

    def assert_nothing_lost(self):
        """Each later change is still waiting, or the checkpoint is before it and the index lacks it, so the next fetch queues it again."""
        pending = set(atl_updates.load_state()["pending"]["jira"])
        index = set(json.loads((self.mirror / "jira" / "index.json").read_text(encoding="utf-8")))
        cp = int(json.loads(self.cfg.read_text(encoding="utf-8"))["filters"][0]["last_run"][1:])
        for i in range(4):
            key = f"CUD-{i}"
            self.assertTrue(key in pending or (i > cp and key not in index), f"{key} would be lost: pending {pending}, index {index}, checkpoint t{cp}")

    def test_stopped_at_any_file_no_later_change_is_lost_and_the_message_names_what_was_put_back(self):
        for name in ("index.json", "state.json", "skip-undo.json"):
            with self.subTest(stopped_at=name):
                if name == "skip-undo.json":
                    (self.mirror / "skip-undo.json").write_text("{}", encoding="utf-8")   # live record, set aside by the restore
                    real_put = backup._put
                    def put_fail(target, data, real_put=real_put):
                        if target.name == "skip-undo.json":
                            raise PermissionError("skip-undo.json is held")
                        return real_put(target, data)
                    ctx = mock.patch.object(backup, "_put", side_effect=put_fail)
                else:
                    ctx = self.fail_at(name)
                with ctx, self.assertRaises(backup.RestoreStopped) as e:
                    backup.restore_pull_state()
                self.assertIn("Put back so far", str(e.exception))
                self.assert_nothing_lost()

    def test_running_it_again_finishes_it_and_the_list_before_the_first_try_is_kept(self):
        original = (self.mirror / "state.json").read_bytes()
        with self.fail_at("state.json"), self.assertRaises(backup.RestoreStopped):
            backup.restore_pull_state()
        backup.restore_pull_state()
        self.assertEqual(set(atl_updates.load_state()["pending"]["jira"]), {"CUD-0"})
        self.assertEqual(set(json.loads((self.mirror / "jira" / "index.json").read_text(encoding="utf-8"))), {"CUD-0"})
        self.assertEqual(json.loads(self.cfg.read_text(encoding="utf-8"))["filters"][0]["last_run"], "t0")
        kept = [p.read_bytes() for p in self.mirror.glob("state.json*.before-restore")]
        self.assertIn(original, kept)

    def test_the_command_reports_it_without_a_traceback(self):
        with self.fail_at("state.json"), mock.patch("builtins.print") as out:
            self.assertEqual(backup.main(["restore", "mantis/mirror/state.json"]), 1)
        self.assertIn("stopped", " ".join(map(str, out.call_args[0])))


class TheVaultWhileHealthReadsIt(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root, self.vault = Path(self.tmp.name) / "repo", Path(self.tmp.name) / "vault"
        self.src = put(self.root, "mantis/01_sources/DOC-A/2026-12-01.md", "first")
        vault.add(self.root, self.vault)

    def test_its_list_is_saved_while_a_reader_holds_it(self):
        """Before: os.replace was refused (WinError 5) while Health's problem() had MANIFEST.json open, and the add failed."""
        m = vault.manifest_path(self.vault)
        f = open(m, "rb")
        threading.Timer(0.5, f.close).start()
        put(self.root, "mantis/01_sources/DOC-B/2026-12-02.md", "second")
        r = vault.add(self.root, self.vault)
        self.assertEqual(r["new_objects"], 1)
        self.assertIn("mantis/01_sources/DOC-B/2026-12-02.md", vault.load_manifest(self.vault)["items"])

    def test_a_restore_over_a_version_the_vault_lacks_vaults_it_first(self):
        """Before: the edit was overwritten and existed nowhere. Now it is the newest version of its path, and the restored one follows it."""
        rel = "mantis/01_sources/DOC-A/2026-12-01.md"
        self.src.write_text("edited, not yet in the vault", encoding="utf-8")
        with mock.patch.object(vault, "ROOT", self.root):
            vault.restore(rel, self.root, self.vault, version=0)
        self.assertEqual(self.src.read_text(encoding="utf-8"), "first")
        history = vault.load_manifest(self.vault)["items"][rel]
        self.assertEqual(len(history), 2)
        self.assertEqual(vault.obj_path(history[-1]["sha256"], self.vault).read_text(encoding="utf-8"), "edited, not yet in the vault")
        vault.add(self.root, self.vault)
        self.assertEqual(vault.status(self.root, self.vault)["changed_since_vaulted"], [], "the next add records the restored version again")

    def test_outside_this_repository_a_file_the_vault_lacks_is_never_replaced(self):
        self.src.write_text("edited, not yet in the vault", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            vault.restore("mantis/01_sources/DOC-A/2026-12-01.md", self.root, self.vault)   # vault.ROOT is the real repository here
        self.assertEqual(self.src.read_text(encoding="utf-8"), "edited, not yet in the vault")


class TheWatcherKeepsWatching(unittest.TestCase):
    def test_an_unexpected_backup_error_does_not_escape(self):
        from webserver import watching
        with mock.patch.object(backup, "due", return_value=True), mock.patch.object(backup, "make", side_effect=RuntimeError("boom")), \
                mock.patch("builtins.print") as out:
            watching.backup_if_due()   # before: only ImportError, OSError and ValueError were caught, and this ended the watcher thread
        self.assertIn("boom", " ".join(map(str, out.call_args[0])))


if __name__ == "__main__":
    unittest.main()
