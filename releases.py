"""Een release klaarzetten: distributeur, deadline en BumaStemra.

De app uploadt niets naar een distributeur — geen van de DIY-distributeurs
heeft een publieke upload-API. Wat hier wel kan: per distributeur de regels en
de aanbevolen aanlooptijd tonen, de uiterste uploaddatum uitrekenen, een
werkblad voor BumaStemra bij de release zetten en daarna de browser naar de
uploadpagina van die distributeur openen.

De profielen zijn een momentopname van de gepubliceerde eisen (najaar 2026).
Ze staan bewust in één bestand, zodat bijwerken één plek is.
"""

from __future__ import annotations

import datetime
import os

DEFAULT_LEAD_DAYS = 28

# Wat elke distributeur vraagt. ``audio`` en ``artwork`` zijn de regels die je
# vóór het exporteren wilt zien; ``lead_note`` zegt hoe ruim je moet inplannen.
PROFILES = (
    {
        "slug": "distrokid",
        "name": "DistroKid",
        "url": "https://distrokid.com/new/",
        "lead_days": 28,
        "lead_note": "Pick a release date at least four weeks ahead for a guaranteed date.",
        "audio": "WAV, MP3, M4A, FLAC, AIFF or WMA; 16-bit/44.1 kHz WAV is typical; up to 1 GB per file.",
        "artwork": "JPG, at least 1000×1000; a square 3000×3000 image in RGB is recommended.",
        "notes": "DistroKid assigns the ISRC and UPC unless you bring your own.",
    },
    {
        "slug": "tunecore",
        "name": "TuneCore",
        "url": "https://www.tunecore.com/",
        "lead_days": 28,
        "lead_note": "Upload three to four weeks before the release or pre-order date; two weeks minimum for playlist consideration.",
        "audio": "WAV recommended; 16-bit/44.1 kHz accepted, 24-bit/192 kHz advised. Do not embed metadata in the files.",
        "artwork": "JPG, PNG or GIF, square, 1600×1600 to 3000×3000, under 10 MB, RGB, 72 dpi or better.",
        "notes": "Desktop upload only. TuneCore assigns the UPC and ISRC.",
    },
    {
        "slug": "amuse",
        "name": "Amuse",
        "url": "https://www.amuse.io/",
        "lead_days": 21,
        "lead_note": "No fixed lead time is published; three weeks is a safe minimum.",
        "audio": "WAV or FLAC, stereo, 16 or 24-bit, 44.1 kHz up to 192 kHz.",
        "artwork": "JPG or PNG, square, at least 1400×1400; 3000×3000 recommended.",
        "notes": "Amuse can keep an ISRC you already used. Credits and splits are entered per track.",
    },
    {
        "slug": "ditto",
        "name": "Ditto Music",
        "url": "https://www.dittomusic.com/",
        "lead_days": 28,
        "lead_note": "Upload three to four weeks ahead; ten days is the minimum, Priority goes live in about 72 hours.",
        "audio": "WAV or MP3; a 16-bit or 24-bit WAV is the safe choice.",
        "artwork": "JPG, square, at least 1400×1400; 3000×3000 recommended, under 10 MB, RGB.",
        "notes": "The title on the artwork has to match the metadata exactly.",
    },
    {
        "slug": "bandcamp",
        "name": "Bandcamp",
        "url": "https://bandcamp.com/upload",
        "lead_days": 0,
        "lead_note": "Publishes immediately; there is no store delivery queue.",
        "audio": "WAV, AIFF or FLAC, at least 16-bit/44.1 kHz, stereo; do not upsample from MP3.",
        "artwork": "Square, at least 1400×1400; larger is better.",
        "notes": "Bandcamp does not deliver to streaming services; it is a shop of its own.",
    },
)

# BumaStemra int muziekrechten; het auteursrecht zelf ontstaat automatisch.
# Deze tekst is uitleg en een werkblad, geen juridisch advies.
BUMA = {
    "name": "BumaStemra",
    "url": "https://bumastemra.nl/",
    "works_url": "https://bumastemra.nl/faq/hoe-meld-ik-mijn-werken-aan/",
    "sena_url": "https://sena.nl/muziekmakers/aanmelden-bij-sena",
    "idepot_url": ("https://ondernemersplein.overheid.nl/product-dienst-en-innovatie/"
                   "idee-vastleggen-en-beschermen/uw-idee-vastleggen/"),
    "note": ("BumaStemra collects performance royalties and does not create copyright. "
             "Register each work in MijnBumaStemra, with every writer and share; the sheet "
             "in the release folder lists the same credits, including producers (they "
             "register with SENA), so its percentages match the release card."),
    "steps": (
        "Register each work yourself in MijnBumaStemra → Werken, as soon as it is finished.",
        "List every rightsholder with a percentage, including people who are not BumaStemra members.",
        "Co-authors get a request to approve or correct the registration; it takes about two weeks.",
        "A publisher registers the work itself; as the writer you cannot add the publisher's share.",
        "Register the recording with SENA too, once as musician and once as producer.",
    ),
}


class ReleaseError(ValueError):
    """Een distributeur of datum die de app niet kan gebruiken."""


def profiles() -> dict:
    """De lijst met distributeurs en de BumaStemra-uitleg voor de UI."""
    return {"distributors": [dict(profile) for profile in PROFILES],
            "buma": dict(BUMA)}


def profile(slug: str) -> dict | None:
    """Zoek een profiel op zijn korte naam (distrokid, tunecore, …)."""
    wanted = str(slug or "").strip().lower()
    for item in PROFILES:
        if item["slug"] == wanted:
            return dict(item)
    return None


