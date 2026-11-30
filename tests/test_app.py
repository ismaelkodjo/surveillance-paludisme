"""Test de fumée : chaque page du dashboard s'exécute sans exception,
avec les filtres par défaut puis avec des filtres restrictifs.

AppTest.switch_page ne gère pas les pages définies par des fonctions :
on remplace st.navigation par une version qui exécute la page demandée.
"""
import datetime as dt
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"
PAGES = ["", "districts", "graves", "pluviometrie", "intrants"]
TITRES = {"": "vue d'ensemble", "districts": "Comparaison des districts",
          "graves": "Cas graves", "pluviometrie": "Pluviométrie", "intrants": "Intrants"}

GABARIT = '''
import sys
import streamlit as st
sys.path.insert(0, {racine!r})

class _Nav:
    def __init__(self, page):
        self.page = page
    def run(self):
        self.page._page()

def _navigation(pages, **kw):
    cible = {page!r}
    for p in pages:
        if p.url_path == cible or (not cible and p._default):
            return _Nav(p)
    raise KeyError(cible)

st.navigation = _navigation
code = open({app!r}, encoding="utf-8").read()
exec(compile(code, {app!r}, "exec"), {{"__file__": {app!r}, "__name__": "__main__"}})
'''


def _lancer(page: str, restreindre: bool) -> AppTest:
    script = GABARIT.format(racine=str(APP.parent), page=page, app=str(APP))
    at = AppTest.from_string(script, default_timeout=120)
    at.run()
    if restreindre:
        at.sidebar.date_input[0].set_value((dt.date(2024, 7, 1), dt.date(2024, 9, 30))).run()
        at.sidebar.multiselect[0].set_value(["Mokéla"]).run()
        at.sidebar.multiselect[1].set_value(["0-4 ans"]).run()
    return at


@pytest.mark.parametrize("restreindre", [False, True], ids=["defaut", "filtre"])
@pytest.mark.parametrize("page", PAGES, ids=["accueil", *PAGES[1:]])
def test_page_sans_erreur(page, restreindre):
    at = _lancer(page, restreindre)
    assert not at.exception, at.exception
    assert TITRES[page] in at.title[0].value
