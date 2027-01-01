"""The local register: what this computer has made. Add only.

register.jsonl holds one event a line: a birth, a name, a "same as", or a
note that one of those was sent to a board. device.json holds the device id, tag and count.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import pathlib

from . import ids

NAME_FORM = "bonjour-name/1"
SAME_FORM = "bonjour-same/1"


class RegisterError(ValueError):
    pass


class Register:
    def __init__(self, root):
        self.root = pathlib.Path(root).expanduser()
        self.log = self.root / "register.jsonl"
        self.device_file = self.root / "device.json"

    @contextlib.contextmanager
    def _locked(self):
        self.root.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.root / "register.lock",
                     os.O_WRONLY | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def _events(self) -> list:
        if not self.log.exists():
            return []
        # A last line without its newline was never finished, or reported.
        lines = self.log.read_bytes().split(b"\n")[:-1]
        try:
            return [json.loads(line) for line in lines]
        except ValueError as exc:
            raise RegisterError(f"{self.log} is damaged: {exc}") from exc

    def _append(self, event: dict) -> None:
        fd = os.open(self.log, os.O_RDWR | os.O_CREAT, 0o600)
        with os.fdopen(fd, "r+b") as f:
            data = f.read()
            f.truncate(data.rfind(b"\n") + 1)
            f.seek(0, os.SEEK_END)
            f.write(json.dumps(event, ensure_ascii=False).encode() + b"\n")
            f.flush()
            os.fsync(f.fileno())

    def _take_count(self) -> dict:
        """The next count, saved before it is used. Call while locked."""
        if self.device_file.exists():
            try:
                device = json.loads(self.device_file.read_text())
                device = {"device": device["device"], "tag": device["tag"],
                          "count": int(device["count"])}
            except (ValueError, KeyError, TypeError) as exc:
                raise RegisterError(
                    f"{self.device_file} is damaged; restore it, or remove "
                    "it to start as a new device") from exc
        else:
            device = ids.new_device()
        device["count"] += 1
        temporary = self.device_file.with_suffix(".tmp")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(device, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, self.device_file)
        return device

    def new(self, kind, name="", *, now) -> dict:
        kind, name = ids.clean_kind(kind), ids.clean_name(name)
        with self._locked():
            device = self._take_count()
            record = ids.birth(kind, name, device["device"], device["count"],
                               now)
            thing_id = ids.id_of(record)
            self._append({"t": "birth", "key": thing_id,
                          "number": ids.number(device["tag"], device["count"]),
                          "birth": record})
        return self.find(thing_id)[0]

    def name(self, ref, name, *, now) -> dict:
        name = ids.clean_name(name)
        if not name:
            raise RegisterError("give a name")
        matches = self.find(ref)
        if len(matches) != 1:
            raise RegisterError(
                f"{len(matches)} matches for {ref!r}; use the number or code")
        with self._locked():
            device = self._take_count()
            record = {"form": NAME_FORM, "of": matches[0]["id"], "name": name,
                      "device": device["device"], "count": device["count"],
                      "at": int(now)}
            self._append({"t": "name", "key": ids.id_of(record),
                          "record": record})
        return self.find(matches[0]["id"])[0]

    def same(self, keep, other, *, now) -> dict:
        """Say two entries are one thing; `keep` is the one used from now."""
        found = []
        for ref in (keep, other):
            matches = self.find(ref)
            if len(matches) != 1:
                raise RegisterError(f"{len(matches)} matches for {ref!r}; "
                                    "use the number or code")
            found.append(matches[0])
        keep, other = found
        if keep["id"] == other["id"]:
            raise RegisterError("these are already one")
        if keep["kind"] != other["kind"]:
            raise RegisterError(f"a {keep['kind']} and a {other['kind']} "
                                "are not one thing")
        with self._locked():
            device = self._take_count()
            record = {"form": SAME_FORM, "of": other["id"], "into": keep["id"],
                      "device": device["device"], "count": device["count"],
                      "at": int(now)}
            self._append({"t": "same", "key": ids.id_of(record),
                          "record": record})
        return self.find(keep["id"])[0]

    def _read(self):
        """(every entry as made, a function giving the id now used for one)."""
        things, into = {}, {}
        for event in self._events():
            if event["t"] == "birth":
                things[event["key"]] = {
                    "id": event["key"], "code": ids.code_of(event["key"]),
                    "number": event["number"], "kind": event["birth"]["kind"],
                    "name": event["birth"]["name"]}
            elif event["t"] == "name":
                things[event["record"]["of"]]["name"] = event["record"]["name"]
            elif event["t"] == "same":
                into[event["record"]["of"]] = event["record"]["into"]

        def kept(thing_id):
            seen = set()
            while thing_id in into and thing_id not in seen:
                seen.add(thing_id)
                thing_id = into[thing_id]
            return thing_id

        return things, kept

    def _gather(self, wanted) -> list:
        """The kept entry for each entry wanted, once each, in the order made."""
        things, kept = self._read()
        ids_kept = {kept(i) for i, t in things.items() if wanted(t)}
        return [{**t, "also": [o["code"] for j, o in things.items()
                               if j != i and kept(j) == i]}
                for i, t in things.items() if i in ids_kept]

    def all(self) -> list:
        return self._gather(lambda t: True)

    def find(self, ref: str) -> list:
        """Every thing the reference could mean."""
        ref = ref.strip()
        if not ref:
            return []
        code = ids.parse_code(ref)
        folded = ids.clean_name(ref).casefold()
        return self._gather(
            lambda t: t["id"] == ref or t["code"] == code
            or t["number"].casefold() == ref.casefold()
            or t["name"].casefold() == folded)

    def unsent(self, board: str) -> list:
        events = self._events()
        sent = {e["of"] for e in events
                if e["t"] == "sent" and e["board"] == board}
        return [e for e in events
                if e["t"] != "sent" and e["key"] not in sent]

    def mark_sent(self, key: str, board: str, act: str) -> None:
        with self._locked():
            self._append({"t": "sent", "of": key, "board": board, "act": act})

    def holds_act(self, act: str, board: str) -> bool:
        return any(e["t"] == "sent" and e["act"] == act
                   and e["board"] == board for e in self._events())

    def act_of(self, key: str, board: str) -> str | None:
        """The board's digest for a sent record, for later records to cite."""
        for e in self._events():
            if e["t"] == "sent" and e["of"] == key and e["board"] == board:
                return e["act"]
        return None