def parse_date(value) -> datetime.date:
    """Lees een releasedatum als JJJJ-MM-DD; alles anders is een fout."""
    text = str(value or "").strip()
    if not text:
        raise ReleaseError("choose a release date")
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        raise ReleaseError("that release date is not a real date (use YYYY-MM-DD)") from None


def plan(distributor: str, release_date, today: datetime.date | None = None) -> dict:
    """Reken uit wanneer de upload uiterlijk binnen moet zijn.

    ``today`` is er voor de tests; zonder waarde telt de echte datum. Een
    verstreken deadline is geen fout — je kunt nog steeds uitbrengen — maar
    wordt wel gemeld, zodat je weet dat de aanlooptijd niet meer klopt.
    """
    chosen = profile(distributor)
    if chosen is None:
        raise ReleaseError("choose a distributor")
    date = parse_date(release_date)
    today = today or datetime.date.today()
    deadline = date - datetime.timedelta(days=int(chosen["lead_days"]))
    days_left = (deadline - today).days
    warnings = []
    if days_left < 0:
        warnings.append("the upload deadline has passed; the release date is very close")
    elif days_left == 0:
        warnings.append("today is the last recommended day to upload")
    if date < today:
        warnings.append("the release date is in the past")
    return {
        "slug": chosen["slug"],
        "name": chosen["name"],
        "url": chosen["url"],
        "lead_days": chosen["lead_days"],
        "lead_note": chosen["lead_note"],
        "audio": chosen["audio"],
        "artwork": chosen["artwork"],
        "notes": chosen["notes"],
        "release_date": date.isoformat(),
        "deadline": deadline.isoformat(),
        "days_left": days_left,
        "warnings": warnings,
    }


def _track_line(index: int, project: dict) -> list[str]:
    title = str(project.get("title") or project.get("name") or "Untitled").strip()
    bits = []
    if project.get("kind"):
        # Een release mag ook een losse bounce zijn; dan is er geen project.
        bits.append({"logic": "Logic Pro", "audio": "audio file"}.get(
            project.get("kind"), "FL Studio"))
    if project.get("tempo"):
        bits.append(f"{project['tempo']} BPM")
    suffix = f" ({', '.join(bits)})" if bits else ""
    # Alle rollen die de releasekaart telt (composer, lyricist, producer), zodat
    # de sheet en de kaart dezelfde mensen én hetzelfde percentage laten zien.
    # Een producer staat bij SENA, niet bij BumaStemra; die regel zegt dat erbij.
    credits = list(project.get("credits") or [])
    if credits:
        # Wat je bij het project of de release invulde, staat er al.
        lines = [f"  {index}. {title}{suffix}"]
        for credit in credits:
            role = str(credit.get("role") or "composer")
            label = "producer" if role == "producer" else "writer"
            lines.append(
                f"     {label}: {credit['name']:<22}  role: {role:<9}  "
                f"share: {credit['share']:g} %"
            )
        total = sum(float(c.get("share") or 0) for c in credits)
        if abs(total - 100) >= 0.01:
            lines.append(f"     ⚠ the shares add up to {total:g}%, not 100%.")
        if any(str(c.get("role")) == "producer" for c in credits):
            lines.append("     producers are registered with SENA, not BumaStemra; "
                         "they are listed here so the shares match the release card.")
        lines.append("     co-authors approve this registration; the shares must add up to 100%.")
        return lines
    return [
        f"  {index}. {title}{suffix}",
        "     credit:  ______________________  role: composer / lyricist  share: ______ %",
        "     credit:  ______________________  role: composer / lyricist / producer  share: ______ %",
        "     co-authors approve this registration; the shares must add up to 100%.",
    ]


def write_sheet(folder: str, name: str, plan_data: dict | None,
                projects: list[dict]) -> str:
    """Schrijf een invulbaar BumaStemra-werkblad naast de release.

    Het bestand is bewust platte tekst: het opent overal, je kunt het printen
    en het is meteen duidelijk wat je nog moet invullen. De app doet geen
    aanvraag en stuurt niets naar BumaStemra.
    """
    lines = [
        "BumaStemra — work registration sheet",
        "=" * 44,
        f"Release:        {name}",
    ]
    if plan_data:
        lines.append(f"Distributor:    {plan_data['name']}")
        lines.append(f"Release date:   {plan_data['release_date']}")
        lines.append(f"Upload by:      {plan_data['deadline']} ({plan_data['lead_note']})")
    lines += [
        f"Tracks:         {len(projects)}",
        "",
        "Register each work yourself in MijnBumaStemra → Werken.",
        "Every rightsholder needs a share, including people who are not members.",
        "Co-authors get a request to approve or correct the registration.",
        "A publisher registers the work itself; you cannot add the publisher's share.",
        "",
        "Tracks",
        "------",
    ]
    for index, project in enumerate(projects, start=1):
        lines.extend(_track_line(index, project))
        lines.append("")
    lines += [
        "SENA",
        "----",
        "The recording has neighbouring rights too: register it once as musician",
        "and once as producer. SENA pays performers and producers, not writers.",
        "",
        "Copyright",
        "---------",
        "Copyright exists automatically; BumaStemra registration is evidence of",
        "your claim and routes performance money. For unreleased work an i-DEPOT",
        "or a notary can help prove the date. This sheet is not legal advice.",
        "",
        "Links",
        "-----",
        f"BumaStemra: {BUMA['works_url']}",
        f"SENA:       {BUMA['sena_url']}",
        f"i-DEPOT:    {BUMA['idepot_url']}",
        "",
        "Generated by DAWScanner. Nothing was sent; fill this in and register online.",
    ]
    path = os.path.join(folder, "bumastemra-werken.txt")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    return path
