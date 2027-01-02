"""Unread summary counts use message provenance, without sockets or user state."""
import unittest
from types import SimpleNamespace
from server import owner_api


class UnreadSummary(unittest.TestCase):
    def test_room_and_main_count_only_incoming_messages_for_robin(self):
        entries = [dict(id=str(i), thread="main", seq=i, at="2026-12-14T01:00:00Z", text="test", **e)
                   for i, e in enumerate([
                       {"from": "robin"}, {"from": "takama"},
                       {"from": "worker", "to": ["other"]},
                       {"from": "worker", "to": ["robin"]}, {"from": "worker"}], 1)]
        record = {"id": "main", "world": "desk", "title": "Main", "room": "work", "participants": ["robin", "worker"]}
        studio = SimpleNamespace(
            desk_thread=lambda: "main", book=SimpleNamespace(entries=lambda _: entries),
            store=SimpleNamespace(tables={"thread_entries": {e["id"]: e for e in entries}}),
            rooms=lambda: [record])
        self.assertEqual(owner_api.desk_last(studio)["incoming_count"], 2)
        self.assertEqual(owner_api.rooms_list(studio)[0]["incoming_count"], 2)
        self.assertEqual(owner_api.rooms_list(studio)[0]["last_seq"], 5)
