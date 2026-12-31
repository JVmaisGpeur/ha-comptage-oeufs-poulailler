"""Scénarios réels dans Home Assistant (lancés par le CI, job home-assistant)."""

from __future__ import annotations

import pathlib
from types import SimpleNamespace

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.core import SupportsResponse  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402
from homeassistant.setup import async_setup_component  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

DOMAIN = "comptage_oeufs_poulailler"
PHOTO = {"contenu": b"photo"}
COMPONENTS = str(pathlib.Path(__file__).resolve().parent.parent / "custom_components")


@pytest.fixture(autouse=True)
def auto_enable(enable_custom_integrations, hass):
    import custom_components
    from homeassistant import loader

    if COMPONENTS not in list(custom_components.__path__):
        custom_components.__path__.append(COMPONENTS)
    hass.data.pop(loader.DATA_CUSTOM_COMPONENTS, None)
    yield


@pytest.fixture
def ia(hass):
    """Fausse IA : répond le nombre d'œufs visibles choisi par le test et garde les demandes reçues."""
    etat = SimpleNamespace(oeufs=0, poule=False, demandes=[], pendant=None)

    async def repondre(call):
        etat.demandes.append(dict(call.data))
        if etat.pendant:
            etat.pendant()
        return {"data": {"eggs": etat.oeufs, "hen_present": etat.poule}}

    hass.services.async_register("ai_task", "generate_data", repondre, supports_response=SupportsResponse.ONLY)
    return etat


async def installer(hass, monkeypatch, tmp_path, hass_storage, donnees=None, options=None):
    hass.config.media_dirs = {"local": str(tmp_path)}
    hass.config.language = "fr"
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(domain=DOMAIN, title="Exemple", data={"camera": "camera.exemple", **(options or {})})
    if donnees is not None:
        hass_storage[f"{DOMAIN}.{entry.entry_id}"] = {"version": 1, "key": f"{DOMAIN}.{entry.entry_id}", "data": donnees}
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id), entry.reason
    await hass.async_block_till_done()
    from homeassistant.util import dt as dt_util  # noqa: F401
    import custom_components.comptage_oeufs_poulailler.manager as module

    async def image(*_a, **_k):
        return SimpleNamespace(content=PHOTO["contenu"])

    async def attendre(_s):
        return None

    monkeypatch.setattr(module.camera, "async_get_image", image)
    monkeypatch.setattr(module, "asyncio", SimpleNamespace(sleep=attendre, timeout=module.asyncio.timeout, Lock=module.asyncio.Lock))
    return entry, entry.runtime_data


def entite(hass, entry, cle, domaine="number"):
    return er.async_get(hass).async_get_entity_id(domaine, DOMAIN, f"{entry.entry_id}_{cle}")


async def regler(hass, entry, n):
    await hass.services.async_call(
        "number", "set_value", {"entity_id": entite(hass, entry, "faux_oeufs"), "value": n}, blocking=True
    )
    await hass.async_block_till_done()


async def compter(hass, manager, ia, oeufs, poule=False):
    ia.oeufs, ia.poule = oeufs, poule
    await manager.async_count("manual")
    await hass.async_block_till_done()
    return manager.data["today"], manager.data["baseline"]


@pytest.mark.parametrize("verifier", [True, False])
async def test_faux_oeufs(hass, monkeypatch, tmp_path, hass_storage, ia, verifier):
    entry, manager = await installer(hass, monkeypatch, tmp_path, hass_storage)
    manager.async_set_setting("verify", verifier)
    assert hass.states.get(entite(hass, entry, "faux_oeufs")).state == "0"
    assert await compter(hass, manager, ia, 0) == (0, 0)
    assert "faux" not in ia.demandes[-1]["instructions"]

    # Deux faux œufs posés : rien n'est compté comme pondu
    await regler(hass, entry, 2)
    assert await compter(hass, manager, ia, 2) == (0, 0)
    assert "2 faux œuf(s)" in ia.demandes[-1]["instructions"]
    assert "faux œufs compris" in ia.demandes[-1]["structure"]["eggs"]["description"]

    # Un vrai œuf, puis deux de plus
    assert await compter(hass, manager, ia, 3) == (1, 1)
    assert await compter(hass, manager, ia, 5) == (3, 3)
    assert hass.states.get(entite(hass, entry, "oeufs_dans_les_pondoirs", "sensor")).state == "3"
    assert manager.data["events"][0]["faux"] == 2

    # Ramassage : les faux œufs restent
    assert await compter(hass, manager, ia, 2) == (3, 0)
    # Un faux œuf caché dans la paille : pas de nombre négatif, rien de compté à son retour
    assert await compter(hass, manager, ia, 1) == (3, 0)
    assert await compter(hass, manager, ia, 2) == (3, 0)
    # Faux œufs retirés
    await regler(hass, entry, 0)
    assert await compter(hass, manager, ia, 0) == (3, 0)
    assert await compter(hass, manager, ia, 1) == (4, 1)


