"""Choix de l'option « noir et blanc » du sélecteur jour/nuit (fonction pure de logic.py).

Se lance avec pytest, ou seul : python tests/test_mode_nuit.py
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys
import types

DOSSIER = pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "comptage_oeufs_poulailler"


def _logic():
    paquet = types.ModuleType("cop")
    paquet.__path__ = [str(DOSSIER)]
    sys.modules["cop"] = paquet
    for nom in ("const", "logic"):
        spec = importlib.util.spec_from_file_location(f"cop.{nom}", DOSSIER / f"{nom}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[f"cop.{nom}"] = module
        spec.loader.exec_module(module)
    return sys.modules["cop.logic"]


def test_option_trouvee_automatiquement():
    night_option = _logic().night_option
    assert night_option(["auto", "color", "blackwhite"]) == "blackwhite"
    assert night_option(["Auto", "Day", "Night"]) == "Night"
    assert night_option(["auto", "colour"]) is None
    assert night_option(None) is None


def test_option_choisie():
    night_option = _logic().night_option
    assert night_option(["auto", "color", "blackwhite"], "BlackWhite") == "blackwhite"
    assert night_option(["auto", "infrared"], "infrared") == "infrared"
    assert night_option(["auto", "color"], "infrared") is None


if __name__ == "__main__":
    test_option_trouvee_automatiquement()
    test_option_choisie()
    print("Mode nuit : OK")
