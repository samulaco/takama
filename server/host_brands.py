"""Host, brands: which are ready, signing in, updating, and why one is paused."""
from __future__ import annotations

import threading
import time

from agents import hermes_box
from agents import provider_registry
from core import studio_base
from server.host_base import _age, READY_FRESH


class Brands:
    """The part of ``Host`` for brands."""

    # -- the roster and the startup check ----------------------------------------------------------

    def check_roster(self):
        """Ask every brand whether it is installed and signed in, never with a model call, and name those that are not.
        Runs in the background, where the store may close first."""
        status = {name: self._check_brand(name, entry) for name, entry in provider_registry.registry().items()}
        self.roster_status = status
        self.offered()
        missing = [provider_registry.require(n)["label"] + " (" + ("not installed" if not i["installed"] else
                                                                  "signed out") + ")"
                   for n, i in status.items() if not i.get("blocked") and (not i["installed"] or i["signed_in"] is False)
                   and not provider_registry.only_explorer(n)]
        if missing:
            try:
                self.studio.note("Brands not ready on this Mac: " + ", ".join(missing))
            except ValueError:
                pass
        return status

    def _check_brand(self, name, entry=None):
        """One brand's installed and signed-in check. Never a model call, and never fatal."""
        entry = entry or provider_registry.require(name)
        adapter = (self.adapters or {}).get(name)
        if adapter is None:
            item = {"installed": False, "signed_in": None, "detail": entry["label"] + " is not installed on this Mac"}
        elif getattr(adapter, "blocked", None):
            item = {"installed": True, "signed_in": None, "blocked": True, "detail": adapter.blocked}
        else:
            try:
                item = {"installed": True, **adapter.readiness()}
            except Exception as exc:
                item = {"installed": True, "signed_in": None, "detail": "check failed: " + type(exc).__name__}
            try:
                item["version"] = adapter.version() if hasattr(adapter, "version") else None
            except Exception:
                item["version"] = None
        item["checked"] = studio_base._now_iso()
        return item

    # -- the models each brand offers --------------------------------------------------------------

    MODELS_FRESH = 600  # seconds before a brand is asked again

    def offered(self):
        """What the page's pickers show: the installed brands with the models their own commands list now, so a new model shows
        by itself. A brand that does not answer keeps its last list."""
        asked = []
        with self._models_lock:
            for name, adapter in (self.adapters or {}).items():
                if getattr(adapter, "blocked", None) or time.monotonic() - self._models_at.get(name, float("-inf")) < self.MODELS_FRESH:
                    continue
                self._models_at[name] = time.monotonic()
                asked.append(threading.Thread(target=self._ask_models, args=(name, adapter), daemon=True, name="takama-models-" + name))
                asked[-1].start()
            for thread in asked:
                thread.join()
        shown = provider_registry.describe(available=self.adapters or None, live=self.brand_models)
        return {"providers": [{**entry, "label": self._label(entry["id"], entry["label"])} for entry in shown["providers"]]}

    def _label(self, name, label):
        """A brand's name, with the service that runs its model when the brand's own setup says so."""
        service = ((self.roster_status or {}).get(name) or {}).get("service")
        return label + " (" + service + ")" if service else label

    def _ask_models(self, name, adapter):
        try:
            models = provider_registry.listed(adapter.models())
        except Exception:
            return
        if models:
            self.brand_models = {**self.brand_models, name: models}

    # -- check again, sign in, update --------------------------------------------------------------

    def robin_brand(self, name, body):
        """Check every brand again, or open one brand's own sign-in or update in Terminal: the owner never types a key
        in TAKAMA. An update waits until none of the brand's agents is working."""
        if name == "brands_check":
            self._models_at.clear()
            self.check_roster()
            return self.roster()
        provider = body.get("provider")
        self._unknown_provider(provider, hotaru=True)
        label = provider_registry.require(provider)["label"]
        adapter = (self.adapters or {}).get(provider)
        if adapter is None:
            raise studio_base.ToolError(label + " is not installed on this Mac")
        if getattr(adapter, "blocked", None):
            raise studio_base.ToolError(adapter.blocked)
        suffix = getattr(adapter, "SIGNIN" if name == "brand_signin" else "UPDATE", None)
        what = "sign-in" if name == "brand_signin" else "update"
        if suffix is None:
            raise studio_base.ToolError("TAKAMA can't open " + label + "'s " + what)
        if name == "brand_update":
            if adapter.app_managed():
                raise studio_base.ToolError(label + " comes with its Mac app; update the app instead")
            busy = [a["name"] for a in list(self.studio.agents().values()) if a.get("provider") == provider
                    and not a.get("stopped") and not a.get("failed") and (a.get("busy") or a.get("session") is None)]
            if busy:
                raise studio_base.Conflict(label + " is working (" + ", ".join(busy) + "); update it once they rest")
        opener = self._resolve_open_terminal(close=True)
        try:
            opener([adapter.binary] + list(suffix))
        except Exception as exc:
            raise studio_base.ToolError("Terminal could not open: " + str(exc)[:160])
        if name == "brand_signin":
            self._signin_open[provider] = time.time()
        self.studio.note("Robin opened " + label + "'s " + what + " in Terminal")
        return {"opened": what, "provider": provider}

    SIGNIN_AGAIN = 600  # seconds before a sign-in opens by itself again

    def brand_signed_out(self, provider):
        """Open a brand's own sign-in in Terminal when an agent finds it signed out: once each time, not once per agent."""
        adapter = (self.adapters or {}).get(provider)
        suffix = getattr(adapter, "SIGNIN", None)
        if adapter is None or suffix is None or getattr(adapter, "blocked", None):
            return False
        with self._signin_lock:
            if time.time() - self._signin_open.get(provider, 0) < self.SIGNIN_AGAIN:
                return False
            self._signin_open[provider] = time.time()
        label = provider_registry.require(provider)["label"]
        try:
            self._resolve_open_terminal(close=True)([adapter.binary] + list(suffix))
        except Exception as exc:
            self.studio.note((label + " is signed out, and Terminal could not open its sign-in: " + str(exc))[:160])
            return False
        self.studio.note(label + " is signed out: TAKAMA opened its sign-in in Terminal")
        return True

    def brand_signed_in(self, provider):
        self._signin_open.pop(provider, None)

    # -- readiness ---------------------------------------------------------------------------------

    def recheck_brand(self, name):
        """Check one brand again now."""
        item = self._check_brand(name)
        self.roster_status = {**(self.roster_status or {}), name: item}
        return item

    def _ready(self, name):
        adapter = (self.adapters or {}).get(name)
        if getattr(adapter, "blocked", None):
            return False
        item = self.roster_status.get(name)
        return item is None or (item["installed"] and item["signed_in"] is not False and not item.get("blocked"))

    def _require_ready(self, provider):
        """Refuse a start on a brand that is off, missing or signed out, after checking again when the last check is
        old. A host without adapters (tests, the demo) refuses nothing."""
        if not isinstance(provider, str) or provider not in provider_registry.names() or not self.adapters:
            return
        item = (self.roster_status or {}).get(provider)
        if item is None or not self._ready(provider) or _age(item.get("checked")) > READY_FRESH:
            if not getattr((self.adapters or {}).get(provider), "blocked", None):
                self.recheck_brand(provider)
        if self._ready(provider):
            return
        blocked = getattr((self.adapters or {}).get(provider), "blocked", None)
        item = self.roster_status.get(provider) or {}
        label = provider_registry.require(provider)["label"]
        if blocked:
            raise studio_base.ToolError(blocked)
        if not item.get("installed", True):
            raise studio_base.ToolError(label + " is not installed on this Mac. Choose another brand.")
        raise studio_base.ToolError(label + " is signed out on this Mac. Sign in from Brands, then try again.")

    def roster(self, names=None):
        """What an agent needs to pick a brand: strengths, cost, kits, readiness, and whether it starts without a card.
        The owner's page also gets the brand that is only for Hotaru, with what it cost today."""
        brands = []
        for name, entry in provider_registry.registry().items():
            if names is not None and name not in names:
                continue
            item = self.roster_status.get(name, {})
            brands.append({"provider": name, "label": self._label(name, entry["label"]), "cost": entry["cost"],
                           "strengths": entry["strengths"], "kits": entry["kits"], "roles": entry["roles"],
                           "default_model": entry["default_model"], 
                           "models": [m["id"] for m in self.brand_models.get(name) or entry["models"] if not m.get("older")],
                           "ready": self._ready(name) and (self.adapters is None or name in self.adapters),
                           "detail": item.get("detail"), "paused": self._paused_reason(name), "no_card": name in self.charter.providers,
                           "version": item.get("version"), "checked": item.get("checked"),
                           "signin": self._can_open(name, "SIGNIN"), "update": self._update_note(name),
                           **({"money": self.resident.money()} if name == hermes_box.NAME and name in (self.adapters or {}) else {})})
        return {"brands": brands}

    PAUSED_REASON = "its turns run outside TAKAMA's limits"

    def _paused_reason(self, name):
        """Plain words for why a blocked brand is paused, or None when it is not blocked."""
        adapter = (self.adapters or {}).get(name)
        if not getattr(adapter, "blocked", None):
            return None
        return getattr(adapter, "paused_reason", None) or self.PAUSED_REASON

    def _can_open(self, name, which):
        adapter = (self.adapters or {}).get(name)
        return adapter is not None and not getattr(adapter, "blocked", None) and getattr(adapter, which, None) is not None

    def _update_note(self, name):
        """How this brand is updated: "terminal" (TAKAMA opens it), "app" (its Mac app does), or None."""
        if not self._can_open(name, "UPDATE"):
            return None
        adapter = self.adapters[name]
        return "app" if hasattr(adapter, "app_managed") and adapter.app_managed() else "terminal"
