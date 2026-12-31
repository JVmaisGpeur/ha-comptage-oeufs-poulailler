"""Lecture sur iPhone (moteur de Safari) : une nouvelle lecture ne déplace ni la page ni les listes.

Lancé dans la CI ; ignoré ici si le moteur n'est pas installé.
"""

from __future__ import annotations

import pathlib
import time

import pytest

api = pytest.importorskip("playwright.sync_api")
ICI = pathlib.Path(__file__).resolve().parent
CARTE = ICI.parent / "custom_components/comptage_oeufs_poulailler/frontend/comptage-oeufs-poulailler-card.js"
SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><rect width="640" height="480" fill="#c9a"/></svg>'


@pytest.fixture
def page():
    with api.sync_playwright() as p:
        moteur = p.webkit.launch()
        vue = moteur.new_context(**p.devices["iPhone 13"]).new_page()
        vue.photos = []

        def photo(route):
            vue.photos.append(route.request.url)
            time.sleep(0.3)
            route.fulfill(content_type="image/svg+xml", body=SVG)

        vue.route("http://essai.test/**", photo)
        vue.set_content((ICI / "page_iphone.html").read_text(encoding="utf-8"))
        vue.add_script_tag(path=str(CARTE), type="module")
        vue.evaluate("pose()")
        vue.wait_for_timeout(1500)
        yield vue
        moteur.close()


def _immobile(r: dict) -> None:
    assert not r["errs"], r
    assert r["debut"] > 0 and r["mini"] == r["maxi"] == r["debut"], r


@pytest.mark.parametrize("depart", [500, 99999])
def test_la_page_ne_remonte_pas(page, depart):
    avant = len(page.photos)
    _immobile(page.evaluate(f"lecture({depart})"))
    assert len(page.photos) == avant, "photo inchangée rechargée"


def test_nouvelle_photo_a_sa_place_reservee(page):
    avant = len(page.photos)
    _immobile(page.evaluate("lecture(700, { photo: 2, oeufs: 4 })"))
    assert len(page.photos) == avant + 1
    assert page.evaluate("R().querySelector('.big').textContent") == "4"


def test_les_listes_gardent_leur_position(page):
    r = page.evaluate("""async () => {
      const q = (s) => R().querySelector(s);
      q('.scroll').scrollTop = 200; q('.journal').scrollTop = 12;
      const avant = q('.journal').scrollTop;
      await lecture(300, { oeufs: 5, lignes: 9 });
      return [q('.scroll').scrollTop, avant > 0, q('.journal').scrollTop - avant];
    }""")
    assert r == [200, True, 0]


def test_panne_passagere_garde_la_carte(page):
    _immobile(page.evaluate("lecture(500, { panne: true })"))
    assert "panne" in page.evaluate("R().querySelector('[data-part=info]').textContent")
    _immobile(page.evaluate("lecture(500, { panne: false })"))
    assert page.evaluate("R().querySelector('[data-part=info]').textContent") == ""


def test_reglage_refuse_revient(page):
    r = page.evaluate("""async () => {
      const i = R().querySelector('[data-setting=faux_oeufs]');
      E.refus = true; i.value = '9'; i.dispatchEvent(new Event('change', { bubbles: true }));
      await lecture(100);
      return [appels.length, i.isConnected, i.value];
    }""")
    assert r == [1, True, "2"]


def test_photo_agrandie_et_touche_retour(page):
    r = page.evaluate("""async () => {
      const q = (s) => R().querySelector(s), out = [];
      q('img.photo').click();
      const b = q('.lightbox .bk');
      out.push(q('.lightbox').hidden, b.textContent, getComputedStyle(b).backgroundColor, b.offsetHeight >= 48);
      await lecture(300, { oeufs: 6 });
      out.push(q('.lightbox').hidden);
      b.click();
      return [...out, q('.lightbox').hidden];
    }""")
    assert r == [False, "← Retour", "rgb(26, 115, 232)", True, False, True]
