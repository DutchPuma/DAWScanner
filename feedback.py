"""Reacties van een artiest op een beatpack terug in DAWScanner.

Een beatpack krijgt een luisterpagina mee (``Listen & pick.html``). De artiest
opent die op zijn telefoon of computer, luistert, kiest per beat "wil ik",
"misschien" of "pas" en kan notities op een tijd zetten. Eén knop deelt
daarna een feedbackcode (WhatsApp, mail, wat dan ook). Die code plak je in
DAWScanner en de reacties komen bij de juiste projecten:

* het oordeel als tag: ``Puma: want``, ``Puma: maybe`` of ``Puma: pass``;
* notities met tijd als momenten met de naam van de artiest erbij.

Geen server, geen account, niets in de cloud: de pagina werkt los, de code is
gewone tekst. DAWScanner neemt alleen codes aan van packs die hij zelf maakte
(het token staat in de index); zo kan een vreemde code niets aan je projecten
veranderen. Opnieuw inlezen vervangt wat die artiest eerder bij dat pack zei.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import secrets
import sqlite3
import time

import indexer

PREFIX = "DAWSCANNER-FEEDBACK:"
MAX_CODE = 300_000
VERDICTS = {"want": "want", "maybe": "maybe", "pass": "pass"}


def new_token() -> str:
    return secrets.token_urlsafe(12)


def remember_pack(conn: sqlite3.Connection, token: str, name: str, project_ids: list[int]) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO beatpacks(token, name, project_ids, created_at) VALUES(?, ?, ?, ?)",
        (token, name[:120], json.dumps([int(pid) for pid in project_ids]), time.time()),
    )


def encode(data: dict) -> str:
    """Zoals de luisterpagina het doet: JSON → base64url, met het voorvoegsel."""
    raw = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return PREFIX + base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode(code: str) -> dict:
    """De feedbackcode terug naar gegevens; ValueError als het geen code van DAWScanner is."""
    text = str(code or "")
    if len(text) > MAX_CODE:
        raise ValueError("that feedback code is too long")
    found = re.search(re.escape(PREFIX) + r"\s*([A-Za-z0-9_\-\s]+)", text)
    if not found:
        raise ValueError("this is not a feedback code from a DAWScanner listening page")
    body = re.sub(r"\s+", "", found.group(1))
    try:
        raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        data = json.loads(raw.decode("utf-8"))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        raise ValueError("this feedback code is damaged — ask for it again") from None
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("this feedback code is damaged — ask for it again")
    return data


def apply(conn: sqlite3.Connection, db_path: str, code: str) -> dict:
    """Lees een feedbackcode in. Geeft terug wat er bij welk project kwam."""
    data = decode(code)
    token = str(data.get("pack") or "")
    row = conn.execute("SELECT name, project_ids FROM beatpacks WHERE token = ?", (token,)).fetchone()
    if row is None:
        raise ValueError("this feedback is for a beatpack this DAWScanner did not make")
    allowed = set(json.loads(row["project_ids"] or "[]"))
    artist = " ".join(str(data.get("artist") or "").split())[:60] or "Artist"
    summary = {"artist": artist, "pack": row["name"], "want": [], "maybe": [], "pass": [], "moments": 0, "projects": 0}
    verdicts: dict[int, str] = {}
    for item in data["items"][:300]:
        if not isinstance(item, dict):
            continue
        try:
            project_id = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        if project_id not in allowed:
            continue
        project = conn.execute("SELECT title, name FROM projects WHERE id = ?", (project_id,)).fetchone()
        if project is None:
            continue
        title = project["title"] or project["name"]
        summary["projects"] += 1
        # Het oordeel als tag; een eerder oordeel van dezelfde artiest gaat eruit.
        verdict = VERDICTS.get(str(item.get("verdict") or ""))
        prefix = f"{artist}: "
        tags = [tag for tag in indexer.project_tags(conn, project_id) if not tag.casefold().startswith(prefix.casefold())]
        verdicts[project_id] = verdict or ""
        if verdict:
            tags.append(f"{artist}: {verdict}")
            summary[verdict].append(title)
        indexer.set_project_tags(db_path, project_id, tags)
        # Notities van deze artiest vervangen (opnieuw inlezen geeft geen dubbele).
        with conn:
            conn.execute("DELETE FROM project_moments WHERE project_id = ? AND author = ?", (project_id, artist))
        note = " ".join(str(item.get("note") or "").split())
        if note:
            indexer.add_project_moment(db_path, project_id, 0, note, author=artist)
            summary["moments"] += 1
        for moment in (item.get("moments") or [])[:50]:
            if not isinstance(moment, dict):
                continue
            try:
                indexer.add_project_moment(db_path, project_id, moment.get("t"), moment.get("text"), author=artist)
                summary["moments"] += 1
            except ValueError:
                continue
    if not summary["projects"]:
        raise ValueError("none of the beats in this feedback is in your library (any more)")
    # Voor zijn profiel: alles uit het pack heeft hij gekregen, en dit koos hij.
    import artists

    existing = {r[0] for r in conn.execute("SELECT id FROM projects WHERE id IN (%s)" % ",".join("?" * len(allowed)),
                                           sorted(allowed))} if allowed else set()
    with conn:
        artists.record(conn, artist, token, existing, verdicts)
    return summary


def page_html(pack: dict) -> str:
    """De luisterpagina: één los HTML-bestand naast de audio in de zip."""
    data = json.dumps(pack, ensure_ascii=False).replace("</", "<\\/")
    return PAGE.replace("/*PACK*/null", data)


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Listen &amp; pick</title>
<style>
:root { --bg:#0f1115; --panel:#181b22; --line:#2a2f3a; --text:#eef0f4; --muted:#9aa2b1; --accent:#ff9f1c; --ok:#3dd6a3; --no:#ff6b6b; }
@media (prefers-color-scheme: light) { :root { --bg:#f6f7f9; --panel:#fff; --line:#dde1e8; --text:#161a22; --muted:#5b6472; --accent:#d97a00; --ok:#11946a; --no:#c93c3c; } }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--text); font:15px/1.45 system-ui,-apple-system,Segoe UI,sans-serif; }
main { max-width:760px; margin:0 auto; padding:20px 16px 120px; }
h1 { font-size:22px; margin:0 0 4px; }
.sub { color:var(--muted); margin:0 0 18px; }
.beat { background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:14px; margin:0 0 12px; }
.beat h2 { font-size:16px; margin:0 0 2px; }
.meta { color:var(--muted); font-size:13px; margin:0 0 8px; }
audio { width:100%; margin:4px 0 8px; }
.verdicts { display:flex; gap:6px; flex-wrap:wrap; margin:0 0 8px; }
button { font:inherit; border:1px solid var(--line); background:transparent; color:var(--text); border-radius:8px; padding:8px 12px; cursor:pointer; min-height:40px; }
button[aria-pressed="true"].want { background:var(--ok); border-color:var(--ok); color:#06140f; }
button[aria-pressed="true"].maybe { background:var(--accent); border-color:var(--accent); color:#1b1100; }
button[aria-pressed="true"].pass { background:var(--no); border-color:var(--no); color:#1d0606; }
textarea, input { width:100%; font:inherit; color:var(--text); background:var(--bg); border:1px solid var(--line); border-radius:8px; padding:8px; }
.moments { list-style:none; padding:0; margin:6px 0; display:grid; gap:4px; }
.moments li { display:flex; gap:8px; align-items:center; font-size:14px; }
.moments .t { font-family:ui-monospace,Menlo,monospace; color:var(--accent); }
.row { display:flex; gap:6px; margin-top:6px; }
.row input { flex:1; }
.send { position:fixed; left:0; right:0; bottom:0; background:var(--panel); border-top:1px solid var(--line); padding:12px 16px; }
.send .inner { max-width:760px; margin:0 auto; display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
.send input { flex:1 1 180px; }
.primary { background:var(--accent); border-color:var(--accent); color:#1b1100; font-weight:600; }
#code { display:none; margin-top:8px; font-size:12px; height:90px; }
.hint { color:var(--muted); font-size:13px; }
</style>
</head>
<body>
<main>
  <h1 id="title">Listen &amp; pick</h1>
  <p class="sub" id="from"></p>
  <div id="beats"></div>
  <textarea id="code" readonly aria-label="Feedback code"></textarea>
</main>
<div class="send"><div class="inner">
  <input id="artist" placeholder="Your name" autocomplete="name" aria-label="Your name">
  <button class="primary" id="share">Send my picks</button>
  <span class="hint" id="status"></span>
</div></div>
<script>
const PACK = /*PACK*/null;
const KEY = "dawscanner-pick-" + PACK.pack;
let picks = {};
try { picks = JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch (e) { picks = {}; }
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(picks)); } catch (e) {} };
const pick = (id) => (picks[id] = picks[id] || { verdict: "", note: "", moments: [] });
const fmt = (s) => Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0");
const el = (tag, props = {}, kids = []) => { const n = document.createElement(tag); Object.assign(n, props); kids.forEach((k) => n.append(k)); return n; };
document.getElementById("title").textContent = PACK.name || "Listen & pick";
document.getElementById("from").textContent = (PACK.from ? "From " + PACK.from + " · " : "") + PACK.beats.length + " beats. Pick what you want, note what should change, then press Send my picks.";
try { document.getElementById("artist").value = localStorage.getItem("dawscanner-artist") || ""; } catch (e) {}
const box = document.getElementById("beats");
for (const beat of PACK.beats) {
  const state = pick(beat.id);
  const audio = el("audio", { controls: true, preload: "none", src: encodeURI(beat.file) });
  const list = el("ul", { className: "moments" });
  const drawMoments = () => {
    list.replaceChildren(...state.moments.map((m, i) => {
      const t = el("button", { className: "t", textContent: fmt(m.t), onclick: () => { audio.currentTime = m.t; audio.play(); } });
      const x = el("button", { textContent: "✕", ariaLabel: "Remove", onclick: () => { state.moments.splice(i, 1); save(); drawMoments(); } });
      return el("li", {}, [t, el("span", { textContent: m.text }), x]);
    }));
  };
  const verdicts = el("div", { className: "verdicts" });
  for (const [value, label] of [["want", "Want it"], ["maybe", "Maybe"], ["pass", "Pass"]]) {
    const b = el("button", { className: value, textContent: label });
    b.setAttribute("aria-pressed", String(state.verdict === value));
    b.onclick = () => { state.verdict = state.verdict === value ? "" : value; save();
      verdicts.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x.classList.contains(state.verdict)))); };
    verdicts.append(b);
  }
  const note = el("textarea", { rows: 2, placeholder: "Anything about this beat?", value: state.note });
  note.oninput = () => { state.note = note.value; save(); };
  const momentText = el("input", { placeholder: "Note at this spot — e.g. drop the hi-hats here" });
  const add = el("button", { textContent: "Add at 0:00" });
  audio.ontimeupdate = () => { add.textContent = "Add at " + fmt(audio.currentTime); };
  const addMoment = () => { if (!momentText.value.trim()) return momentText.focus();
    state.moments.push({ t: Math.round(audio.currentTime * 10) / 10, text: momentText.value.trim() });
    state.moments.sort((a, b) => a.t - b.t); momentText.value = ""; save(); drawMoments(); };
  add.onclick = addMoment;
  momentText.onkeydown = (e) => { if (e.key === "Enter") addMoment(); };
  const meta = [beat.bpm ? beat.bpm + " BPM" : "", beat.key || ""].filter(Boolean).join(" · ");
  box.append(el("section", { className: "beat" }, [el("h2", { textContent: beat.title }), el("p", { className: "meta", textContent: meta }),
    audio, verdicts, note, list, el("div", { className: "row" }, [momentText, add])]));
  drawMoments();
}
function feedbackCode() {
  const artist = document.getElementById("artist").value.trim();
  const items = PACK.beats.map((b) => ({ id: b.id, ...pick(b.id) })).filter((i) => i.verdict || i.note || i.moments.length);
  const json = JSON.stringify({ pack: PACK.pack, artist, items });
  const bytes = new TextEncoder().encode(json);
  let bin = ""; bytes.forEach((b) => { bin += String.fromCharCode(b); });
  return "DAWSCANNER-FEEDBACK:" + btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
document.getElementById("share").onclick = async () => {
  const status = document.getElementById("status");
  const artist = document.getElementById("artist").value.trim();
  if (!artist) { status.textContent = "Fill in your name first."; document.getElementById("artist").focus(); return; }
  try { localStorage.setItem("dawscanner-artist", artist); } catch (e) {}
  const code = feedbackCode();
  const text = "My picks for " + (PACK.name || "your beats") + " — paste this in DAWScanner:\n" + code;
  const area = document.getElementById("code"); area.value = text; area.style.display = "block";
  if (navigator.share) { try { await navigator.share({ text }); status.textContent = "Sent."; return; } catch (e) {} }
  try { await navigator.clipboard.writeText(text); status.textContent = "Copied — paste it in a message to " + (PACK.from || "the producer") + "."; }
  catch (e) { area.select(); status.textContent = "Copy the text below and send it to " + (PACK.from || "the producer") + "."; }
};
</script>
</body>
</html>
"""
