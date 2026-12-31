"""Minimal Discord Rich Presence over the local IPC socket.

Shows "Using Onyx" (and what it is doing) on your Discord profile. Entirely
optional: it needs a Discord application *client id* (configure it under
``[discord] client_id`` in onyx.toml) and a running Discord client. If either
is missing, it disables itself silently.

Only the standard library is used. The wire format is Discord's IPC framing:
little-endian ``uint32 opcode``, ``uint32 length``, then a JSON payload.
"""

from __future__ import annotations

import json
import os
import struct
import sys
import time
import uuid
from pathlib import Path

OP_HANDSHAKE = 0
OP_FRAME = 1
OP_CLOSE = 2


def encode_frame(op: int, payload: dict) -> bytes:
    data = json.dumps(payload).encode("utf-8")
    return struct.pack("<II", op, len(data)) + data


def decode_frame(buf: bytes) -> tuple[int, dict]:
    op, length = struct.unpack("<II", buf[:8])
    payload = json.loads(buf[8:8 + length].decode("utf-8")) if length else {}
    return op, payload


def _ipc_candidates() -> list[str]:
    if sys.platform.startswith("win"):
        return [rf"\\?\pipe\discord-ipc-{i}" for i in range(10)]
    base = (os.environ.get("XDG_RUNTIME_DIR") or os.environ.get("TMPDIR") or "/tmp").rstrip("/")
    paths = []
    for sub in ("", "app/com.discordapp.Discord/", "snap.discord/"):
        for i in range(10):
            paths.append(f"{base}/{sub}discord-ipc-{i}")
    return paths


class DiscordRPC:
    def __init__(self, client_id: str):
        self.client_id = str(client_id)
        self._conn = None
        self._start = time.time()

    @property
    def connected(self) -> bool:
        return self._conn is not None

    def connect(self) -> bool:
        if not self.client_id:
            return False
        for path in _ipc_candidates():
            conn = self._open(path)
            if conn is None:
                continue
            self._conn = conn
            try:
                self._send(OP_HANDSHAKE, {"v": 1, "client_id": self.client_id})
                return True
            except Exception:
                self.close()
        return False

    def _open(self, path: str):
        try:
            if sys.platform.startswith("win"):
                if not Path(path).exists():
                    return None
                return open(path, "r+b", buffering=0)
            import socket
            if not Path(path).exists():
                return None
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(path)
            return s
        except Exception:
            return None

    def _send(self, op: int, payload: dict) -> None:
        frame = encode_frame(op, payload)
        if hasattr(self._conn, "write"):
            self._conn.write(frame)
            if hasattr(self._conn, "flush"):
                self._conn.flush()
        else:
            self._conn.sendall(frame)

    def set_activity(self, details: str = "", state: str = "") -> bool:
        if not self.connected:
            return False
        activity = {"timestamps": {"start": int(self._start)}}
        if details:
            activity["details"] = details[:128]
        if state:
            activity["state"] = state[:128]
        payload = {
            "cmd": "SET_ACTIVITY",
            "args": {"pid": os.getpid(), "activity": activity},
            "nonce": uuid.uuid4().hex,
        }
        try:
            self._send(OP_FRAME, payload)
            return True
        except Exception:
            self.close()
            return False

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
        self._conn = None
