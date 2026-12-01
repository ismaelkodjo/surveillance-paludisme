"""Contrôle : la page web (web/index.html) affiche les mêmes chiffres que l'application Streamlit.

Pour plusieurs combinaisons de filtres, le script :
1. exécute le code de calcul JavaScript de la page avec Node.js ;
2. exécute app.py avec streamlit.testing (AppTest), page par page, avec les mêmes filtres ;
3. compare les indicateurs (cartes), les tableaux et les séries des graphiques.

Les cartes sont comparées au format affiché (ex. « 50,8 % ») ; les tableaux et les
graphiques à la précision du calcul (écart relatif < 1e-9).
Le filtre de période de la page web se fait au mois : les périodes testées sont
donc des mois entiers.

Usage : python scripts/verification_page_web.py   (environ 3 à 5 minutes)
"""
from __future__ import annotations

import base64
import datetime as dt
import importlib.util
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest

RACINE = Path(__file__).resolve().parents[1]
APP = RACINE / "app.py"
sys.path.insert(0, str(RACINE / "tests"))
from test_app import GABARIT  # noqa: E402

spec = importlib.util.spec_from_file_location("page_web", RACINE / "scripts" / "page_web.py")
page_web = importlib.util.module_from_spec(spec)
spec.loader.exec_module(page_web)

warnings.filterwarnings("ignore")
D, META = page_web.donnees()
TOUS = {"districts": META["districts"], "tranches": META["tranches"], "sexes": META["sexes"]}

# (nom, premier mois, dernier mois, districts, tranches, sexes) ; None = toutes les valeurs
CAS = [
    ("sans filtre", "2023-01", "2025-12", None, None, None),
    ("Mokéla, 0-4 ans, juil.-sept. 2024", "2024-07", "2024-09", ["Mokéla"], ["0-4 ans"], None),
    ("Bandiala et Sikoura, 5 ans et +, femmes, 1er sem. 2025", "2025-01", "2025-06",
     ["Bandiala", "Sikoura"], ["5-14 ans", "15 ans et +"], ["Féminin"]),
    ("hommes et sexe non renseigné, 2024", "2024-01", "2024-12", None, None, ["Masculin", "Non renseigné"]),
]


# --------------------------------------------------------------------------- #
# Calcul JavaScript (Node.js)
# --------------------------------------------------------------------------- #
def filtre_js(c) -> dict:
    _, p0, p1, d, t, s = c
    idx = lambda val, tous: [tous.index(v) for v in (val or tous)]  # noqa: E731
    return {"m0": META["mois"].index(p0), "m1": META["mois"].index(p1),
            "d": idx(d, META["districts"]), "t": idx(t, META["tranches"]), "s": idx(s, META["sexes"])}


def resultats_js() -> list[dict]:
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node.js est nécessaire pour exécuter le code de la page.")
    js = (f"const D={json.dumps(D)};const META={json.dumps(META, ensure_ascii=False)};{page_web.CALC}\n"
          f"const F={json.dumps([filtre_js(c) for c in CAS])};\n"
          "console.log(JSON.stringify(F.map(calculer)));")
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(js)
    try:
        sortie = subprocess.run([node, f.name], capture_output=True, text=True, check=True, encoding="utf-8")
    finally:
        Path(f.name).unlink()
    return json.loads(sortie.stdout)


# --------------------------------------------------------------------------- #
# Application Streamlit (AppTest)
# --------------------------------------------------------------------------- #
def lancer(c, page: str, radio: str | None = None) -> AppTest:
    _, p0, p1, d, t, s = c
    debut = dt.date.fromisoformat(p0 + "-01")
    fin = (pd.Timestamp(p1 + "-01") + pd.offsets.MonthEnd(0)).date()
    at = AppTest.from_string(GABARIT.format(racine=str(RACINE), page=page, app=str(APP)), default_timeout=180)
    at.run()
    if (p0, p1) != ("2023-01", "2025-12"):
        at.sidebar.date_input[0].set_value((debut, fin)).run()
    for k, val in enumerate((d, t, s)):
        if val is not None:
            at.sidebar.multiselect[k].set_value(val).run()
    if radio is not None:
        at.radio[0].set_value(radio).run()
    assert not at.exception, at.exception
    return at


def figures(at: AppTest) -> list[dict]:
    return [json.loads(e.proto.spec) for e in at.get("plotly_chart")]


def valeurs(v):
    """Tableau d'une trace Plotly (listes ou tableaux binaires base64 de Plotly 6)."""
    if isinstance(v, dict) and "bdata" in v:
        a = np.frombuffer(base64.b64decode(v["bdata"]), dtype=np.dtype(v["dtype"]))
        if "shape" in v:   # « 6, 36 » ou [6, 36]
            forme = v["shape"]
            a = a.reshape([int(x) for x in (forme.split(",") if isinstance(forme, str) else forme)])
        return a
    return np.asarray(v, dtype=object)


