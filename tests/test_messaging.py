"""Message envelopes: what may be sent, by whom, and what a decoded one must still hold."""
import unittest

from core import messaging

A, B = "agt_alpha001", "agt_beta0001"


class EnvelopeTests(unittest.TestCase):
    def test_round_trip_and_new_chain(self):
        item = messaging.envelope("message", B, A, body="hello")
        self.assertEqual(item["cause"], item["id"])
        self.assertEqual(messaging.decode(messaging.encode(item)), item)

    def test_host_notices_are_host_only_with_bounded_summary(self):
        with self.assertRaises(ValueError):
            messaging.envelope("result", B, A, task="tsk_0000001")
        with self.assertRaises(ValueError):
            messaging.envelope("result", B, "host", body="x" * 2001)
        item = messaging.envelope("result", B, "host", body="Managed result r1", task="0f3a9c2e", revision=2)
        self.assertEqual(item["task"], "0f3a9c2e")

    def test_reply_threads(self):
        first = messaging.envelope("message", B, A, body="q")
        reply = messaging.envelope("message", A, B, body="a", reply_to=first["id"], thread=first["thread"])
        self.assertEqual((reply["reply_to"], reply["thread"]), (first["id"], first["id"]))
        with self.assertRaises(ValueError):
            messaging.validate({**reply, "reply_to": "not-an-event"})

    def test_lease_warning_roundtrips_and_cannot_be_forged_by_an_agent(self):
        item = messaging.envelope('lease-warning', B, 'host', body='Permission expires soon.', grant='grant-1234')
        self.assertEqual(item, messaging.decode(messaging.encode(item)))
        with self.assertRaises(ValueError):
            messaging.envelope('lease-warning', B, A, grant='grant-1234')

    def test_peer_messages_need_agent_sender_and_bounded_text(self):
        for bad in (dict(sender="host", body="x"), dict(sender=A, body=""), dict(sender=A, body="x" * 16001)):
            with self.assertRaises(ValueError):
                messaging.envelope("message", B, bad["sender"], body=bad["body"])

    def test_rejects_unknown_fields_identities_and_kinds(self):
        good = messaging.envelope("message", B, A, body="hi")
        for patch in ({"grant_all": True}, {"to": "../other"}, {"kind": "exec"}, {"hop": -1},
                      {"task": "tsk bad"}, {"kind": "result"}, {"v": 2}):
            with self.assertRaises(ValueError):
                messaging.validate({**good, **patch})

    def test_subject_uses_only_validated_tokens(self):
        self.assertEqual(messaging.subject("ins_abcdef12", A), "takama.ins_abcdef12.inbox." + A)
        with self.assertRaises(ValueError):
            messaging.subject("ins_abcdef12", "agt_x.>")


if __name__ == "__main__":
    unittest.main()
