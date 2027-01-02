"""The paid service behind Hermes: which one it is, its models and what they cost. All of it is in ``providers.json``, under
``hermes-hotaru``, so another service or model needs no change of code.

``service`` says how to reach it and ``models`` lists each model with its price in dollars for a million tokens. A model without a
price is never used, because the daily limit could not count it. The file names the key and never holds it: the key stays in the
Hermes profile named there. The service must answer the usual chat requests (``/chat/completions``), as most do.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from core.paths import ROOT

BRAND = "hermes-hotaru"
SETTING = re.compile(r"^[A-Z][A-Z0-9_]{2,59}$")  # the name of a setting, which no key looks like
WORD = re.compile(r"^[a-z0-9][a-z0-9._-]{0,59}$")  # a service or profile as Hermes writes it
CONTEXT = 200_000  # tokens a session may fill when a model does not say
PRICES = ("input", "cached", "output")


class NotSet(ValueError):
    """What is missing or wrong in the settings, in words for the owner."""


@dataclass(frozen=True)
class Service:
    name: str  # as the owner reads it
    provider: str  # as Hermes names it
    url: str
    key_name: str
    url_name: str
    profile: str  # the Hermes profile that holds the key
    default: str  # the model used when none is chosen
    models: dict = field(default_factory=dict)  # id -> {label, context, price, cheaper}
    balance: str | None = None  # where DeepSeek says what is left on the key; other services have no such address

    @property
    def sign_in(self):
        return "Sign in: add " + self.key_name + " to the " + self.profile + " profile"

    def model(self, chosen=None):
        """The id of the chosen model, or of the default. Refused when its price is not known."""
        chosen = chosen or self.default
        if chosen not in self.models:
            raise NotSet("TAKAMA does not know the price of " + chosen + ". Models with a price in providers.json: "
                         + (", ".join(self.models) or "none"))
        return chosen

    def context(self, chosen=None):
        return (self.models.get(chosen or self.default) or {}).get("context", CONTEXT)

    def forwarded(self):
        """What the forwarder needs to know (``takama_forward.py``)."""
        return {"name": self.name, "provider": self.provider, "url": self.url,
                "models": {k: {"price": m["price"], "cheaper": m["cheaper"]} for k, m in self.models.items()}}


def _number(value, most=None):
    return type(value) in (int, float) and value >= 0 and value != float("inf") and (most is None or value <= most)


def _address(value, what):
    """A plain https address: the key is sent there."""
    parts = urlsplit(value) if isinstance(value, str) else None
    if not parts or parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        raise NotSet(what + " must be a plain https address")
    return value.rstrip("/")


def _matching(entry, name, rule, what):
    """A setting in the right form. What stands there is not repeated: it could be a key put in the wrong place."""
    value = entry.get(name)
    if not isinstance(value, str) or not rule.match(value):
        raise NotSet("service." + name + " must be " + what)
    return value


def _cheaper(entry):
    """When a model costs less: ``{"times": part of the price, "except_utc": [[from, to] hours], "weekends": bool}`` or None."""
    if entry is None:
        return None
    hours = entry.get("except_utc") if isinstance(entry, dict) else None
    if not hours or not isinstance(hours, list) or not _number(entry.get("times"), 1) or not all(
            isinstance(h, list) and len(h) == 2 and all(type(n) is int for n in h) and 0 <= h[0] < h[1] <= 24 for h in hours):
        raise NotSet('cheaper must be like {"times": 0.5, "except_utc": [[1, 4]], "weekends": true}')
    return {"times": entry["times"], "except_utc": hours, "weekends": entry.get("weekends") is True}


def priced(model):
    """Whether a model of the file has a whole price."""
    price = model.get("price")
    return isinstance(price, dict) and all(_number(price.get(k)) for k in PRICES)


def read(path=None):
    """The service in ``providers.json``. Raises ``NotSet`` with what to correct."""
    try:
        entry = json.loads(Path(path or ROOT / "providers.json").read_text(encoding="utf-8"))[BRAND]
        found = entry["service"]
        name = found["name"]
    except (OSError, ValueError, KeyError, TypeError):
        raise NotSet("providers.json names no service for " + BRAND)
    if not isinstance(name, str) or not 0 < len(name) <= 40:
        raise NotSet("service.name must be a short name")
    models = {}
    for model in entry.get("models") or []:
        if priced(model):
            context = model.get("context", CONTEXT)
            if type(context) is not int or not 1_000 <= context <= 10_000_000:
                raise NotSet("context of " + str(model["id"]) + " must be a number of tokens")
            models[model["id"]] = {"label": str(model.get("label") or model["id"]), "context": context,
                                   "price": {k: model["price"][k] for k in PRICES}, "cheaper": _cheaper(model.get("cheaper"))}
    if not models:
        raise NotSet("no model of " + name + " has a price in providers.json")
    capitals = "the name of a setting in capitals, such as DEEPSEEK_API_KEY. The key itself goes in the Hermes profile"
    return Service(name=name, provider=_matching(found, "provider", WORD, "the service as Hermes names it"),
                   url=_address(found.get("url"), "service.url"), key_name=_matching(found, "key_name", SETTING, capitals),
                   url_name=_matching(found, "url_name", SETTING, "the name of a setting in capitals, such as DEEPSEEK_BASE_URL"),
                   profile=_matching(found, "profile", WORD, "a Hermes profile"),
                   default=str(entry.get("default_model") or next(iter(models))), models=models,
                   balance=_address(found["balance"], "service.balance") if found.get("balance") else None)


_kept = {}


def service():
    """The service, read once: a change of the file counts from the next start of TAKAMA, as the rest of the file does."""
    if "it" not in _kept:
        _kept["it"] = read()
    return _kept["it"]


def problem():
    """What is wrong with the settings, or None."""
    try:
        service().model()
        return None
    except NotSet as exc:
        return str(exc)
