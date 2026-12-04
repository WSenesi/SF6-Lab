import hashlib
import io
import json
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runner"))
from sf6lab import dependencies as deps


class DownloadResponse(io.BytesIO):
    url = "https://release-assets.githubusercontent.com/example"


class DependencyTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def archive(self, entries):
        path = self.root / "archive.zip"
        with zipfile.ZipFile(path, "w") as output:
            for name, content in entries:
                output.writestr(name, content)
        return path

    def test_safe_path_rejects_windows_and_parent_escapes(self):
        for name in ("../escape", "/absolute", "C:/absolute", "a\\b", "a//b", "a/./b",
                     "a/../b", "a.", "a ", "file:stream", "CON.txt", "aux", "a/NUL", "a?b"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                deps.safe_path(self.root, name)
        self.assertEqual(deps.safe_path(self.root, "safe/hello.lua"), self.root / "safe/hello.lua")

    def test_safe_path_rejects_reparse_root_ancestor_and_child_without_is_junction(self):
        original_lstat = deps.os.lstat
        for junction in (self.root, self.root.parent, self.root / "nested"):
            def lstat_with_junction(path, *args, **kwargs):
                if Path(path) == junction:
                    return SimpleNamespace(st_mode=stat.S_IFDIR | 0o755,
                                           st_file_attributes=getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
                return original_lstat(path, *args, **kwargs)

            with self.subTest(junction=junction), patch.object(deps.os, "lstat", side_effect=lstat_with_junction):
                with self.assertRaisesRegex(ValueError, "Linked path"):
                    deps.safe_path(self.root, "nested/file.lua")

    def test_archive_validates_skipped_entries_before_writing(self):
        path = self.archive([("dinput8.dll", b"dll"), ("../escape.lua", b"bad")])
        destination = self.root / "unpacked"
        with self.assertRaises(ValueError):
            deps.extract_zip(path, destination, only="dinput8.dll")
        self.assertFalse(destination.exists())
        self.assertFalse((self.root / "escape.lua").exists())

    def test_archive_rejects_symlinks(self):
        link = zipfile.ZipInfo("danger")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        path = self.archive([(link, "../target")])
        with self.assertRaisesRegex(ValueError, "symlinks"):
            deps.extract_zip(path, self.root / "unpacked")

    def test_archive_rejects_case_alias_and_unexpected_root(self):
        path = self.archive([("root/a.lua", b"one"), ("root/A.lua", b"two")])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            deps.extract_zip(path, self.root / "unpacked", strip_prefix="root")
        self.assertFalse((self.root / "unpacked").exists())
        with self.assertRaisesRegex(ValueError, "unexpected root"):
            deps.extract_zip(path, self.root / "unpacked", strip_prefix="different")

    def test_archive_selects_binary_and_strips_source_root(self):
        path = self.archive([("dinput8.dll", b"dll"), ("other.dll", b"other")])
        self.assertEqual(deps.extract_zip(path, self.root / "binary", only="dinput8.dll"), ["dinput8.dll"])
        self.assertEqual((self.root / "binary/dinput8.dll").read_bytes(), b"dll")
        self.assertFalse((self.root / "binary/other.dll").exists())
        path = self.archive([("source/", b""), ("source/src/code.lua", b"return 1")])
        self.assertEqual(deps.extract_zip(path, self.root / "source", strip_prefix="source"), ["src/code.lua"])
        self.assertEqual((self.root / "source/src/code.lua").read_bytes(), b"return 1")

    def test_failed_download_keeps_existing_cache_and_removes_partial(self):
        destination = self.root / "cached.zip"
        destination.write_bytes(b"previous")
        with patch.object(deps.urllib.request, "urlopen", return_value=DownloadResponse(b"modified")):
            with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
                deps._download("https://github.com/example", destination, "0" * 64)
        self.assertEqual(destination.read_bytes(), b"previous")
        self.assertFalse(destination.with_suffix(".zip.partial").exists())

    def test_verified_download_replaces_cache(self):
        destination = self.root / "cached.zip"
        content = b"pinned artifact"
        with patch.object(deps.urllib.request, "urlopen", return_value=DownloadResponse(content)):
            deps._download("https://github.com/example", destination, hashlib.sha256(content).hexdigest())
        self.assertEqual(destination.read_bytes(), content)

    def test_verify_detects_modified_archive_and_dll(self):
        cache = self.root / ".deps/downloads/artifact.zip"
        cache.parent.mkdir(parents=True)
        cache.write_bytes(b"archive")
        dll = self.root / ".deps/reframework/dinput8.dll"
        dll.parent.mkdir()
        dll.write_bytes(b"dll")
        lock = {"schema": 1, "reframework": {"dll_sha256": deps.sha256(dll)}, "downloads": [
            {"name": "example", "file": "artifact.zip", "url": "https://github.com/example",
             "sha256": deps.sha256(cache)}]}
        (self.root / "dependency-lock.json").write_text(json.dumps(lock), encoding="utf-8")
        self.assertTrue(deps.verify_dependencies(self.root)["verified"])
        cache.write_bytes(b"modified")
        self.assertFalse(deps.verify_dependencies(self.root)["verified"])
        dll.write_bytes(b"modified")
        self.assertFalse(deps.verify_dependencies(self.root)["items"][-1]["verified"])


if __name__ == "__main__":
    unittest.main()
