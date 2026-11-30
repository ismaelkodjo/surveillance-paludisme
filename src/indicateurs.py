"""Indicateurs de surveillance du paludisme.

Conventions (cas = une consultation pour fièvre) :
- cas suspect  : toute consultation pour fièvre
- cas testé    : test_realise ∈ {TDR, Goutte épaisse}
- cas confirmé : resultat_test == "Positif" (paludisme simple + grave)

Toutes les fonctions renvoient NaN quand le dénominateur est nul
(ex. filtre vide dans le dashboard) au lieu de lever une erreur.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

CLASSE_GRAVE = "Paludisme grave"


def _ratio(num: float, den: float, facteur: float = 100.0) -> float:
    return float(num) / float(den) * facteur if den else np.nan


# --- Masques -------------------------------------------------------------------
def est_teste(df: pd.DataFrame) -> pd.Series:
    return df["test_realise"].isin(["TDR", "Goutte épaisse"])


def est_confirme(df: pd.DataFrame) -> pd.Series:
    return df["resultat_test"].eq("Positif")


def est_grave(df: pd.DataFrame) -> pd.Series:
    return df["classification"].eq(CLASSE_GRAVE)


def est_deces(df: pd.DataFrame) -> pd.Series:
    return df["issue"].eq("Décédé")


# --- Indicateurs sur les consultations --------------------------------------
def nb_cas_confirmes(df: pd.DataFrame) -> int:
    return int(est_confirme(df).sum())


def taux_test(df: pd.DataFrame) -> float:
    """% des cas suspects ayant bénéficié d'un test (TDR ou goutte épaisse)."""
    return _ratio(est_teste(df).sum(), len(df))


def taux_positivite(df: pd.DataFrame) -> float:
    """% de tests positifs parmi les cas testés."""
    teste = est_teste(df)
    return _ratio((teste & est_confirme(df)).sum(), teste.sum())


def pct_cas_graves(df: pd.DataFrame) -> float:
    """% de paludisme grave parmi les cas confirmés."""
    conf = est_confirme(df)
    return _ratio((conf & est_grave(df)).sum(), conf.sum())


def letalite(df: pd.DataFrame, parmi: str = "graves") -> float:
    """Létalité en % : décès / cas graves (défaut) ou / cas confirmés."""
    den = est_grave(df) if parmi == "graves" else est_confirme(df)
    return _ratio((den & est_deces(df)).sum(), den.sum())


def pct_moins_5_ans(df: pd.DataFrame) -> float:
    """% d'enfants de moins de 5 ans parmi les cas confirmés."""
    conf = est_confirme(df)
    return _ratio((conf & df["tranche_age"].eq("0-4 ans")).sum(), conf.sum())


def pct_femmes_enceintes(df: pd.DataFrame) -> float:
    """% de femmes enceintes parmi les cas confirmés."""
    conf = est_confirme(df)
    return _ratio((conf & df["femme_enceinte"].eq("oui")).sum(), conf.sum())


def taux_hospitalisation(df: pd.DataFrame) -> float:
    """% de cas confirmés hospitalisés."""
    conf = est_confirme(df)
    return _ratio((conf & df["hospitalise"].eq("oui")).sum(), conf.sum())


# --- Indicateurs avec la table mensuelle district ---------------------------
def population_moyenne(mensuel: pd.DataFrame, districts=None) -> float:
    """Population moyenne sur la période, sommée sur les districts retenus."""
    m = mensuel if districts is None else mensuel[mensuel["district"].isin(districts)]
    if m.empty:
        return np.nan
    return float(m.groupby("district")["population"].mean().sum())


def incidence_pour_1000(nb_cas: float, population: float) -> float:
    """Incidence = cas confirmés / population × 1 000."""
    if not population or pd.isna(population):
        return np.nan
    return float(nb_cas) / float(population) * 1000


def incidence_par_district(df: pd.DataFrame, mensuel: pd.DataFrame) -> pd.DataFrame:
    """Cas confirmés, population moyenne et incidence /1 000 par district."""
    cas = df[est_confirme(df)].groupby("district").size().rename("cas_confirmes")
    pop = mensuel.groupby("district")["population"].mean().rename("population")
    out = pd.concat([cas, pop], axis=1).fillna({"cas_confirmes": 0})
    out["incidence_1000"] = out["cas_confirmes"] / out["population"] * 1000
    return out.reset_index().rename(columns={"index": "district"})


