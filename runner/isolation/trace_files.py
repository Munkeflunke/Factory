"""Best-effort workspace observations. Never persist commands or tool output."""
import ctypes
import json
import os
import re
import shlex
import struct
from pathlib import Path

LIMIT = 128
EVENTS = {"access", "modify", "create", "remove", "cat_ok", "cat_failed"}


def safe_path(path):
    if not isinstance(path, str) or not re.fullmatch(r"[a-zA-Z0-9_./-]{1,160}", path):
        return False
    if any(not p or p.startswith(".") or len(p) > 60 for p in path.split("/")):
        return False
    return not re.search(r"(?i)secret|token|password|credential|private|api[_-]?key|"
                         r"(^|/)users/|(^|/)home/|\.pem$|\.key$|sk-|gh[pousr]_|github_pat_", path)


class Trace:
    def __init__(self):
        self.events = []
        self.gaps = False
        self.fd = None
        self.dirs = {}

    def add(self, kind, path):
        if not isinstance(kind, str) or kind not in EVENTS or not safe_path(path):
            self.gaps = True
        elif len(self.events) >= LIMIT:
            self.gaps = True
        elif [kind, path] not in self.events:
            self.events.append([kind, path])

    def watch(self):
        libc = ctypes.CDLL(None)
        self.fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if self.fd < 0:
            self.gaps = True
            return
        for directory, children, _ in os.walk(".", onerror=self._gap):
            children[:] = [p for p in children if not p.startswith(".")]
            if len(self.dirs) >= 512:
                self.gaps = True
                break
            wd = libc.inotify_add_watch(self.fd, os.fsencode(directory), 0x3C3)
            if wd < 0:
                self.gaps = True
            else:
                self.dirs[wd] = Path(directory)

    def _gap(self, error):
        self.gaps = True

    def drain(self):
        if self.fd is None or self.fd < 0:
            return
        try:
            while data := os.read(self.fd, 65536):
                offset = 0
                while offset < len(data):
                    wd, mask, _, size = struct.unpack_from("iIII", data, offset)
                    offset += 16
                    name = os.fsdecode(data[offset:offset+size].rstrip(b"\0"))
                    offset += size
                    if wd not in self.dirs or mask & 0xC000:
                        self.gaps = True
                        continue
                    if mask & 0x40000000:
                        if mask & 0x3C0:
                            self.gaps = True
                        continue
                    for bit, kind in ((1, "access"), (2, "modify"), (0x180, "create"), (0x240, "remove")):
                        if mask & bit:
                            self.add(kind, str(self.dirs[wd] / name))
        except BlockingIOError:
            pass
        finally:
            os.close(self.fd)

    def command(self, line):
        try:
            event = json.loads(line)
            item = event.get("item", {})
            if event.get("type") != "item.completed" or item.get("type") != "command_execution":
                return
            parts = shlex.split(item["command"])
            if len(parts) == 3 and parts[0] in ("/bin/sh", "/bin/bash", "/bin/zsh") and parts[1] in ("-c", "-lc"):
                parts = shlex.split(parts[2])
            if len(parts) == 2 and parts[0] == "cat" and type(item.get("exit_code")) is int:
                self.add("cat_ok" if item["exit_code"] == 0 else "cat_failed",
                         parts[1].removeprefix("/workspace/").removeprefix("./"))
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            self.gaps = True

    def record(self):
        return {"events": self.events, "gaps": self.gaps}


def unpack(output):
    """Validate the untrusted envelope again on the host."""
    trace = Trace()
    try:
        envelope = json.loads(output)
        final = envelope["final"]
        if not isinstance(final, str):
            raise ValueError
        trace.gaps = envelope.get("gaps") is not False
        for pair in envelope["events"]:
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError
            trace.add(*pair)
        return final, trace.record()
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return "", {"events": [], "gaps": True}
