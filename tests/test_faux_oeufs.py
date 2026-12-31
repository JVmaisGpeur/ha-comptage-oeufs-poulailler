"""Faux œufs (1.4.0) : calcul, consigne donnée à l'IA et textes (fonctions pures).

Se lance avec pytest, ou seul : python tests/test_faux_oeufs.py
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import re
import sys
import types

DOSSIER = pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "comptage_oeufs_poulailler"
CLES = ("not_collected", "fake_set", "fake_sync", "fake_missing", "fake_changed", "prompt_fake", "field_eggs_fake")


def _module(nom):
    paquet = types.ModuleType("cop")
    paquet.__path__ = [str(DOSSIER)]
    sys.modules["cop"] = paquet
    for n in ("const", "logic", "i18n"):
        spec = importlib.util.spec_from_file_location(f"cop.{n}", DOSSIER / f"{n}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[f"cop.{n}"] = module
        spec.loader.exec_module(module)
    return sys.modules[f"cop.{nom}"]


def test_vrais_oeufs():
    real_eggs = _module("logic").real_eggs
    assert real_eggs(3, 0) == 3
    assert real_eggs(3, 2) == 1
    assert real_eggs(2, 2) == 0
    assert real_eggs(1, 2) == 0  # un faux œuf caché : jamais de nombre négatif


def test_changement_du_nombre():
    apres = _module("logic").after_fake_change
    # Deux faux œufs ajoutés dans des pondoirs vides, ou avec un vrai œuf déjà connu
    assert apres(0, 2, 2, 0) == "set"
    assert apres(0, 2, 3, 1) == "set"
    # Ils étaient déjà là et avaient été comptés comme de vrais œufs
    assert apres(0, 2, 2, 2) == "set"
    # Un œuf pondu entre-temps, en plus des faux
    assert apres(0, 2, 3, 0) == "count"
    # Pas encore posés
    assert apres(0, 2, 0, 0) == "wait"
    # Retirés, ou pas encore retirés : rien n'est compté comme pondu
    assert apres(2, 0, 0, 0) == "set"
    assert apres(2, 0, 2, 0) == "set"


def test_consigne():
    logic, i18n = _module("logic"), _module("i18n")
    assert logic.build_prompt("{pondoirs} nids", 3) == "3 nids"
    note = i18n.text("fr", "prompt_fake", n=2)
    # La note s'ajoute aussi à une consigne personnalisée
    assert logic.build_prompt("Ma consigne. ", 3, note) == f"Ma consigne. {note}"
    assert "2 faux œuf(s)" in note and "ne soustrais rien" in note


def test_textes_dans_toutes_les_langues():
    textes = _module("i18n").TEXTS
    for langue, valeurs in textes.items():
        for cle in CLES:
            assert valeurs.get(cle), (langue, cle)
            attendus = set(re.findall(r"{(\w+)}", textes["en"][cle]))
            assert set(re.findall(r"{(\w+)}", valeurs[cle])) == attendus, (langue, cle)
        d = json.loads((DOSSIER / "translations" / f"{langue}.json").read_text(encoding="utf-8"))
        assert d["entity"]["number"]["faux_oeufs"]["name"], langue


def test_carte():
    js = (DOSSIER / "frontend" / "comptage-oeufs-poulailler-card.js").read_text(encoding="utf-8")
    version = json.loads((DOSSIER / "manifest.json").read_text(encoding="utf-8"))["version"]
    assert f'CARD_VERSION = "{version}"' in js and _module("const").VERSION == version
    assert js.count(" fake_hint: ") == js.count(" fake_plus: ") == len(_module("i18n").TEXTS)


if __name__ == "__main__":
    for nom, f in list(globals().items()):
        if nom.startswith("test_"):
            f()
    print("Faux œufs : OK")
