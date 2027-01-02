"""Measures how TAKAMA's own bookkeeping slows as a studio grows. No agents, no network.

    python3 tools/measure_scale.py [messages ...] [--json]

In a throwaway studio it times posting one more message, reading one conversation and reopening the store.
"""
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import threads  # noqa: E402
from core.coordination_store import CoordinationStore  # noqa: E402

CONVERSATIONS = 20
BODY = "A message of ordinary length, about one line of a conversation between two agents and the owner. " * 2


def timed(action, times):
    out = []
    for _ in range(times):
        start = time.perf_counter()
        action()
        out.append((time.perf_counter() - start) * 1000)
    return statistics.median(out)


def measure(sizes, say=lambda line: None):
    """One row per size: {messages, post_ms, read_ms, restart_ms, journal_mb}."""
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        store = CoordinationStore(root / "store")
        book = threads.ThreadBook(store, names={"a": "designer", "b": "writer"})
        ids = [book.open("w%d" % n, root / "home" / ("Project %d" % n), "room", ["a", "b", "robin"])["id"]
               for n in range(CONVERSATIONS)]
        posted = 0
        for size in sorted(sizes):
            while posted < size:
                book.post(ids[posted % CONVERSATIONS], "a", BODY)
                posted += 1
            post = timed(lambda: book.post(ids[0], "a", BODY), 30)
            posted += 30
            read = timed(lambda: book.read(ids[0], reader="b"), 10)
            journal = (root / "store" / "journal.jsonl").stat().st_size
            store.close()
            start = time.perf_counter()
            store = CoordinationStore(root / "store")
            reopen = (time.perf_counter() - start) * 1000
            book.store = store
            row = {"messages": posted, "post_ms": round(post, 2), "read_ms": round(read, 2),
                   "restart_ms": round(reopen), "journal_mb": round(journal / 1e6, 1)}
            rows.append(row)
            say("%8d messages   post %7.2f ms   read one conversation %7.2f ms   restart %6d ms   journal %6.1f MB"
                % (row["messages"], row["post_ms"], row["read_ms"], row["restart_ms"], row["journal_mb"]))
        store.close()
    return rows


if __name__ == "__main__":
    sizes = [int(a) for a in sys.argv[1:] if a.isdigit()] or [1000, 5000, 20000]
    if "--json" in sys.argv:
        print(json.dumps(measure(sizes), indent=2))
    else:
        measure(sizes, print)
