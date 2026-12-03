"""Licenties voor DAWScanner: gratis versie plus Pro, via Polar.

Wat dit doet:

* Een licentiesleutel activeren op deze computer (``activate``), af en toe
  controleren of hij nog geldig is (``refresh``) en hem weer vrijgeven
  (``deactivate``), zodat de koper naar een nieuwe computer kan.
* Zeggen welke versie hier draait (``status``) en of een functie mag
  (``allowed``). De gratis versie blijft altijd werken: zoeken, luisteren en
  de bibliotheek gaan nooit op slot.
* Offline blijven werken. Een sleutel die ooit is goedgekeurd blijft
  ``OFFLINE_GRACE_DAYS`` dagen geldig zonder internet. Pas als Polar zegt dat
  de sleutel is ingetrokken (terugbetaling, misbruik) valt Pro terug naar
  gratis.

Wat dit bewust níet doet:

* Geen telemetrie. Er gaat alleen iets naar Polar bij activeren, controleren
  of vrijgeven, met de sleutel, het activatie-id en een computernaam.
* Geen geheime API-sleutel in de app. Polar's klant-endpoints voor
  licentiesleutels werken zonder token; een token hoort nooit in een app die
  je uitdeelt.
* Geen kopieerbeveiliging. Wie de broncode aanpast, komt er omheen. Dat is
  een bewuste keuze: eerlijke kopers krijgen een soepele app, en tijd gaat
  naar het product in plaats van naar een wapenwedloop.

Geen dependencies: alleen de standaardbibliotheek (``urllib``, ``json``).

Instellen (eenmalig, na het aanmaken van een Polar-organisatie en een
product met de benefit "License Keys"):

* ``POLAR_ORGANIZATION_ID`` hieronder invullen, of de omgevingsvariabele
  ``DAWSCANNER_POLAR_ORG`` zetten.
* Optioneel ``POLAR_BENEFIT_ID`` (of ``DAWSCANNER_POLAR_BENEFIT``), zodat
  alleen sleutels van dít product tellen.
* Testen tegen de sandbox: ``DAWSCANNER_LICENSE_API=https://sandbox-api.polar.sh``.

Vanaf de opdrachtregel::

    python3 licensing.py status
    python3 licensing.py activate JOUW-SLEUTEL
    python3 licensing.py refresh
    python3 licensing.py deactivate
"""

from __future__ import annotations

import json
import os
import platform
import socket
import sys
import time
import urllib.error
import urllib.request
from typing import Callable

# -- instellingen ------------------------------------------------------------
POLAR_ORGANIZATION_ID = ""          # invullen na het aanmaken van je Polar-organisatie
POLAR_BENEFIT_ID = ""               # optioneel: het id van de License Keys-benefit
API_BASE = "https://api.polar.sh"
API_VERSION = "2026-10"             # Polar-Version-header uit Polar's eigen voorbeelden
TIMEOUT_SECONDS = 10

OFFLINE_GRACE_DAYS = 30             # zo lang blijft Pro werken zonder contact met Polar
REFRESH_EVERY_HOURS = 24            # niet vaker controleren dan dit

DAY = 86400

# Wat gratis is en wat Pro. Functies die hier niet staan zijn gratis, zodat
# een nieuwe functie nooit per ongeluk op slot gaat.
PRO_FEATURES = {
    "render_studio": "Renderstudio: hele nummers, losse sporen en stems in batch",
    "render_effects": "Renders mét de effecten van het project",
    "beatpack": "Beatpacks met luisterpagina en feedbacklink",
    "release": "Release-agenda, credits en splits",
    "share": "Projecten delen met een andere computer",
    "samples_relink": "Ontbrekende samples automatisch terugzoeken en koppelen",
    "cleanup": "Opruimen: dubbele projecten en ongebruikte audio",
}

FREE_FEATURES = {
    "library": "Bibliotheek scannen, zoeken en filteren",
    "audition": "Renders en tijdlijnen beluisteren",
    "project_detail": "Projectinformatie: BPM, plugins, samples",
    "missing_report": "Zien welke samples ontbreken",
}

Transport = Callable[[str, dict], "tuple[int, dict]"]


# -- opslag ------------------------------------------------------------------
def default_path() -> str:
    """Naast de index: dezelfde map die ``indexer.default_db_path`` gebruikt."""
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "dawscanner", "license.json")
    if sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "dawscanner", "license.json")


