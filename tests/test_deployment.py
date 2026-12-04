import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
from sf6lab import deployment as deploy
from sf6lab.dependencies import sha256


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        base = Path(self.temporary.name)
        self.root, self.game = base / "lab", base / "fake-game"
        self.root.mkdir()
        self.game.mkdir()
        (self.game / "StreetFighter6.exe").write_bytes(b"not an executable")
        self.dll = self.root / ".deps/reframework/dinput8.dll"
        self.dll.parent.mkdir(parents=True)
        self.dll.write_bytes(b"pinned fake dll")
        (self.root / "dependency-lock.json").write_text(json.dumps({
            "schema": 1, "downloads": [], "reframework": {"dll_sha256": sha256(self.dll)}}), encoding="utf-8")
        autorun = self.root / "mod/reframework/autorun"
        (autorun / "sf6_lab").mkdir(parents=True)
        (autorun / "sf6_lab.lua").write_text("return require('sf6_lab.core')", encoding="utf-8")
        (autorun / "sf6_lab/core.lua").write_text("return {}", encoding="utf-8")
        (autorun / "sf6_lab/game.lua").write_text("return {}", encoding="utf-8")
        (autorun / "sf6_lab/native.lua").write_text("return {}", encoding="utf-8")
        (autorun / "sf6_lab/storage.lua").write_text("return {}", encoding="utf-8")
        (autorun / "sf6_lab/startup.lua").write_text("return {}", encoding="utf-8")
        (autorun / "sf6_lab/SF6_TOOLS_LICENSE.txt").write_text("Test MIT notice", encoding="utf-8")
        (self.root / "THIRD_PARTY_NOTICES.md").write_text("Test license", encoding="utf-8")
        self.real_process_check = deploy._ensure_not_running
        self.process_check = patch.object(deploy, "_ensure_not_running")
        self.process_check.start()
        self.addCleanup(self.process_check.stop)

    def snapshot(self):
        return {path.relative_to(self.game).as_posix(): path.read_bytes()
                for path in self.game.rglob("*") if path.is_file()}

    def test_plan_is_read_only_and_deploys_only_owned_files(self):
        before = self.snapshot()
        result = deploy.plan(self.root, self.game)
        self.assertTrue(result["dry_run"])
        self.assertEqual(len(result["files"]), 9)
        self.assertEqual(before, self.snapshot())
        self.assertFalse((self.root / ".local").exists())
        self.assertEqual(result["directories"], ["reframework/data/sf6_lab/" + name
                                               for name in ("responses", "traces", "backups")])
        self.assertEqual({entry["path"] for entry in result["files"]}, {
            "dinput8.dll", "reframework/autorun/sf6_lab.lua", "reframework/autorun/sf6_lab/core.lua",
            "reframework/autorun/sf6_lab/game.lua", "reframework/autorun/sf6_lab/storage.lua",
            "reframework/autorun/sf6_lab/native.lua", "reframework/autorun/sf6_lab/startup.lua",
            "reframework/autorun/sf6_lab/SF6_TOOLS_LICENSE.txt",
            "reframework/data/sf6_lab/THIRD_PARTY_NOTICES.md"})

    def test_install_preserves_original_and_rollback_restores_exact_bytes(self):
        (self.game / "dinput8.dll").write_bytes(b"previous mod loader")
        (self.game / "other-mod.lua").write_bytes(b"unrelated")
        before = self.snapshot()
        installed = deploy.install(self.root, self.game)
        self.assertEqual(installed["state"], "installed")
        self.assertEqual((self.game / "dinput8.dll").read_bytes(), self.dll.read_bytes())
        self.assertTrue(all(item["matches"] for item in deploy.status(self.root, self.game)["files"]))
        manifest_path = Path(installed["manifest"])
        manifest = json.loads(manifest_path.read_text())
        backup = manifest_path.parent / manifest["files"][0]["backup"]
        self.assertEqual(backup.read_bytes(), b"previous mod loader")
        self.assertEqual(deploy.rollback(self.root, self.game)["state"], "rolled_back")
        self.assertEqual(before, self.snapshot())
        self.assertTrue(backup.exists())
        self.assertTrue((self.game / "reframework/data/sf6_lab/traces").is_dir())
        self.assertTrue(all(item["matches"] for item in deploy.status(self.root, self.game)["files"]))

    def test_active_install_cannot_be_overwritten(self):
        deploy.install(self.root, self.game)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "active deployment"):
            deploy.install(self.root, self.game)
        self.assertEqual(before, self.snapshot())

    def test_rollback_conflict_changes_nothing(self):
        deploy.install(self.root, self.game)
        (self.game / "reframework/autorun/sf6_lab.lua").write_bytes(b"user edit")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "refuses changed"):
            deploy.rollback(self.root, self.game)
        self.assertEqual(before, self.snapshot())
        self.assertFalse(all(item["matches"] for item in deploy.status(self.root, self.game)["files"]))

    def test_corrupted_backup_prevents_all_rollback_writes(self):
        (self.game / "dinput8.dll").write_bytes(b"original")
        result = deploy.install(self.root, self.game)
        manifest_path = Path(result["manifest"])
        manifest = json.loads(manifest_path.read_text())
        (manifest_path.parent / manifest["files"][0]["backup"]).write_bytes(b"corrupt")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Backup missing or modified"):
            deploy.rollback(self.root, self.game)
        self.assertEqual(before, self.snapshot())

    def test_partial_install_restores_original_and_removes_added_files(self):
        (self.game / "dinput8.dll").write_bytes(b"original")
        before = self.snapshot()
        copy = deploy._atomic_copy
        failed = False

        def interrupted_copy(source, destination):
            nonlocal failed
            if destination.is_relative_to(self.game) and destination.name == "core.lua" and not failed:
                failed = True
                raise OSError("simulated disk failure")
            return copy(source, destination)

        with patch.object(deploy, "_atomic_copy", side_effect=interrupted_copy):
            with self.assertRaisesRegex(RuntimeError, "was rolled back"):
                deploy.install(self.root, self.game)
        self.assertTrue(failed)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(deploy.status(self.root, self.game)["state"], "rolled_back")

    def test_missing_executable_or_invalid_dll_is_rejected(self):
        (self.game / "StreetFighter6.exe").unlink()
        with self.assertRaisesRegex(ValueError, "StreetFighter6.exe"):
            deploy.plan(self.root, self.game)
        (self.game / "StreetFighter6.exe").write_bytes(b"fake")
        self.dll.write_bytes(b"wrong binary")
        with self.assertRaisesRegex(ValueError, "Verified REFramework"):
            deploy.plan(self.root, self.game)
        self.assertFalse((self.root / ".local").exists())

    def test_running_game_rejects_mutations_before_writes(self):
        before = self.snapshot()
        with patch.object(deploy, "_ensure_not_running", side_effect=ValueError("Close Street Fighter 6")):
            with self.assertRaisesRegex(ValueError, "Close Street Fighter"):
                deploy.install(self.root, self.game)
            with self.assertRaisesRegex(ValueError, "Close Street Fighter"):
                deploy.rollback(self.root, self.game)
        self.assertEqual(before, self.snapshot())

    @unittest.skipUnless(sys.platform == "win32", "Windows tasklist error handling")
    def test_process_inspection_failure_refuses_install_and_rollback_before_writes(self):
        before = self.snapshot()
        errors = (subprocess.CalledProcessError(1, ["tasklist"], stderr="Access is denied."),
                  PermissionError("tasklist executable inaccessible"))
        for failure in errors:
            with self.subTest(error=type(failure).__name__), \
                    patch.object(deploy, "_ensure_not_running", side_effect=self.real_process_check), \
                    patch.object(deploy.subprocess, "run", side_effect=failure):
                for action in (deploy.install, deploy.rollback):
                    with self.assertRaisesRegex(RuntimeError, "Cannot verify Street Fighter 6 is stopped") as raised:
                        action(self.root, self.game)
                    self.assertIs(raised.exception.__cause__, failure)
            self.assertEqual(before, self.snapshot())
            self.assertFalse((self.root / ".local").exists())

    def test_result_directory_conflict_is_rejected_before_install(self):
        path = self.game / "reframework/data/sf6_lab/traces"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"user file")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "directory path is occupied"):
            deploy.install(self.root, self.game)
        self.assertEqual(before, self.snapshot())
        self.assertFalse((self.root / ".local").exists())

    def test_unowned_lua_is_never_deployed(self):
        (self.root / "mod/reframework/autorun/upstream_suite.lua").write_text("bad")
        with self.assertRaisesRegex(ValueError, "must belong"):
            deploy.plan(self.root, self.game)

    def test_incomplete_runtime_cannot_be_deployed(self):
        (self.root / "mod/reframework/autorun/sf6_lab.lua").unlink()
        with self.assertRaisesRegex(ValueError, "Runtime package is incomplete"):
            deploy.plan(self.root, self.game)
        self.assertFalse((self.root / ".local").exists())

    def test_manifest_cannot_claim_unowned_game_file(self):
        result = deploy.install(self.root, self.game)
        manifest_path = Path(result["manifest"])
        manifest = json.loads(manifest_path.read_text())
        manifest["files"][0]["path"] = "StreetFighter6.exe"
        manifest_path.write_text(json.dumps(manifest))
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "unowned"):
            deploy.rollback(self.root, self.game)
        self.assertEqual(before, self.snapshot())


if __name__ == "__main__":
    unittest.main()
