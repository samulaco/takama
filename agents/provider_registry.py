"""The roster: the one list of brands and models TAKAMA offers (``providers.json``).

An entry holds a brand's models, strengths, cost, kits and roles, and for one paid by use its service (``hermes_service.py``). A brand's own command lists its models too, and that list
wins (``Provider.models``, asked by the host). ``"enabled": false`` takes it off the roster.
Any model name its command accepts is allowed; the listed ones are suggestions. A new brand also needs an adapter in
``providers.ADAPTERS``. Whether it is installed and signed in is checked by the host, never stored here.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from agents import hermes_service
from core.paths import ROOT

MODEL_RE = re.compile(r"^[A-Za-z0-9._][A-Za-z0-9._:/\[\]-]{0,59}$")  # a leading "-" would read as a flag
MODEL_RULE = "model must be 1-60 letters, digits or . _ : / [ ] -, not starting with -"
COSTS = ("included", "pay-per-use")


class UnknownProvider(ValueError):
    pass


def _load(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out = {}
    for name, entry in data.items():
        if name.startswith("_") or entry.get("enabled", True) is False:
            continue
        service = entry["service"] if isinstance(entry.get("service"), dict) else {}
        models = [{"id": str(m["id"]), "label": str(m.get("label") or m["id"])} for m in entry.get("models", [])
                  if not service or hermes_service.priced(m)]
        for model in models:
            if not MODEL_RE.match(model["id"]):
                raise ValueError("providers.json: bad model id for " + name + ": " + model["id"])
        default = entry.get("default_model")
        if default is not None and not MODEL_RE.match(str(default)):
            raise ValueError("providers.json: bad default model for " + name)
        cost = entry.get("cost", "included")
        if cost not in COSTS:
            raise ValueError("providers.json: cost for " + name + " must be one of " + ", ".join(COSTS))
        label, note, by = str(entry.get("label") or name), str(entry.get("note") or ""), str(service.get("name") or "")
        if by:
            label += " (" + by + ")"
            note = note.replace("{service}", by) + " " + str(service.get("policy") or "Read its policy before you choose it.")
        out[name] = {"id": name, "label": label, "default_model": default,
                     "models": models, "cost": cost,
                     "note": note,
                     "strengths": [str(item) for item in entry.get("strengths", [])],
                     "kits": [str(item) for item in entry.get("kits", [])],
                     "roles": [str(item) for item in entry.get("roles", ["main", "pm", "worker"])]}
    if not out:
        raise ValueError("providers.json lists no providers")
    return out


_cache = {}


def registry(path=None):
    path = str(path or ROOT / "providers.json")
    if path not in _cache:
        _cache[path] = _load(path)
    return _cache[path]


def disabled(path=None):
    """The brands providers.json switches off, by name."""
    data = json.loads(Path(path or ROOT / "providers.json").read_text(encoding="utf-8"))
    return tuple(name for name, entry in data.items() if not name.startswith("_") and entry.get("enabled", True) is False)


def names(path=None):
    return tuple(registry(path))


def require(provider, path=None):
    entry = registry(path).get(provider) if isinstance(provider, str) else None
    if entry is None:
        raise UnknownProvider("provider must be one of: " + ", ".join(names(path)))
    return entry


def leads(path=None):
    """The brands whose agents have TAKAMA's tools, so they can lead a project."""
    return tuple(name for name, entry in registry(path).items() if "pm" in entry["roles"])


def explorers(path=None):
    """The brands Hotaru can think with: those that lead, and those made for him alone (role ``resident``)."""
    return tuple(name for name, entry in registry(path).items() if {"pm", "resident"} & set(entry["roles"]))


def only_explorer(provider, path=None):
    """Whether a brand is for Hotaru and nobody else."""
    return (registry(path).get(provider) or {}).get("roles") == ["resident"]


def crew(path=None):
    """The brands an agent may ask for when it proposes another agent."""
    return tuple(name for name in registry(path) if not only_explorer(name, path))


def valid_model(model):
    return isinstance(model, str) and MODEL_RE.match(model) is not None


MODELS_MAX = 30
EFFORT_RE = re.compile(r"^[a-z][a-z0-9_-]{0,19}$")


def _levels(efforts):
    """A model's effort levels as its brand lists them, lowest first, each with the brand's own words when it has some."""
    out = {}
    for level in efforts or []:
        if isinstance(level.get("id"), str) and EFFORT_RE.match(level["id"]):
            about = " ".join(str(level.get("about") or "").split())[:80]
            out.setdefault(level["id"], {"id": level["id"], **({"about": about} if about else {})})
    return list(out.values())


def listed(models):
    """A brand's own list of models as TAKAMA keeps it: only names it accepts, once each, with short labels."""
    out = {}
    for model in models or []:
        if valid_model(model.get("id")) and model["id"] not in out:
            efforts = _levels(model.get("efforts"))
            out[model["id"]] = {"id": model["id"], "label": str(model.get("label") or model["id"])[:60],
                                **({"older": True} if model.get("older") else {}), **({"efforts": efforts} if efforts else {})}
    return list(out.values())[:MODELS_MAX]


def efforts(provider, model, live):
    """The effort levels a brand's model takes, from its own list. Without a model (the brand chooses) those all its models share."""
    models = (live or {}).get(provider) or []
    if model is not None:
        return next((m.get("efforts") or [] for m in models if m["id"] == model), [])
    return [level for level in (models[0].get("efforts") or [] if models else [])
            if all(level["id"] in [e["id"] for e in m.get("efforts") or []] for m in models)]


def describe(path=None, available=None, live=None):
    """What the page needs to draw its pickers. ``available`` limits it to installed brands. ``live`` has the models a
    brand's own command lists now, by brand; one without a list shows the names in providers.json. ``efforts`` is for an agent
    whose brand chooses the model."""
    return {"providers": [{**entry, "models": (live or {}).get(name) or entry["models"], "efforts": efforts(name, None, live)}
                          for name, entry in registry(path).items()
                          if available is None or name in available]}
