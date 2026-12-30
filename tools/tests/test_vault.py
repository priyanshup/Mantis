"""The source vault (tools/vault.py): copies, dedupes, keeps every version, detects damage, restores, reports coverage.
A temporary repository and a temporary vault stand in for the real ones; nothing real is read or written."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import tempfile, unittest
from pathlib import Path
from unittest import mock

import backup
import vault


def put(root, rel, data):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return p


class VaultCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        self.vault = Path(self.tmp.name) / "vault"
        self.a = "mantis/01_sources/DOC-A/2026-10-11.pdf"
        self.b = "mantis/01_sources/DOC-B/2026-10-11.md"
        self.t = "mantis/03_archive/sources/DOC-C/2026-07-02-text.md"
        put(self.root, self.a, b"%PDF original one")
        put(self.root, self.b, "second source")
        put(self.root, self.t, "page-marked text <!-- page 1 -->")
        put(self.root, "mantis/02_digests/DOC-A.md", "a digest, not a source")

    def add(self):
        return vault.add(self.root, self.vault)

    def status(self):
        return vault.status(self.root, self.vault)


class Adding(VaultCase):
    def test_every_source_is_copied_and_digests_are_not(self):
        r = self.add()
        self.assertEqual(r["new_objects"], 3)
        self.assertEqual(r["paths"], 3)
        self.assertEqual(vault.verify(self.vault)["objects_checked"], 3)

    def test_a_second_run_copies_nothing(self):
        self.add()
        r = self.add()
        self.assertEqual((r["new_objects"], r["new_versions_recorded"]), (0, 0))

    def test_identical_content_in_two_places_is_stored_once(self):
        put(self.root, "mantis/01_sources/DOC-D/copy.md", "second source")
        r = self.add()
        self.assertEqual(r["paths"], 4)
        self.assertEqual(r["new_objects"], 3)

    def test_a_changed_file_keeps_its_old_version(self):
        self.add()
        put(self.root, self.b, "second source, edited")
        r = self.add()
        self.assertEqual(r["new_versions_recorded"], 1)
        old = vault.restore(self.b, Path(self.tmp.name) / "out", self.vault, version=0)
        self.assertEqual(old.read_text(encoding="utf-8"), "second source")
        new = vault.restore(self.b, Path(self.tmp.name) / "out2", self.vault)
        self.assertEqual(new.read_text(encoding="utf-8"), "second source, edited")

    def test_a_copy_that_does_not_match_is_never_kept(self):
        def bad_copy(src, dst, *a, **k):
            Path(dst).write_bytes(b"corrupted in transit")
        with mock.patch.object(vault.shutil, "copyfile", bad_copy):
            r = self.add()
        self.assertEqual(len(r["bad_copy"]), 3)
        self.assertEqual(r["new_objects"], 0)
        self.assertEqual(self.status()["two_copies"], 0)

    def test_a_file_open_in_another_program_is_reported_not_skipped_silently(self):
        real = vault.sha256
        locked = self.root / self.a

        def fake(path):
            if Path(path) == locked:
                raise PermissionError("locked")
            return real(path)
        with mock.patch.object(vault, "sha256", fake):
            r = self.add()
        self.assertEqual(r["unreadable"], [self.a])
        self.assertEqual(r["new_objects"], 2)


class Verifying(VaultCase):
    def test_a_clean_vault_verifies(self):
        self.add()
        r = vault.verify(self.vault)
        self.assertEqual((r["corrupt"], r["missing_objects"]), ([], []))

    def test_a_damaged_object_is_found(self):
        self.add()
        digest = vault.load_manifest(self.vault)["items"][self.b][-1]["sha256"]
        vault.obj_path(digest, self.vault).write_bytes(b"damaged")
        r = vault.verify(self.vault)
        self.assertEqual(r["corrupt"], [digest])

    def test_a_missing_object_is_found(self):
        self.add()
        digest = vault.load_manifest(self.vault)["items"][self.a][-1]["sha256"]
        vault.obj_path(digest, self.vault).unlink()
        self.assertEqual(len(vault.verify(self.vault)["missing_objects"]), 1)


class Restoring(VaultCase):
    def test_a_restored_file_matches_its_hash(self):
        self.add()
        out = vault.restore(self.a, Path(self.tmp.name) / "out", self.vault)
        self.assertEqual(vault.sha256(out), vault.sha256(self.root / self.a))
        self.assertTrue(str(out).replace("\\", "/").endswith(self.a))

    def test_a_damaged_object_is_not_restored_as_if_it_were_fine(self):
        self.add()
        digest = vault.load_manifest(self.vault)["items"][self.b][-1]["sha256"]
        vault.obj_path(digest, self.vault).write_bytes(b"damaged")
        with self.assertRaises(OSError):
            vault.restore(self.b, Path(self.tmp.name) / "out", self.vault)
        self.assertFalse((Path(self.tmp.name) / "out" / self.b).exists())

    def test_an_unknown_path_is_refused(self):
        self.add()
        with self.assertRaises(KeyError):
            vault.restore("mantis/01_sources/nope.md", Path(self.tmp.name) / "out", self.vault)


class Coverage(VaultCase):
    def test_before_adding_nothing_has_two_copies(self):
        s = self.status()
        self.assertEqual((s["on_disk"], s["two_copies"]), (3, 0))
        self.assertEqual(len(s["uncovered"]), 3)

    def test_after_adding_everything_has_two_copies(self):
        self.add()
        s = self.status()
        self.assertEqual((s["on_disk"], s["two_copies"], s["uncovered"]), (3, 3, []))

    def test_a_new_source_is_uncovered_until_added(self):
        self.add()
        put(self.root, "mantis/01_sources/DOC-E/new.md", "new")
        self.assertEqual(self.status()["uncovered"], ["mantis/01_sources/DOC-E/new.md"])

    def test_a_changed_file_is_reported_as_changed(self):
        self.add()
        put(self.root, self.b, "changed")
        self.assertEqual(self.status()["changed_since_vaulted"], [self.b])

    def test_a_file_removed_from_the_working_folder_is_still_kept(self):
        self.add()
        (self.root / self.a).unlink()
        s = self.status()
        self.assertEqual(s["kept_after_removal_from_working_tree"], [self.a])
        out = vault.restore(self.a, Path(self.tmp.name) / "out", self.vault)
        self.assertEqual(out.read_bytes(), b"%PDF original one")

    def test_text_only_originals_are_named(self):
        self.add()
        self.assertEqual(self.status()["text_only_originals"], [self.t])

    def test_a_text_file_whose_original_still_exists_is_not_text_only(self):
        put(self.root, "mantis/03_archive/sources/DOC-D/2026-10-09-text.md", "text")
        put(self.root, "mantis/01_sources/DOC-D/2026-10-09.doc", b"binary original")
        self.add()
        self.assertEqual(self.status()["text_only_originals"], [self.t])

    def test_the_report_always_states_the_residual_risk(self):
        self.assertIn("one laptop", self.status()["residual_risk"])


class Drilling(VaultCase):
    """The whole-system restore drill: unpack the newest backup, check every digest's source through the vault."""

    def setUp(self):
        super().setUp()
        self.backups = Path(self.tmp.name) / "backups"
        for target, value in (("ROOT", self.root), ("M", self.root / "mantis"), ("DIR", self.backups)):
            p = mock.patch.object(backup, target, value)
            p.start()
            self.addCleanup(p.stop)
        for rel in ("mantis/tasks/tasks.json", "mantis/growth/growth.json", "mantis/config/settings.json",
                    "mantis/knowledge/features/x.md", "mantis/outputs/page.md"):
            put(self.root, rel, "{}")
        put(self.root, "mantis/02_digests/DOC-A.md", "---\nsource_file: 01_sources/DOC-A/2026-10-11.pdf\n---\nbody")
        put(self.root, "mantis/02_digests/DOC-B.md", "---\nsource_file: 01_sources/DOC-B/2026-10-11.md\n---\nbody")

    def drill(self):
        self.add()
        backup.make("2026-11-20")
        return vault.drill(self.root, self.vault)

    def test_a_copy_that_left_a_file_out_fails_the_drill(self):
        """L31: the drill passed a zip that named a held file in BACKUP-SKIPPED.txt."""
        put(self.root, "mantis/02_digests/DOC-A.md", f"---\nsource_file: {self.a.replace('mantis/', '', 1)}\n---\nbody")
        put(self.root, "mantis/02_digests/DOC-B.md", f"---\nsource_file: {self.b.replace('mantis/', '', 1)}\n---\nbody")
        put(self.root, "mantis/tasks/followups.json", "{}")   # the tasks folder is still in the copy: only the one file is missing
        real = backup._read

        def held(p):
            if p.name == "tasks.json":
                raise PermissionError(32, "held")
            return real(p)
        with mock.patch.object(backup, "_read", held):
            r = self.drill()
        self.assertFalse(r["passed"])
        self.assertEqual(r.get("left_out"), ["mantis/tasks/tasks.json"])

    def test_a_good_system_passes(self):
        put(self.root, "mantis/02_digests/DOC-A.md", f"---\nsource_file: {self.a.replace('mantis/', '', 1)}\n---\nbody")
        put(self.root, "mantis/02_digests/DOC-B.md", f"---\nsource_file: {self.b.replace('mantis/', '', 1)}\n---\nbody")
        r = self.drill()
        self.assertEqual((r["digests_with_a_source"], r["resolved_exactly"], r["unresolved"]), (2, 2, []))
        self.assertTrue(r["passed"])
        self.assertTrue((self.vault / "last-drill.json").exists())

    def test_a_stale_pointer_is_resolved_through_the_archive_and_named(self):
        put(self.root, "mantis/02_digests/DOC-A.md", f"---\nsource_file: {self.a.replace('mantis/', '', 1)}\n---\nbody")
        put(self.root, "mantis/02_digests/DOC-B.md", f"---\nsource_file: {self.b.replace('mantis/', '', 1)}\n---\nbody")
        put(self.root, "mantis/03_archive/DOC-C-v1.md", "---\nsource_file: 01_sources/DOC-C/2026-07-02-text.md\n---\nbody")
        r = self.drill()
        self.assertEqual(len(r["resolved_through_the_archive"]), 1)
        self.assertIn("DOC-C-v1.md", r["resolved_through_the_archive"][0])
        self.assertEqual(r["unresolved"], [])
        self.assertTrue(r["passed"])

    def test_a_digest_that_names_a_source_nobody_holds_fails_the_drill(self):
        put(self.root, "mantis/02_digests/DOC-A.md", "---\nsource_file: 01_sources/NOPE/gone.pdf\n---\nbody")
        r = self.drill()
        self.assertEqual(len(r["unresolved"]), 1)
        self.assertFalse(r["passed"])

    def test_a_missing_vault_object_fails_the_drill(self):
        put(self.root, "mantis/02_digests/DOC-A.md", f"---\nsource_file: {self.b.replace('mantis/', '', 1)}\n---\nbody")
        put(self.root, "mantis/02_digests/DOC-B.md", f"---\nsource_file: {self.b.replace('mantis/', '', 1)}\n---\nbody")
        self.add()
        digest = vault.load_manifest(self.vault)["items"][self.b][-1]["sha256"]
        vault.obj_path(digest, self.vault).unlink()
        backup.make("2026-11-20")
        r = vault.drill(self.root, self.vault)
        self.assertFalse(r["passed"])
        self.assertTrue(any("vault object missing" in u for u in r["unresolved"]))

    def test_without_a_backup_the_drill_refuses(self):
        with self.assertRaises(ValueError):
            vault.drill(self.root, self.vault)

    def test_the_temp_unpacking_is_removed(self):
        # The drill unpacks into a temp folder. Look in a private temp folder, not the shared one: another test run or a real drill
        # going on at the same time would otherwise show up as a leftover (the failure seen when the guard ran two runs at once).
        import os
        with tempfile.TemporaryDirectory() as private, mock.patch.object(tempfile, "tempdir", private):
            put(self.root, "mantis/02_digests/DOC-A.md", f"---\nsource_file: {self.a.replace('mantis/', '', 1)}\n---\nbody")
            put(self.root, "mantis/02_digests/DOC-B.md", f"---\nsource_file: {self.b.replace('mantis/', '', 1)}\n---\nbody")
            self.drill()
            self.assertEqual(os.listdir(private), [])


class Isolation(unittest.TestCase):
    def test_the_vault_is_outside_onedrive_and_outside_the_backup_folder(self):
        self.assertNotIn("OneDrive", str(vault.VAULT))
        self.assertNotEqual(vault.VAULT, backup.DIR)
        self.assertNotIn(backup.DIR, vault.VAULT.parents)
        self.assertNotIn(vault.VAULT, backup.DIR.parents)

    def test_housekeeping_only_trims_the_backup_folder(self):
        src = (Path(vault.ROOT) / "tools" / "maintain.py").read_text(encoding="utf-8")
        self.assertNotIn("vault", src.replace("prune_source_snapshots", ""))


if __name__ == "__main__":
    unittest.main()
