"""Waar de bestanden van de app staan, ook als hij als pakket draait.

In een pakket van PyInstaller staat de broncode niet meer als losse bestanden op
schijf: ``__file__`` wijst dan naar de eenmalig uitgepakte map (``sys._MEIPASS``)
in plaats van naar de map waarin dit bestand is geschreven. Alles wat de app van
schijf leest en bij de app hoort — de web-UI, het icoon — moet via deze helper
gaan, anders kan een pakket zijn eigen interface niet vinden.
"""

from __future__ import annotations

import os
import sys


def is_frozen() -> bool:
    """Draait deze code uit een pakket in plaats van uit de map met bestanden?"""
    return bool(getattr(sys, "frozen", False))


def base_dir() -> str:
    """De map waarin de bestanden van de app staan.

    In een pakket is dat ``sys._MEIPASS``: bij één uitvoerbaar bestand de map
    waarin het tijdelijk is uitgepakt, bij een ``.app`` de map ``Contents/
    Frameworks``. Ontbreekt die (een andere manier van inpakken), dan is de map
    van het uitvoerbare bestand de beste gok.
    """
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return str(meipass)
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def source_dir() -> str:
    """De map waarin de broncode van deze app hoort te staan.

    Voor het scanproces, dat buiten een pakket als los script wordt gestart.
    Anders dan :func:`base_dir` wijst dit ook in een pakket naar de map van de
    broncode, zodat het opstarten van dat proces daarop kan letten.
    """
    return os.path.dirname(os.path.abspath(__file__))


def resource(name: str) -> str:
    """Het pad van een bestand of map die bij de app hoort (bijvoorbeeld ``web``)."""
    return os.path.join(base_dir(), name)
