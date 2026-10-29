#!/usr/bin/env python3
"""Teken het app-icoon voor de .app, de .dmg en de .exe.

Het merkteken in de web-UI (``.brand-mark`` in style.css) is een vierkant met
afgeronde hoeken, een oranje gradiënt en de letters FL. Het icoon is dezelfde
vorm op groot formaat, zodat de app in het Dock en in de Verkenner dezelfde is
als in zijn eigen interface.

Gebruik:
    python3.12 packaging/make_icon.py            # PNG, .icns en .ico
    python3.12 packaging/make_icon.py --png-only

Nodig: Pillow. De .icns wordt met iconutil gemaakt en lukt alleen op macOS.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import tempfile
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
except ImportError:  # pragma: no cover - alleen voor het bouwen van het icoon
    raise SystemExit(
        "Pillow is nodig voor het icoon: python3.12 -m pip install pillow"
    )

HERE = Path(__file__).resolve().parent

# Dezelfde kleuren als in web/style.css, zodat het icoon bij de UI past.
TOP = (255, 180, 60)  # --accent-2 #ffb43c
BOTTOM = (242, 124, 12)  # --accent-3 #f27c0c
INK = (34, 19, 2)  # --accent-ink #221302

CANVAS = 1024
# macOS zet het beeld binnen een marge in een vierkant met afgeronde hoeken.
MARGIN = 100
RADIUS = 185

# Waar een vette schreefloze letter kan staan; de eerste die bestaat wint.
FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "C:/Windows/Fonts/arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)

ICNS_SIZES = ((16, 1), (16, 2), (32, 1), (32, 2), (128, 1), (128, 2), (256, 1), (256, 2), (512, 1), (512, 2))
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def load_font(size: int):
    for candidate in FONT_CANDIDATES:
        if os.path.exists(candidate):
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    # Pillow heeft een eigen letter; geen vet, maar wel altijd iets.
    return ImageFont.load_default(size=size)


def diagonal_gradient(size: int) -> Image.Image:
    """Het verloop van de CSS-gradiënt: licht linksboven, donker rechtsonder.

    De kleur loopt langs de diagonaal, dus elke kleur is één lijn van linksboven
    naar rechtsonder. Dat tekent sneller en preciezer dan het beeld punt voor
    punt vullen, en een lichte vervaging haalt de banding eruit.
    """
    image = Image.new("RGB", (size, size))
    draw = ImageDraw.Draw(image)
    steps = 2 * size - 1
    for step in range(steps):
        ratio = step / (steps - 1)
        color = tuple(round(a + (b - a) * ratio) for a, b in zip(TOP, BOTTOM))
        if step < size:
            draw.line([(0, step), (step, 0)], fill=color)
        else:
            offset = step - (size - 1)
            draw.line([(size - 1, offset), (offset, size - 1)], fill=color)
    return image.filter(ImageFilter.GaussianBlur(max(0.6, size / 300)))


def render(size: int) -> Image.Image:
    """Het icoon op ``size`` bij ``size`` pixels."""
    margin = round(size * MARGIN / CANVAS)
    radius = round(size * RADIUS / CANVAS)
    box = [margin, margin, size - margin - 1, size - margin - 1]

    icon = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=radius, fill=255)
    icon.paste(diagonal_gradient(size), (0, 0), mask)

    draw = ImageDraw.Draw(icon)
    # Een lichte rand binnen de vorm, net als de glans op het merkteken.
    draw.rounded_rectangle(
        box, radius=radius, outline=(255, 255, 255, 46), width=max(1, round(size / 128))
    )

    font = load_font(round(size * 0.38))
    left, top, right, bottom = draw.textbbox((0, 0), "FL", font=font)
    draw.text(
        ((size - (right - left)) / 2 - left, (size - (bottom - top)) / 2 - top),
        "FL",
        font=font,
        fill=INK,
    )
    return icon


def make_png(out: Path) -> None:
    render(CANVAS).save(out)
    print(f"icon: {out}")


def make_icns(out: Path) -> None:
    if not subprocess.run(["which", "iconutil"], capture_output=True).returncode == 0:
        print("iconutil ontbreekt; de .icns wordt overgeslagen (alleen macOS)")
        return
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "icon.iconset"
        iconset.mkdir()
        for base, scale in ICNS_SIZES:
            name = f"icon_{base}x{base}{'@2x' if scale == 2 else ''}.png"
            render(base * scale).save(iconset / name)
        subprocess.run(
            ["iconutil", "-c", "icns", str(iconset), "-o", str(out)],
            check=True,
        )
    print(f"icon: {out}")


def make_ico(out: Path) -> None:
    render(max(ICO_SIZES)).save(out, format="ICO", sizes=[(s, s) for s in ICO_SIZES])
    print(f"icon: {out}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Teken het icoon van FLP Scanner.")
    parser.add_argument("--out", default=str(HERE), help="map voor de icoonbestanden")
    parser.add_argument("--png-only", action="store_true", help="alleen de PNG van 1024x1024")
    args = parser.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    make_png(out / "icon-1024.png")
    if not args.png_only:
        make_ico(out / "FLPScanner.ico")
        make_icns(out / "FLPScanner.icns")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