# --------------------------------------------------------------------------- #
# Comparaison
# --------------------------------------------------------------------------- #
class Bilan:
    def __init__(self):
        self.n = 0
        self.ecarts: list[str] = []

    def egal(self, nom: str, attendu, obtenu) -> None:
        a = list(np.ravel(np.asarray(attendu, dtype=object)))
        b = list(np.ravel(np.asarray(obtenu, dtype=object)))
        if len(a) != len(b):
            self.n += 1
            self.ecarts.append(f"{nom} : {len(a)} valeurs (Streamlit) contre {len(b)} (page web)")
            return
        for k, (x, y) in enumerate(zip(a, b)):
            self.n += 1
            if not meme_valeur(x, y):
                self.ecarts.append(f"{nom}[{k}] : Streamlit={x!r} page web={y!r}")


def manquant(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NaT


def meme_valeur(x, y) -> bool:
    if manquant(x) or manquant(y):
        return manquant(x) and manquant(y)
    if isinstance(x, (str, pd.Timestamp, dt.date, np.datetime64)) or isinstance(y, str):
        sx, sy = str(x), str(y)
        if DATE.match(sx) and DATE.match(sy):   # « 2024-07-01T00:00:00 » et « 2024-07-01 »
            return sx[:10] == sy[:10]
        return sx == sy
    return math.isclose(float(x), float(y), rel_tol=1e-9, abs_tol=1e-9)


DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def fmt_pct(v, dec=1):   # copies de app.py
    return "n.d." if manquant(v) else f"{v:.{dec}f} %".replace(".", ",")


def fmt_nb(v, dec=0):
    return "n.d." if manquant(v) else f"{v:,.{dec}f}".replace(",", " ").replace(".", ",")


def metriques(at: AppTest) -> list[str]:
    return [m.value for m in at.metric]


def verifier_cas(c, R: dict, b: Bilan) -> None:
    nom = c[0]
    dist = lambda k: META["districts"][k]  # noqa: E731

    # Vue d'ensemble -----------------------------------------------------------
    at = lancer(c, "")
    v = R["vue"]
    b.egal(f"{nom} / vue / cartes", metriques(at), [
        fmt_nb(v["suspects"]), fmt_nb(v["confirmes"]), fmt_nb(v["incidence"], 2), fmt_pct(v["positivite"]),
        fmt_pct(v["tauxTest"]), fmt_pct(v["pctGraves"]), fmt_pct(v["letalite"]), fmt_pct(v["moins5"]),
        fmt_pct(v["enceintes"]), fmt_pct(v["hospit"])])
    note = any("Filtre âge/sexe actif" in x.value for x in at.caption)
    b.egal(f"{nom} / vue / note population", [note], [v["filtreDemo"] and v["typePop"] == "totale"])
    fig = figures(at)[0]["data"]
    h = v["hebdo"]
    b.egal(f"{nom} / vue / semaines", valeurs(fig[0]["x"]), [x["debut"] for x in h])
    b.egal(f"{nom} / vue / cas hebdo", valeurs(fig[0]["y"]), [x["cas"] for x in h])
    b.egal(f"{nom} / vue / seuil", valeurs(fig[1]["y"]), [x["seuil"] for x in h])
    b.egal(f"{nom} / vue / alertes", valeurs(fig[2]["x"]), [x["debut"] for x in h if x["alerte"]])
    al = [x for x in h if x["alerte"]]
    if al:
        t = at.dataframe[0].value
        b.egal(f"{nom} / vue / tableau alertes", t[["semaine", "cas", "seuil", "depassement"]].to_numpy(),
               [[f"S{x['semaine']:02d}-{x['annee']}", x["cas"], x["seuil"], (x["cas"] / x["seuil"] - 1) * 100] for x in al])

    # Districts ----------------------------------------------------------------
    at = lancer(c, "districts")
    t = at.dataframe[0].value
    b.egal(f"{nom} / districts / tableau", t.to_numpy(), [[
        dist(x["d"]), x["population"], x["suspects"], x["confirmes"], x["incidence"], x["tauxTest"],
        x["positivite"], x["pctGraves"], x["letalite"], x["moins5"], x["hospit"]] for x in R["districts"]])

    # Cas graves ---------------------------------------------------------------
    at = lancer(c, "graves")
    g = R["graves"]
    b.egal(f"{nom} / graves / cartes", metriques(at),
           [fmt_nb(g["nb"]), fmt_nb(g["deces"]), fmt_pct(g["letalite"]), fmt_pct(g["hospit"])])
    if g["nb"]:
        f = figures(at)
        b.egal(f"{nom} / graves / mois", valeurs(f[0]["data"][0]["x"]), [META["mois"][x["m"]] + "-01" for x in g["mensuel"]])
        b.egal(f"{nom} / graves / cas graves par mois", valeurs(f[0]["data"][0]["y"]), [x["g"] for x in g["mensuel"]])
        b.egal(f"{nom} / graves / décès par mois", valeurs(f[0]["data"][1]["y"]), [x["deces"] for x in g["mensuel"]])
        sig_st = dict(zip(valeurs(f[1]["data"][0]["y"]), valeurs(f[1]["data"][0]["x"])))
        b.egal(f"{nom} / graves / signes", sorted(sig_st.items()), sorted((x["signe"], x["n"]) for x in g["signes"]))
        b.egal(f"{nom} / graves / létalité par âge", np.column_stack([valeurs(f[2]["data"][0]["x"]), valeurs(f[2]["data"][0]["y"])]),
               [[META["tranches"][x["t"]], x["letalite"]] for x in g["tranches"]])
        t = at.dataframe[0].value
        b.egal(f"{nom} / graves / tableau", t[["district", "pct_graves", "letalite_graves", "cas_graves", "deces"]].to_numpy(),
               [[dist(x["d"]), x["pctGraves"], x["letalite"], x["g"], x["deces"]] for x in g["districts"]])

    # Pluviométrie -------------------------------------------------------------
    at = lancer(c, "pluviometrie")
    p = R["pluie"]
    f = figures(at)
    b.egal(f"{nom} / pluie / pluie mensuelle", valeurs(f[0]["data"][0]["y"]), [x["pluie"] for x in p["serie"]])
    b.egal(f"{nom} / pluie / cas mensuels", valeurs(f[0]["data"][1]["y"]), [x["cas"] for x in p["serie"]])
    t = at.dataframe[0].value
    b.egal(f"{nom} / pluie / corrélations", t[["Pearson r", "Spearman ρ", "n"]].to_numpy(),
           [[x["pearson"], x["spearman"], x["n"]] for x in p["correlations"]])
    # nuage (décalage 1, affiché par défaut) : un tracé par district
    for tr in f[1]["data"]:
        k = META["districts"].index(tr["name"])
        pts = [x for x in p["points"] if x["d"] == k]
        b.egal(f"{nom} / pluie / nuage {tr['name']}", np.column_stack([valeurs(tr["x"]), valeurs(tr["y"])]),
               [[x["lag"][1], x["incidence"]] for x in pts])

    # Intrants -----------------------------------------------------------------
    it = R["intrants"]
    for produit in ("TDR", "ACT"):
        at = lancer(c, "intrants", radio=None if produit == "TDR" else produit)
        b.egal(f"{nom} / intrants / cartes", metriques(at), [
            fmt_nb(it["tdr"]), fmt_nb(it["act"]), f"{it['nbRuptTdr']} / {it['nb']}", f"{it['nbRuptAct']} / {it['nb']}"])
        f = figures(at)
        b.egal(f"{nom} / intrants / carte {produit}", valeurs(f[0]["data"][0]["z"]), it["carte"][produit])
        b.egal(f"{nom} / intrants / carte {produit} lignes", valeurs(f[0]["data"][0]["y"]), [dist(d) for d in it["districts"]])
        b.egal(f"{nom} / intrants / carte {produit} colonnes", valeurs(f[0]["data"][0]["x"]), [META["mois"][m] for m in it["mois"]])
    b.egal(f"{nom} / intrants / stock TDR", valeurs(f[1]["data"][0]["y"]), [x["tdr"] for x in it["stock"]])
    b.egal(f"{nom} / intrants / stock ACT", valeurs(f[1]["data"][1]["y"]), [x["act"] for x in it["stock"]])
    b.egal(f"{nom} / intrants / taux de test selon rupture",
           np.column_stack([valeurs(f[2]["data"][0]["x"]), valeurs(f[2]["data"][0]["y"])]),
           [[x["groupe"], x["moyenne"]] for x in it["comparaison"]])
    t = at.dataframe[0].value
    b.egal(f"{nom} / intrants / détail", t.to_numpy(),
           [[META["mois"][r["m"]], dist(r["d"]), r["rt"], r["ra"], r["st"], r["sa"]] for r in it["detail"]])


if __name__ == "__main__":
    js = resultats_js()
    bilan = Bilan()
    for c, R in zip(CAS, js):
        avant = len(bilan.ecarts), bilan.n
        verifier_cas(c, R, bilan)
        print(f"{c[0]} : {bilan.n - avant[1]} valeurs comparées, {len(bilan.ecarts) - avant[0]} écart(s)", flush=True)
    for e in bilan.ecarts[:40]:
        print("  ÉCART", e)
    print(f"\nPage web / application Streamlit : {len(CAS)} combinaisons de filtres, "
          f"{bilan.n} valeurs comparées, {len(bilan.ecarts)} écart(s).")
    if bilan.ecarts:
        raise SystemExit(1)
