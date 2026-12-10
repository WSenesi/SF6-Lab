"""Atomic file mailbox with explicit timeout semantics and a short publisher lock."""
from __future__ import annotations

from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import time
import uuid

from .protocol import TERMINAL, command_id, validate_command


class OutcomeUnknown(TimeoutError):
    """The command's execution cannot be confirmed; never implicitly retry it."""

    def __init__(self, identifier: str, detail: str):
        self.identifier = identifier
        super().__init__(f"Outcome unknown for {identifier}: {detail}; do not automatically retry")


def atomic_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, ensure_ascii=False, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        # A successful replace already consumes the temporary file.
        temporary.unlink(missing_ok=True)
        raise


def read_json(path: Path):
    with path.open(encoding="utf-8-sig") as stream:
        return json.load(stream)


def read_pending_response(bridge, identifier, deadline, now=time.monotonic, sleep=time.sleep):
    """Read one published ID, allowing five rereads after access is denied."""
    started = now()
    for attempt in range(1, 7):
        try:
            return bridge.response(identifier)
        except PermissionError as exc:
            remaining = deadline - now()
            if attempt < 6 and remaining > 0.05:
                sleep(0.05)
                if now() < deadline:
                    continue
            detail = (f"receipt read denied: attempts={attempt}, elapsed={now() - started:.3f}s, "
                      f"errno={exc.errno}, winerror={getattr(exc, 'winerror', None)}: {exc}")
            raise OutcomeUnknown(identifier, detail) from exc
        except (OSError, ValueError) as exc:
            raise OutcomeUnknown(identifier, f"{type(exc).__name__}: {exc}") from exc


class Bridge:
    def __init__(self, directory: Path):
        self.directory = directory.resolve()

    def response(self, identifier):
        command_id(identifier)
        path = self.directory / "responses" / (identifier + ".json")
        if not path.exists():
            return None
        # Lua may be mid-write. Only complete, correctly addressed responses count.
        try:
            result = read_json(path)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        if (not isinstance(result, dict) or result.get("schema") != 1
                or result.get("id") != identifier
                or not isinstance(result.get("status"), str)
                or result.get("status") not in TERMINAL | {"accepted", "running"}):
            raise ValueError(f"Malformed response for {identifier}")
        return result

    @contextmanager
    def _publisher_lock(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        lock = self.directory / "controller.lock"
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError as exc:
            raise RuntimeError("Another publisher owns controller.lock; if it crashed, inspect before removing the lock") from exc
        try:
            os.write(fd, str(os.getpid()).encode("ascii"))
            yield
        finally:
            os.close(fd)
            lock.unlink(missing_ok=True)

    def submit(self, command):
        validate_command(command)
        published = False
        try:
            with self._publisher_lock():
                if (self.directory / "responses" / (command["id"] + ".json")).exists():
                    raise ValueError("Command ID already has a response; use result instead of resubmitting")
                mailbox = self.directory / "command.json"
                if mailbox.exists():
                    previous = read_json(mailbox)
                    previous_id = command_id(previous.get("id"))
                    response = self.response(previous_id)
                    if response is None:
                        raise RuntimeError(f"Unacknowledged command {previous_id}; do not overwrite an unknown outcome")
                    if previous_id == command["id"]:
                        raise ValueError("Command ID already published")
                atomic_json(mailbox, command)
                published = True
        except (OSError, ValueError, RuntimeError) as exc:
            if published:
                raise OutcomeUnknown(command["id"], f"{type(exc).__name__}: {exc}") from exc
            raise
        return {"schema": 1, "id": command["id"], "status": "submitted"}

    def wait(self, identifier, timeout=10.0):
        command_id(identifier)
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be positive")
        deadline = time.monotonic() + timeout
        while True:
            response = read_pending_response(self, identifier, deadline)
            if response and response["status"] in TERMINAL:
                return response
            if time.monotonic() >= deadline:
                raise OutcomeUnknown(identifier, "response deadline elapsed; inspect result/status")
            time.sleep(min(0.05, max(0, deadline - time.monotonic())))
