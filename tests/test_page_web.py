"""Version web légère (web/index.html) : page à jour et chiffres identiques à l'application.

Le contrôle complet (4 combinaisons de filtres, environ 2 min 30) est
scripts/verification_page_web.py ; ici on n'en exécute qu'une combinaison.
"""
import importlib.util
import shutil
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]


def _module(nom):
    spec = importlib.util.spec_from_file_location(nom, RACINE / "scripts" / f"{nom}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_page_a_jour():
    page_web = _module("page_web")
    attendu = page_web.page(*page_web.donnees())
    actuel = (RACINE / "web" / "index.html").read_text(encoding="utf-8")
    assert actuel == attendu, "web/index.html n'est pas à jour : lancer python scripts/page_web.py"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js absent")
def test_chiffres_identiques_a_streamlit():
    v = _module("verification_page_web")
    cas = v.CAS[1]   # période, district et tranche d'âge restreints
    v.CAS = [cas]
    bilan = v.Bilan()
    v.verifier_cas(cas, v.resultats_js()[0], bilan)
    assert bilan.n > 100
    assert not bilan.ecarts, bilan.ecarts[:10]
