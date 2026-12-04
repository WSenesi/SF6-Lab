"""Manifest-based local deployment. Planning never writes into the game folder."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import uuid

from .dependencies import load_lock, safe_path, sha256

REQUIRED_LUA = {"reframework/autorun/sf6_lab.lua", *("reframework/autorun/sf6_lab/" + module + ".lua"
                                                     for module in ("core", "game", "native", "storage", "startup"))}
RUNTIME_LICENSE = "reframework/autorun/sf6_lab/SF6_TOOLS_LICENSE.txt"


def _owned_path(relative: str) -> bool:
    return relative in {"dinput8.dll", "reframework/autorun/sf6_lab.lua",
                        "reframework/data/sf6_lab/THIRD_PARTY_NOTICES.md", RUNTIME_LICENSE} or (
        relative.startswith("reframework/autorun/sf6_lab/") and relative.endswith(".lua"))


def _game_path(game_dir: Path) -> Path:
    game = Path(game_dir).absolute()
    executable = safe_path(game, "StreetFighter6.exe")
    if not executable.is_file():
        raise ValueError("Target must contain StreetFighter6.exe")
    return game.resolve()


def _ensure_not_running() -> None:
    if os.name != "nt":
        return
    try:
        result = subprocess.run(["tasklist", "/FI", "IMAGENAME eq StreetFighter6.exe", "/FO", "CSV", "/NH"],
                                capture_output=True, text=True, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.CalledProcessError) as error:
        detail = (getattr(error, "stderr", None) or getattr(error, "stdout", None) or str(error)).strip()
        raise RuntimeError("Cannot verify Street Fighter 6 is stopped; installation/rollback refused: " + detail) from error
    if '"streetfighter6.exe"' in result.stdout.lower():
        raise ValueError("Close Street Fighter 6 before installation or rollback")


def _state_dir(root: Path, game: Path) -> Path:
    key = hashlib.sha256(str(game).casefold().encode()).hexdigest()[:20]
    return safe_path(Path(root), ".local/deployments/" + key)


def _read_manifest(root: Path, game: Path) -> dict | None:
    path = safe_path(_state_dir(root, game), "manifest.json")
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != 1 or data.get("game_dir") != str(game):
        raise ValueError("Deployment manifest does not match the target")
    if data.get("state") not in {"prepared", "installed", "rolled_back"}:
        raise ValueError("Unknown deployment manifest state")
    seen = set()
    for entry in data["files"]:
        relative = entry["path"]
        safe_path(game, relative)
        if not _owned_path(relative) or relative.casefold() in seen:
            raise ValueError("Manifest contains an unowned or duplicate target")
        seen.add(relative.casefold())
    return data


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def _atomic_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_name(destination.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        shutil.copyfile(source, temp)
        os.replace(temp, destination)
    finally:
        if temp.exists():
            temp.unlink()


def plan(root: Path, game_dir: Path) -> dict:
    root = Path(root).absolute()
    game = _game_path(game_dir)
    lock = load_lock(root)
    dll = safe_path(root, ".deps/reframework/dinput8.dll")
    if not dll.is_file() or sha256(dll) != lock["reframework"]["dll_sha256"]:
        raise ValueError("Verified REFramework DLL missing; run deps fetch/verify first")
    sources = [(dll, "dinput8.dll")]
    mod = safe_path(root, "mod")
    for source in sorted(mod.rglob("*.lua")):
        relative = source.relative_to(mod).as_posix()
        source = safe_path(mod, relative)
        if not _owned_path(relative):
            raise ValueError("Runtime Lua files must belong to reframework/autorun/sf6_lab")
        sources.append((source, relative))
    missing = REQUIRED_LUA - {relative for _, relative in sources}
    if missing:
        raise ValueError("Runtime package is incomplete: " + ", ".join(sorted(missing)))
    license_path = safe_path(mod, RUNTIME_LICENSE)
    if not license_path.is_file():
        raise ValueError("Runtime SF6_Tools license missing")
    sources.append((license_path, RUNTIME_LICENSE))
    notices = safe_path(root, "THIRD_PARTY_NOTICES.md")
    if not notices.is_file():
        raise ValueError("Third-party notices missing")
    sources.append((notices, "reframework/data/sf6_lab/THIRD_PARTY_NOTICES.md"))
    entries = []
    for source, relative in sources:
        target = safe_path(game, relative)
        if target.exists() and not target.is_file():
            raise ValueError(f"Destination is not a regular file: {relative}")
        entries.append({"path": relative, "source": source.relative_to(root).as_posix(),
                        "installed_sha256": sha256(source),
                        "original_sha256": sha256(target) if target.exists() else None,
                        "action": "replace_with_backup" if target.exists() else "add"})
    directories = ["reframework/data/sf6_lab/" + name for name in ("responses", "traces", "backups")]
    for relative in directories:
        target = safe_path(game, relative)
        if target.exists() and not target.is_dir():
            raise ValueError(f"Result directory path is occupied by a file: {relative}")
    return {"schema": 1, "game_dir": str(game), "files": entries, "directories": directories,
            "rollback_retains_directories": True, "dry_run": True}


def install(root: Path, game_dir: Path) -> dict:
    _ensure_not_running()
    root = Path(root).absolute()
    planned = plan(root, game_dir)
    game = Path(planned["game_dir"])
    previous = _read_manifest(root, game)
    if previous and previous["state"] != "rolled_back":
        raise ValueError("An active deployment exists; rollback before installing another version")
    state = _state_dir(root, game)
    transaction = uuid.uuid4().hex
    manifest = {**planned, "dry_run": False, "transaction": transaction,
                "state": "prepared", "created_at": datetime.now(timezone.utc).isoformat()}
    for entry in manifest["files"]:
        if entry["original_sha256"] is not None:
            entry["backup"] = "backups/" + transaction + "/" + entry["path"]
            backup = safe_path(state, entry["backup"])
            _atomic_copy(safe_path(game, entry["path"]), backup)
            if sha256(backup) != entry["original_sha256"]:
                raise ValueError("Target changed while being backed up; no game files installed")
    manifest_path = safe_path(state, "manifest.json")
    _atomic_json(manifest_path, manifest)
    try:
        for relative in manifest["directories"]:
            safe_path(game, relative).mkdir(parents=True, exist_ok=True)
        for entry in manifest["files"]:
            destination = safe_path(game, entry["path"])
            before = sha256(destination) if destination.exists() else None
            if before != entry["original_sha256"]:
                raise ValueError("Target changed after planning")
            source = safe_path(root, entry["source"])
            if sha256(source) != entry["installed_sha256"]:
                raise ValueError("Source changed after planning")
            _atomic_copy(source, destination)
        manifest["state"] = "installed"
        _atomic_json(manifest_path, manifest)
    except Exception as failure:
        try:
            rollback(root, game)
        except Exception as restore_error:
            raise RuntimeError(f"Installation failed: {failure}; automatic rollback needs attention: {restore_error}") from failure
        raise RuntimeError(f"Installation failed and was rolled back: {failure}") from failure
    return {"state": "installed", "game_dir": str(game), "file_count": len(manifest["files"]),
            "manifest": str(manifest_path)}


def rollback(root: Path, game_dir: Path) -> dict:
    _ensure_not_running()
    game = _game_path(game_dir)
    root = Path(root).absolute()
    state = _state_dir(root, game)
    manifest = _read_manifest(root, game)
    if not manifest or manifest["state"] == "rolled_back":
        return {"state": "not_installed", "game_dir": str(game)}
    # Preflight all files before modifying any; interrupted installs can contain
    # either original or installed content. Anything else is a user edit.
    for entry in manifest["files"]:
        target = safe_path(game, entry["path"])
        current = sha256(target) if target.is_file() else None
        if target.exists() and not target.is_file():
            raise ValueError(f"Rollback conflict: {entry['path']}")
        if current not in (entry["installed_sha256"], entry["original_sha256"]):
            raise ValueError(f"Rollback refuses changed file: {entry['path']}")
        if entry["original_sha256"] is not None:
            backup = safe_path(state, entry["backup"])
            if not backup.is_file() or sha256(backup) != entry["original_sha256"]:
                raise ValueError(f"Backup missing or modified: {entry['path']}")
    for entry in reversed(manifest["files"]):
        target = safe_path(game, entry["path"])
        if entry["original_sha256"] is not None:
            _atomic_copy(safe_path(state, entry["backup"]), target)
        elif target.exists():
            target.unlink()
    manifest["state"] = "rolled_back"
    manifest["rolled_back_at"] = datetime.now(timezone.utc).isoformat()
    _atomic_json(safe_path(state, "manifest.json"), manifest)
    return {"state": "rolled_back", "game_dir": str(game), "file_count": len(manifest["files"])}


def status(root: Path, game_dir: Path) -> dict:
    game = _game_path(game_dir)
    manifest = _read_manifest(Path(root), game)
    if not manifest:
        return {"state": "not_installed", "game_dir": str(game)}
    files = []
    for entry in manifest["files"]:
        target = safe_path(game, entry["path"])
        actual = sha256(target) if target.is_file() else None
        expected = entry["original_sha256"] if manifest["state"] == "rolled_back" else entry["installed_sha256"]
        files.append({"path": entry["path"], "matches": actual == expected})
    return {"state": manifest["state"], "game_dir": str(game), "files": files}
