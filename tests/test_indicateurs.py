import numpy as np
import pandas as pd
import pytest

from src import indicateurs as ind


@pytest.fixture
def cas():
    """10 consultations construites à la main.

    - 8 testées (7 TDR + 1 GE), 2 non testées
    - 5 positives : 3 simples, 2 graves (dont 1 décès, 2 hospitalisés)
    - parmi les positives : 2 enfants <5 ans, 1 femme enceinte
    """
    lignes = [
        # test, résultat, classification, issue, hosp, tranche, enceinte
        ("TDR", "Positif", "Paludisme simple", "Guéri", "non", "0-4 ans", "non"),
        ("TDR", "Positif", "Paludisme simple", "Guéri", "non", "0-4 ans", "non"),
        ("TDR", "Positif", "Paludisme simple", "Guéri", "non", "15 ans et +", "oui"),
        ("TDR", "Positif", "Paludisme grave", "Décédé", "oui", "5-14 ans", "non"),
        ("Goutte épaisse", "Positif", "Paludisme grave", "Guéri", "oui", "15 ans et +", "non"),
        ("TDR", "Négatif", "Non paludisme", "Non applicable", "non", "0-4 ans", "non"),
        ("TDR", "Négatif", "Non paludisme", "Non applicable", "non", "0-4 ans", "non"),
        ("TDR", "Négatif", "Non paludisme", "Non applicable", "non", "5-14 ans", "non"),
        ("Aucun", "Non testé", "Cas suspect non testé", "Non applicable", "non", "0-4 ans", "non"),
        ("Aucun", "Non testé", "Cas suspect non testé", "Non applicable", "non", "0-4 ans", "non"),
    ]
    df = pd.DataFrame(lignes, columns=["test_realise", "resultat_test", "classification",
                                       "issue", "hospitalise", "tranche_age", "femme_enceinte"])
    df["district"] = ["A"] * 6 + ["B"] * 4
    return df


def test_taux_test(cas):
    assert ind.taux_test(cas) == pytest.approx(80.0)


def test_taux_positivite(cas):
    assert ind.taux_positivite(cas) == pytest.approx(5 / 8 * 100)


def test_pct_graves(cas):
    assert ind.pct_cas_graves(cas) == pytest.approx(40.0)


def test_letalite(cas):
    assert ind.letalite(cas) == pytest.approx(50.0)
    assert ind.letalite(cas, parmi="confirmes") == pytest.approx(20.0)


def test_pct_moins_5_ans(cas):
    assert ind.pct_moins_5_ans(cas) == pytest.approx(40.0)


def test_pct_femmes_enceintes(cas):
    assert ind.pct_femmes_enceintes(cas) == pytest.approx(20.0)


def test_taux_hospitalisation(cas):
    assert ind.taux_hospitalisation(cas) == pytest.approx(40.0)


def test_denominateur_nul_renvoie_nan(cas):
    vide = cas.iloc[0:0]
    for f in (ind.taux_test, ind.taux_positivite, ind.pct_cas_graves, ind.letalite):
        assert np.isnan(f(vide))


def test_incidence():
    assert ind.incidence_pour_1000(50, 10_000) == pytest.approx(5.0)
    assert np.isnan(ind.incidence_pour_1000(5, 0))


@pytest.fixture
def mensuel():
    return pd.DataFrame({
        "district": ["A", "A", "B", "B"],
        "population": [1000, 1200, 4000, 4000],
        "jours_rupture_tdr": [0, 3, 2, 0],
        "jours_rupture_act": [1, 0, 0, 5],
    })


def test_population_moyenne(mensuel):
    assert ind.population_moyenne(mensuel) == pytest.approx(1100 + 4000)
    assert ind.population_moyenne(mensuel, ["B"]) == pytest.approx(4000)


def test_incidence_par_district(cas, mensuel):
    out = ind.incidence_par_district(cas, mensuel).set_index("district")
    assert out.loc["A", "cas_confirmes"] == 5
    assert out.loc["A", "incidence_1000"] == pytest.approx(5 / 1100 * 1000)
    assert out.loc["B", "incidence_1000"] == 0


def test_jours_rupture(mensuel):
    assert ind.jours_rupture(mensuel) == {"tdr": 5, "act": 6}


def test_seuil_epidemique():
    # 2 années de référence stables (10 cas/sem), puis un pic en S10 de l'année 3
    h = pd.DataFrame([(a, w, 10) for a in (2023, 2024) for w in range(1, 53)]
                     + [(2025, w, 40 if w == 10 else 10) for w in range(1, 53)],
                     columns=["annee_epi", "semaine_epi", "cas"])
    h.loc[(h.annee_epi == 2023) & (h.semaine_epi == 9), "cas"] = 14  # un peu de variance
    out = ind.seuil_epidemique(h)
    assert out.loc[out.annee_epi == 2023, "seuil"].isna().all()
    alertes = out[out.alerte]
    assert list(zip(alertes.annee_epi, alertes.semaine_epi)) == [(2025, 10)]


def test_seuil_semaines_circulaires():
    h = pd.DataFrame([(2023, w, w) for w in range(1, 53)] + [(2024, 1, 0)],
                     columns=["annee_epi", "semaine_epi", "cas"])
    out = ind.seuil_epidemique(h, fenetre=1)
    # S1 de 2024 utilise S52, S1, S2 de 2023
    assert out.iloc[-1]["moyenne_ref"] == pytest.approx((52 + 1 + 2) / 3)


def test_spearman_monotone_non_lineaire():
    a = pd.Series([1, 2, 3, 4, 5, np.nan])
    assert ind.spearman(a, a ** 3) == pytest.approx(1.0)
    assert ind.spearman(a, -a) == pytest.approx(-1.0)
