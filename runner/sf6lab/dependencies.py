"""Pinned third-party downloads. Nothing downloaded here is executed."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import urllib.parse
import urllib.request
import zipfile


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_link_or_reparse(path: Path) -> bool:
    """lstat detects Windows junctions on Python 3.11 as well as newer releases."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    reparse_point = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & reparse_point)


def safe_path(root: Path, relative: str) -> Path:
    """Reject traversal, Windows special paths, and links in every component."""
    pure = PurePosixPath(relative)
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
    if (not relative or "\\" in relative or ":" in relative or pure.is_absolute()
            or any(p.split(".")[0].upper() in reserved for p in pure.parts)
            or any(ord(c) < 32 or c in '<>"|?*' for c in relative)
            or any(p in ("", ".", "..") or p.endswith((" ", ".")) for p in relative.split("/"))):
        raise ValueError(f"Unsafe relative path: {relative!r}")
    root = Path(root).absolute()
    # resolve() alone silently follows a junction; inspect each existing component.
    for parent in (root, *root.parents):
        if _is_link_or_reparse(parent):
            raise ValueError(f"Linked path is not allowed: {parent}")
    target = root
    for component in pure.parts:
        target /= component
        if _is_link_or_reparse(target):
            raise ValueError(f"Linked path is not allowed: {target}")
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError("Path escapes its root")
    return target


def load_lock(root: Path) -> dict:
    data = json.loads((Path(root) / "dependency-lock.json").read_text(encoding="utf-8"))
    if data.get("schema") != 1:
        raise ValueError("Unsupported dependency lock schema")
    for item in data["downloads"]:
        if len(item["sha256"]) != 64 or any(c not in "0123456789abcdef" for c in item["sha256"]):
            raise ValueError("Invalid locked digest")
        parsed = urllib.parse.urlsplit(item["url"])
        if parsed.scheme != "https" or parsed.hostname not in {
            "github.com", "codeload.github.com", "raw.githubusercontent.com"
        }:
            raise ValueError("Dependency URL must use an official HTTPS GitHub host")
        safe_path(Path(root) / ".deps" / "downloads", item["file"])
    return data


def _download(url: str, destination: Path, expected: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_suffix(destination.suffix + ".partial")
    request = urllib.request.Request(url, headers={"User-Agent": "SF6-Lab/0.1"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response, temp.open("wb") as output:
            if urllib.parse.urlsplit(response.url).scheme != "https":
                raise ValueError("Insecure download redirect")
            total = 0
            while chunk := response.read(1024 * 1024):
                total += len(chunk)
                if total > 512 * 1024 * 1024:
                    raise ValueError("Dependency exceeds 512 MiB download limit")
                output.write(chunk)
        if sha256(temp) != expected:
            raise ValueError(f"SHA256 mismatch for {destination.name}")
        os.replace(temp, destination)
    finally:
        if temp.exists():
            temp.unlink()


def extract_zip(archive: Path, destination: Path, *, strip_prefix: str = "", only: str | None = None) -> list[str]:
    """Extract regular files after validating the entire archive, including skipped entries."""
    entries = []
    total = 0
    with zipfile.ZipFile(archive) as source:
        seen = set()
        for info in source.infolist():
            name = info.filename.rstrip("/")
            safe_path(destination, name)
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ValueError("Archive symlinks are not allowed")
            total += info.file_size
            if total > 1024 * 1024 * 1024:
                raise ValueError("Archive exceeds 1 GiB expanded limit")
            if info.is_dir():
                continue
            if strip_prefix:
                if not name.startswith(strip_prefix + "/"):
                    raise ValueError("Archive has an unexpected root")
                name = name[len(strip_prefix) + 1:]
            if only and name != only:
                continue
            target = safe_path(destination, name)
            if name.casefold() in seen:
                raise ValueError("Duplicate archive path")
            seen.add(name.casefold())
            entries.append((info, target, name))
        if only and not entries:
            raise ValueError(f"Archive does not contain {only}")
        for info, target, _ in entries:
            target.parent.mkdir(parents=True, exist_ok=True)
            with source.open(info) as reader, target.open("wb") as output:
                shutil.copyfileobj(reader, output)
    return [name for _, _, name in entries]


def verify_dependencies(root: Path) -> dict:
    root = Path(root)
    lock = load_lock(root)
    result = []
    for item in lock["downloads"]:
        path = safe_path(root / ".deps" / "downloads", item["file"])
        result.append({"name": item["name"], "available": path.is_file(),
                       "verified": path.is_file() and sha256(path) == item["sha256"]})
    dll = safe_path(root / ".deps", "reframework/dinput8.dll")
    expected_dll = lock["reframework"]["dll_sha256"]
    result.append({"name": "extracted REFramework DLL", "available": dll.is_file(),
                   "verified": dll.is_file() and sha256(dll) == expected_dll})
    return {"verified": all(item["verified"] for item in result), "items": result}


def fetch_dependencies(root: Path) -> dict:
    root = Path(root)
    lock = load_lock(root)
    for item in lock["downloads"]:
        path = safe_path(root / ".deps" / "downloads", item["file"])
        if not path.is_file() or sha256(path) != item["sha256"]:
            _download(item["url"], path, item["sha256"])
    extract_zip(root / ".deps/downloads/reframework.zip", root / ".deps/reframework", only="dinput8.dll")
    extract_zip(root / ".deps/downloads/sf6-tools.zip", root / ".deps/sf6_tools",
                strip_prefix="SF6_Tools-" + lock["sf6_tools"]["commit"])
    shutil.copyfile(root / ".deps/downloads/reframework-LICENSE", safe_path(root / ".deps", "reframework/LICENSE"))
    result = verify_dependencies(root)
    if not result["verified"]:
        raise ValueError("Extracted dependency verification failed")
    return result