def jours_rupture(mensuel: pd.DataFrame) -> dict[str, int]:
    """Total des jours de rupture TDR et ACT (somme district × mois)."""
    return {
        "tdr": int(mensuel["jours_rupture_tdr"].sum()),
        "act": int(mensuel["jours_rupture_act"].sum()),
    }


def tableau_indicateurs(df: pd.DataFrame, par: str | list[str]) -> pd.DataFrame:
    """Calcule les indicateurs de consultation pour chaque groupe."""
    lignes = []
    for cle, g in df.groupby(par, observed=True):
        lignes.append({
            **(dict(zip(par, cle)) if isinstance(par, list) else {par: cle}),
            "cas_suspects": len(g),
            "cas_confirmes": nb_cas_confirmes(g),
            "taux_test": taux_test(g),
            "taux_positivite": taux_positivite(g),
            "pct_graves": pct_cas_graves(g),
            "letalite_graves": letalite(g),
            "pct_moins_5_ans": pct_moins_5_ans(g),
            "taux_hospitalisation": taux_hospitalisation(g),
        })
    return pd.DataFrame(lignes)


# --- Seuil épidémique ---------------------------------------------------------
def seuil_epidemique(hebdo: pd.DataFrame, fenetre: int = 2, k: float = 2.0) -> pd.DataFrame:
    """Seuil = moyenne + k écarts-types des années précédentes.

    `hebdo` : colonnes annee_epi, semaine_epi, cas.
    Pour la semaine w de l'année A, la référence est l'ensemble des semaines
    w-fenetre … w+fenetre de toutes les années < A (avec 3 ans de données, une
    seule semaine par année antérieure donnerait un écart-type instable).
    Les semaines de la 1re année n'ont pas de seuil.
    """
    h = hebdo.copy()
    seuils, moyennes = [], []
    for a, w in zip(h["annee_epi"], h["semaine_epi"]):
        ref = h[h["annee_epi"] < a]
        # distance circulaire sur 52 semaines (S1 voisine de S52)
        d = (ref["semaine_epi"] - w).abs()
        d = np.minimum(d, 52 - d)
        valeurs = ref.loc[d <= fenetre, "cas"]
        if len(valeurs) < 2:
            moyennes.append(np.nan)
            seuils.append(np.nan)
        else:
            moyennes.append(valeurs.mean())
            seuils.append(valeurs.mean() + k * valeurs.std(ddof=1))
    h["moyenne_ref"] = moyennes
    h["seuil"] = seuils
    h["alerte"] = h["seuil"].notna() & (h["cas"] > h["seuil"])
    return h


def serie_hebdomadaire(df: pd.DataFrame) -> pd.DataFrame:
    """Cas confirmés par semaine épidémiologique ISO (toutes semaines présentes)."""
    conf = df[est_confirme(df)]
    cas = conf.groupby(["annee_epi", "semaine_epi"]).size().rename("cas")
    toutes = df[["annee_epi", "semaine_epi"]].drop_duplicates()
    out = (toutes.merge(cas.reset_index(), how="left", on=["annee_epi", "semaine_epi"])
           .fillna({"cas": 0}).sort_values(["annee_epi", "semaine_epi"]))
    out["cas"] = out["cas"].astype(int)
    # lundi de la semaine ISO, pour un axe temporel continu
    out["debut_semaine"] = pd.to_datetime(
        out["annee_epi"].astype(str) + "-W" + out["semaine_epi"].astype(str).str.zfill(2) + "-1",
        format="%G-W%V-%u")
    return out.reset_index(drop=True)


def spearman(a: pd.Series, b: pd.Series) -> float:
    """Corrélation de Spearman = Pearson sur les rangs (sans dépendre de scipy)."""
    paire = pd.concat([a, b], axis=1).dropna()
    if len(paire) < 3:
        return np.nan
    return float(paire.iloc[:, 0].rank().corr(paire.iloc[:, 1].rank()))
