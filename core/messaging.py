"""Message envelopes for the NATS inboxes: one envelope is one delivery to one agent.

Peer kinds carry the sender's text. Host kinds carry ids and at most a short line the host wrote: never an agent's
text, a permission or a credential. Nothing in an envelope grants authority.
"""
from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timezone

SCHEMA = 1
PEER_KINDS = {"message", "report"}
HOST_KINDS = {"task-assigned", "task-revised", "result", "exception", "answer", "authorization", "assignment",
              "permission", "lease-warning"}
KINDS = PEER_KINDS | HOST_KINDS
REF_FIELDS = ("run", "grant", "task", "result", "approval", "assignment")
REF = re.compile(r"^[A-Za-z0-9_:.-]{4,160}$")
MAX_HOST_BODY = 2000
TOKEN = re.compile(r"^[a-z]{3}_[A-Za-z0-9_-]{4,64}$")
MAX_BODY = 16000
MAX_ENVELOPE = 64 * 1024


class Backpressure(Exception):
    """The inbox stream is full; the publish was rejected, not dropped."""


class TransportDown(Exception):
    """The broker is unavailable; nothing was published."""


def new_id(prefix):
    return prefix + "_" + secrets.token_urlsafe(12)


def valid_token(value, prefix=None):
    return (isinstance(value, str) and TOKEN.match(value) is not None
            and (prefix is None or value.startswith(prefix + "_")))


def subject(install, agent_id):
    if not valid_token(install, "ins") or not valid_token(agent_id, "agt"):
        raise ValueError("invalid inbox identity")
    return "takama." + install + ".inbox." + agent_id


def envelope(kind, to, sender, *, body=None, cause=None, hop=0, event_id=None, revision=None,
             reply_to=None, thread=None, **refs):
    """Build and validate one envelope. ``cause`` defaults to the event itself (a new chain)."""
    event_id = event_id or new_id("evt")
    item = {"v": SCHEMA, "id": event_id, "kind": kind, "to": to, "from": sender,
            "at": datetime.now(timezone.utc).isoformat(), "cause": cause or event_id, "hop": hop}
    if body is not None:
        item["body"] = body
    if revision is not None:
        item["revision"] = revision
    if reply_to is not None:
        item["reply_to"] = reply_to
    item["thread"] = thread or item["id"]
    item.update({k: v for k, v in refs.items() if v is not None})
    return validate(item)


def validate(item):
    if not isinstance(item, dict) or item.get("v") != SCHEMA:
        raise ValueError("unsupported envelope schema")
    if item.get("kind") not in KINDS:
        raise ValueError("unknown envelope kind")
    if not valid_token(item.get("id"), "evt") or not valid_token(item.get("cause"), "evt"):
        raise ValueError("invalid event identity")
    if not valid_token(item.get("to"), "agt"):
        raise ValueError("invalid recipient")
    if item.get("from") != "host" and not valid_token(item.get("from"), "agt"):
        raise ValueError("invalid sender")
    if type(item.get("hop")) is not int or not 0 <= item["hop"] <= 1000:
        raise ValueError("invalid hop")
    allowed = {"v", "id", "kind", "to", "from", "at", "cause", "hop", "body", "revision",
               "reply_to", "thread", *REF_FIELDS}
    if set(item) - allowed:
        raise ValueError("unexpected envelope fields")
    for field in ("reply_to", "thread"):
        if field in item and not valid_token(item[field], "evt"):
            raise ValueError("invalid " + field)
    for field in REF_FIELDS:
        if field in item and not (isinstance(item[field], str) and REF.match(item[field])):
            raise ValueError("invalid " + field + " reference")
    if "revision" in item and (type(item["revision"]) is not int or item["revision"] < 1):
        raise ValueError("invalid revision")
    if item["kind"] in PEER_KINDS:
        body = item.get("body")
        if not isinstance(body, str) or not 1 <= len(body.strip()) <= MAX_BODY:
            raise ValueError("message body must be 1-16000 characters")
        if item["from"] == "host":
            raise ValueError("peer messages need an agent sender")
    else:
        if item["from"] != "host":
            raise ValueError("only the host sends " + item["kind"] + " notices")
        if "body" in item and (not isinstance(item["body"], str) or len(item["body"]) > MAX_HOST_BODY):
            raise ValueError("host summary must be at most 2000 characters")
    return item


def encode(item):
    data = json.dumps(validate(item), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(data) > MAX_ENVELOPE:
        raise ValueError("envelope too large")
    return data


def decode(data):
    if len(data) > MAX_ENVELOPE:
        raise ValueError("envelope too large")
    return validate(json.loads(data.decode("utf-8")))
