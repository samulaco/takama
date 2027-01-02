"""The journal every stored change goes through: one flushed line is one transaction, one writer at a time.

Tables are rebuilt from it at start. A damaged or cut-off line stops the start and is never dropped.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import threading
from contextlib import contextmanager
from pathlib import Path


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


# Fields every version 2 record carries, always empty.
UNUSED = {"operation": None, "fingerprint": hashlib.sha256(canonical(None)).hexdigest(), "result": None}


class CoordinationStore:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._mutex = threading.RLock()
        self._lock_file = (self.root / "writer.lock").open("a+b")
        try:
            if os.name == "nt":
                import msvcrt
                self._lock_file.seek(0)
                self._lock_file.write(b"0")
                self._lock_file.flush()
                self._lock_file.seek(0)
                msvcrt.locking(self._lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self._lock_file.close()
            raise ValueError("coordination journal already has a writer") from exc
        self.tables = {}
        self.sequence = 0
        self.failed = False
        self.path = self.root / "journal.jsonl"
        try:
            if self.path.exists():
                with self.path.open("rb") as stream:
                    for line_number, line in enumerate(stream, 1):
                        record = json.loads(line)
                        digest = record.pop("sha256")
                        if (not line.endswith(b"\n") or record["version"] != 2
                                or record["sequence"] != self.sequence + 1
                                or hashlib.sha256(canonical(record)).hexdigest() != digest):
                            raise ValueError(f"invalid coordination journal record {line_number}")
                        self._apply(record, own=True)
        except Exception as exc:
            self.close()
            raise ValueError("coordination journal needs recovery; original preserved") from exc

    def _apply(self, record, own=False):
        """Bring the tables up to a record. ``own``: nothing else holds its values, so they need no copy."""
        for table, changes in record["changes"].items():
            target = self.tables.setdefault(table, {})
            for key, value in changes.items():
                if value is None:
                    target.pop(key, None)
                else:
                    target[key] = value if own else copy.deepcopy(value)
        self.sequence = record["sequence"]

    @contextmanager
    def transaction(self):
        """Hold the journal's lock across a read and one ``commit``, so no other writer picks the same key."""
        with self._mutex:
            if self.failed or self._lock_file.closed:
                raise ValueError("coordination journal unavailable; dispatch held")
            yield

    def commit(self, changes):
        """Append one record. A failed append closes the journal."""
        with self._mutex:
            if self.failed or self._lock_file.closed:
                raise ValueError("coordination journal unavailable; dispatch held")
            record = {"version": 2, "sequence": self.sequence + 1, "changes": changes, **UNUSED}
            encoded = canonical({**record, "sha256": hashlib.sha256(canonical(record)).hexdigest()}) + b"\n"
            try:
                with self.path.open("ab") as stream:
                    stream.write(encoded)
                    stream.flush()
                    os.fsync(stream.fileno())
            except OSError:
                self.failed = True
                raise
            self._apply(record)

    def close(self):
        if getattr(self, "_lock_file", None) and not self._lock_file.closed:
            self._lock_file.close()

    def __del__(self):
        self.close()