async def test_faux_oeufs_deja_la(hass, monkeypatch, tmp_path, hass_storage, ia):
    """Faux œufs déjà vus comme de vrais œufs avant le réglage : ils sortent du compte des pondoirs."""
    entry, manager = await installer(hass, monkeypatch, tmp_path, hass_storage)
    assert await compter(hass, manager, ia, 2) == (0, 2)
    await regler(hass, entry, 2)
    assert await compter(hass, manager, ia, 2) == (0, 0)
    # Réglés avant d'être posés : on attend qu'ils soient tous là
    await regler(hass, entry, 4)
    assert await compter(hass, manager, ia, 2) == (0, 0)
    assert manager.data["fake_from"] == 2
    assert await compter(hass, manager, ia, 4) == (0, 0)
    assert manager.data["fake_from"] is None
    # Un œuf pondu avant la première lecture qui suit le changement
    await regler(hass, entry, 5)
    assert await compter(hass, manager, ia, 6) == (1, 1)


async def test_poule_et_changement_pendant_la_lecture(hass, monkeypatch, tmp_path, hass_storage, ia):
    entry, manager = await installer(hass, monkeypatch, tmp_path, hass_storage)
    await regler(hass, entry, 1)
    await compter(hass, manager, ia, 1)
    assert await compter(hass, manager, ia, 3) == (2, 2)
    # Une poule cache un vrai œuf et le faux
    assert await compter(hass, manager, ia, 1, poule=True) == (2, 2)
    # Nombre changé pendant que l'IA répond : la lecture ne compte pas
    ia.pendant = lambda: manager.async_set_fake(2)
    assert await compter(hass, manager, ia, 4) == (2, 2)
    ia.pendant = None
    assert await compter(hass, manager, ia, 4) == (2, 2)


async def test_consigne_personnalisee(hass, monkeypatch, tmp_path, hass_storage, ia):
    entry, manager = await installer(hass, monkeypatch, tmp_path, hass_storage, options={"prompt": "Ma consigne."})
    await regler(hass, entry, 3)
    await compter(hass, manager, ia, 3)
    assert ia.demandes[-1]["instructions"].startswith("Ma consigne. Attention : 3 faux œuf(s)")


async def test_mise_a_jour_depuis_1_3_et_suppression(hass, monkeypatch, tmp_path, hass_storage, ia):
    """Données de la 1.3.0 gardées, 0 faux œuf ; à la suppression, il ne reste rien."""
    from homeassistant.util import dt as dt_util

    jour = dt_util.now().date().isoformat()
    ancien = {
        "history": {jour: 2, "2026-01-05": 4}, "today_date": jour, "today": 2, "baseline": 1, "auto": False, "verify": True,
        "start": "09:00:00", "end": "18:00:00", "interval": 20, "delay": 1, "events": [], "journal": [],
        "last_reading": {"time": dt_util.now().isoformat(), "eggs": 1, "hen": False}, "last_egg": None, "imported": True,
    }
    entry, manager = await installer(hass, monkeypatch, tmp_path, hass_storage, donnees=ancien)
    assert manager.fake == 0 and manager.data["history"]["2026-01-05"] == 4 and manager.interval == 20
    assert await compter(hass, manager, ia, 2) == (3, 2)
    dossier = manager.media_root
    assert dossier.exists()
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert f"{DOMAIN}.{entry.entry_id}" not in hass_storage
    assert not dossier.exists()
    assert not er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)


@pytest.mark.parametrize("verifier", [True, False])
async def test_oeufs_ramasses_photo_inchangee(hass, monkeypatch, tmp_path, hass_storage, ia, verifier):
    """« Œufs ramassés » puis photo jugée inchangée : l'ancienne lecture n'est pas comptée une 2e fois."""
    entry, manager = await installer(hass, monkeypatch, tmp_path, hass_storage)
    import custom_components.comptage_oeufs_poulailler.manager as module

    monkeypatch.setattr(module, "thumbnail", lambda contenu: contenu)
    monkeypatch.setitem(PHOTO, "contenu", bytes([10] * 100))
    manager.async_set_setting("verify", verifier)

    async def auto(oeufs):
        ia.oeufs = oeufs
        avant = len(ia.demandes)
        await manager.async_count("auto")
        await hass.async_block_till_done()
        return manager.data["today"], manager.data["baseline"], len(ia.demandes) - avant

    async def ramasser():
        bouton = entite(hass, entry, "oeufs_ramasses", "button")
        await hass.services.async_call("button", "press", {"entity_id": bouton}, blocking=True)

    await auto(0)
    monkeypatch.setitem(PHOTO, "contenu", bytes([10] * 90 + [200] * 10))
    assert (await auto(3))[:2] == (3, 3)
    assert await auto(3) == (3, 3, 0)  # image inchangée : IA non sollicitée

    # Œufs vraiment ramassés, mais la photo a trop peu changé pour s'en apercevoir
    await ramasser()
    assert manager.data["baseline"] == 0
    assert await auto(0) == (3, 0, 1)

    # Ramassage indiqué avant de prendre les œufs : même photo, mêmes œufs
    assert (await compter(hass, manager, ia, 3)) == (6, 3)
    await ramasser()
    assert (await auto(3))[:2] == (6, 3)
    assert (await compter(hass, manager, ia, 0)) == (6, 0)

    # Autant d'œufs qu'avant, mais photo différente : ce sont de nouveaux œufs
    assert (await compter(hass, manager, ia, 1)) == (7, 1)
    await ramasser()
    monkeypatch.setitem(PHOTO, "contenu", bytes([10] * 60 + [200] * 40))
    assert (await auto(1))[:2] == (8, 1)