def load(path: str | None = None) -> dict:
    path = path or default_path()
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(state: dict, path: str | None = None) -> None:
    path = path or default_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=1)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def clear(path: str | None = None) -> None:
    """Vergeet de sleutel op deze computer (na vrijgeven)."""
    path = path or default_path()
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


# -- netwerk -----------------------------------------------------------------
def _org() -> str:
    return os.environ.get("DAWSCANNER_POLAR_ORG", "").strip() or POLAR_ORGANIZATION_ID


def _benefit() -> str:
    return os.environ.get("DAWSCANNER_POLAR_BENEFIT", "").strip() or POLAR_BENEFIT_ID


def _base() -> str:
    return (os.environ.get("DAWSCANNER_LICENSE_API", "").strip() or API_BASE).rstrip("/")


def http_post(url: str, payload: dict) -> "tuple[int, dict]":
    """POST met JSON. Geeft (statuscode, body). Netwerkfouten worden ``OSError``."""
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Polar-Version": API_VERSION,
        "User-Agent": "DAWScanner-licensing",
    })
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as err:
        raw = err.read() or b""
        try:
            return err.code, json.loads(raw) if raw else {}
        except ValueError:
            return err.code, {}


def machine_label() -> str:
    name = socket.gethostname() or platform.node() or "computer"
    return f"{name} ({platform.system()})"[:120]


class LicenseError(Exception):
    """Een fout die de gebruiker te zien krijgt, in gewone taal."""


def _explain(code: int, body: dict) -> str:
    detail = body.get("detail") if isinstance(body, dict) else None
    text = json.dumps(detail).lower() if detail is not None else ""
    if code == 404:
        return "Deze sleutel bestaat niet. Controleer of je hem helemaal hebt gekopieerd."
    if code == 403 and "limit" in text:
        return ("Deze sleutel is al op het maximale aantal computers in gebruik. "
                "Geef hem vrij op een andere computer, of via je klantportaal bij Polar.")
    if code == 403:
        return "Deze sleutel is niet (meer) actief, bijvoorbeeld na een terugbetaling."
    if code == 422:
        return "Polar keurde de aanvraag af. Is de sleutel goed geplakt, zonder spaties?"
    if code == 429:
        return "Te veel pogingen achter elkaar. Probeer het over een minuut opnieuw."
    return f"Polar gaf een onverwacht antwoord ({code}). Probeer het later opnieuw."


def _require_org() -> str:
    org = _org()
    if not org:
        raise LicenseError("Licenties zijn nog niet ingesteld in deze versie (geen Polar-organisatie).")
    return org


# -- acties ------------------------------------------------------------------
def activate(key: str, *, path: str | None = None, post: Transport = http_post,
             now: float | None = None) -> dict:
    """Activeer ``key`` op deze computer en bewaar het resultaat."""
    key = (key or "").strip()
    if not key:
        raise LicenseError("Plak eerst je licentiesleutel.")
    org = _require_org()
    payload = {"key": key, "organization_id": org, "label": machine_label(),
               "meta": {"platform": sys.platform}}
    try:
        code, body = post(f"{_base()}/v1/customer-portal/license-keys/activate", payload)
    except OSError:
        raise LicenseError("Geen verbinding met Polar. Activeren kan alleen met internet; daarna werkt het ook offline.")
    if code not in (200, 201) or not body.get("id"):
        raise LicenseError(_explain(code, body))
    ts = now if now is not None else time.time()
    state = {"key": key, "activation_id": body["id"], "status": "granted",
             "activated_at": ts, "last_ok": ts, "last_check": ts, "expires_at": None}
    state = _apply_validation(state, key, body["id"], org, post, ts, strict=False)
    save(state, path)
    return state


def _apply_validation(state, key, activation_id, org, post, ts, strict=True):
    payload = {"key": key, "organization_id": org, "activation_id": activation_id}
    if _benefit():
        payload["benefit_id"] = _benefit()
    try:
        code, body = post(f"{_base()}/v1/customer-portal/license-keys/validate", payload)
    except OSError:
        if strict:
            raise
        return state
    state["last_check"] = ts
    if code == 200 and body.get("status") == "granted":
        state.update(status="granted", last_ok=ts, expires_at=body.get("expires_at"))
    elif code in (403, 404) or (code == 200 and body.get("status") in ("revoked", "disabled")):
        state.update(status="revoked")
    # andere codes (5xx, 429): niets veranderen, de offline marge geldt
    return state


def refresh(*, path: str | None = None, post: Transport = http_post,
            now: float | None = None, force: bool = False) -> dict:
    """Controleer de sleutel bij Polar, hooguit eens per ``REFRESH_EVERY_HOURS``.

    Faalt het netwerk, dan blijft alles zoals het was: de offline marge
    bepaalt dan nog of Pro werkt. Nooit een uitzondering naar de aanroeper,
    zodat het opstarten van de app nooit op de licentie wacht of crasht.
    """
    state = load(path)
    ts = now if now is not None else time.time()
    if not state.get("key") or not state.get("activation_id"):
        return state
    if not force and ts - float(state.get("last_check") or 0) < REFRESH_EVERY_HOURS * 3600:
        return state
    org = _org()
    if not org:
        return state
    try:
        state = _apply_validation(state, state["key"], state["activation_id"], org, post, ts)
    except OSError:
        return state
    save(state, path)
    return state


def deactivate(*, path: str | None = None, post: Transport = http_post) -> bool:
    """Geef deze computer vrij zodat de sleutel elders gebruikt kan worden."""
    state = load(path)
    if not state.get("key"):
        clear(path)
        return True
    org = _require_org()
    try:
        code, body = post(f"{_base()}/v1/customer-portal/license-keys/deactivate",
                          {"key": state["key"], "organization_id": org,
                           "activation_id": state.get("activation_id")})
    except OSError:
        raise LicenseError("Geen verbinding met Polar. Vrijgeven kan alleen met internet.")
    if code not in (200, 204, 404):
        raise LicenseError(_explain(code, body))
    clear(path)
    return True


# -- status ------------------------------------------------------------------
def status(state: dict | None = None, *, path: str | None = None,
           now: float | None = None) -> dict:
    """Wat er nu geldt. Leest alleen; doet geen netwerkverzoek.

    ``tier`` is ``"pro"`` of ``"free"``. ``reason`` legt uit waarom, in gewone
    taal, voor in de app.
    """
    state = load(path) if state is None else state
    ts = now if now is not None else time.time()
    key = state.get("key") or ""
    masked = (key[:4] + "…" + key[-4:]) if len(key) >= 10 else ("…" if key else "")
    base = {"tier": "free", "key": masked, "features": sorted(FREE_FEATURES),
            "offline_days_left": None, "reason": "Gratis versie."}
    if not key:
        return base
    if state.get("status") == "revoked":
        base["reason"] = "Je sleutel is niet meer geldig. De gratis versie blijft werken."
        return base
    expires = _parse_time(state.get("expires_at"))
    if expires is not None and ts > expires:
        base["reason"] = "Je licentie is verlopen. De gratis versie blijft werken."
        return base
    left = OFFLINE_GRACE_DAYS - (ts - float(state.get("last_ok") or 0)) / DAY
    if left <= 0:
        base["reason"] = ("Pro is gepauzeerd: al meer dan "
                          f"{OFFLINE_GRACE_DAYS} dagen geen contact met de licentieserver. "
                          "Maak even verbinding met internet.")
        return base
    return {"tier": "pro", "key": masked, "features": sorted(FREE_FEATURES) + sorted(PRO_FEATURES),
            "offline_days_left": int(left), "reason": "DAWScanner Pro. Bedankt!"}


def allowed(feature: str, state: dict | None = None, *, path: str | None = None,
            now: float | None = None) -> bool:
    """Mag ``feature`` nu? Onbekende functies zijn gratis."""
    if feature not in PRO_FEATURES:
        return True
    return status(state, path=path, now=now)["tier"] == "pro"


def _parse_time(value) -> float | None:
    if not value:
        return None
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


# -- opdrachtregel -------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args.pop(0) if args else "status"
    try:
        if cmd == "activate":
            if not args:
                print("Gebruik: python3 licensing.py activate JOUW-SLEUTEL")
                return 2
            activate(args[0])
        elif cmd == "refresh":
            refresh(force=True)
        elif cmd == "deactivate":
            deactivate()
            print("Deze computer is vrijgegeven.")
            return 0
        elif cmd != "status":
            print("Gebruik: python3 licensing.py [status|activate SLEUTEL|refresh|deactivate]")
            return 2
    except LicenseError as err:
        print(err)
        return 1
    info = status()
    print(f"{'Pro' if info['tier'] == 'pro' else 'Gratis'} — {info['reason']}")
    if info["key"]:
        print(f"Sleutel: {info['key']}")
    if info["offline_days_left"] is not None:
        print(f"Werkt nog {info['offline_days_left']} dagen zonder internet.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
