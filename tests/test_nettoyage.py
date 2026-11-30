import numpy as np
import pandas as pd
import pytest

from src.nettoyage import (
    corriger_temperature, harmoniser_district, nettoyer, nettoyer_age,
    supprimer_doublons, tranche_depuis_age,
)


@pytest.mark.parametrize("brut,attendu", [
    ("Mokéla", "Mokéla"), (" Mokéla ", "Mokéla"), ("MOKÉLA", "Mokéla"),
    ("mokela", "Mokéla"), ("Mokela", "Mokéla"), ("  dabaro", "Dabaro"),
])
def test_harmoniser_district(brut, attendu):
    assert harmoniser_district(brut) == attendu


def test_district_inconnu_ou_vide():
    assert pd.isna(harmoniser_district("Bamako"))
    assert pd.isna(harmoniser_district(""))
    assert pd.isna(harmoniser_district(np.nan))


@pytest.mark.parametrize("t,valeur,statut", [
    (38.5, 38.5, "ok"),
    (385, 38.5, "virgule_corrigee"),
    (3.8, 38.0, "virgule_corrigee"),
    (3850, 38.5, "virgule_corrigee"),
    (48, np.nan, "aberrante"),
    (np.nan, np.nan, "manquante"),
    (34.0, 34.0, "ok"), (43.0, 43.0, "ok"),
])
def test_corriger_temperature(t, valeur, statut):
    v, s = corriger_temperature(t)
    assert s == statut
    assert (pd.isna(v) and pd.isna(valeur)) or v == pytest.approx(valeur)


def test_nettoyer_age():
    age, aberrant = nettoyer_age(pd.Series(["-2", "0", "110", "150", "", "35"]))
    assert aberrant.tolist() == [True, False, False, True, False, False]
    assert age.isna().tolist() == [True, False, False, True, True, False]


@pytest.mark.parametrize("age,tranche", [(0, "0-4 ans"), (4, "0-4 ans"), (5, "5-14 ans"),
                                         (14, "5-14 ans"), (15, "15 ans et +")])
def test_tranche_depuis_age(age, tranche):
    assert tranche_depuis_age(age) == tranche


def test_supprimer_doublons():
    df = pd.DataFrame({"_uuid": ["a", "b", "a", "c"], "_id": [1, 2, 3, 4]})
    out, n = supprimer_doublons(df)
    assert n == 1
    assert out["_id"].tolist() == [1, 2, 4]


def _ligne(**kw):
    base = dict(
        _id="1", start="", end="", today="2024-08-05", deviceid="d", _submitted_by="e",
        _submission_time="", _uuid="u1", _status="s", date_consultation="2024-08-05",
        annee="2024", mois="8", semaine_epi="32", district="Dabaro", aire_sante="AS",
        formation_sanitaire="FS", code_fs="FS001", milieu="Rural", id_patient="P1",
        age_annees="3", tranche_age="0-4 ans", sexe="Féminin", femme_enceinte="non",
        temperature_c="38.5", dort_sous_milda="oui", delai_consultation_jours="2",
        test_realise="TDR", resultat_test="Positif", espece_plasmodium="",
        classification="Paludisme simple", signe_gravite="", traitement="AL",
        hospitalise="non", issue="Guéri", _index="1",
    )
    base.update(kw)
    return base


def test_pipeline_complet():
    brut = pd.DataFrame([
        _ligne(),
        _ligne(_id="2", _index="2", district=" DABARO "),                        # doublon
        _ligne(_id="3", _uuid="u3", district="mokela", age_annees="210",
               temperature_c="385", sexe="", femme_enceinte="oui"),
        _ligne(_id="4", _uuid="u4", temperature_c="48", dort_sous_milda=""),
    ])
    df, journal, _ = nettoyer(brut)
    assert len(df) == 3
    assert set(df["district"]) == {"Dabaro", "Mokéla"}
    r3 = df.set_index("_uuid").loc["u3"]
    assert pd.isna(r3["age_annees"]) and r3["tranche_age"] == "0-4 ans"
    assert r3["temperature_c"] == pytest.approx(38.5)
    assert r3["sexe"] == "Féminin"
    r4 = df.set_index("_uuid").loc["u4"]
    assert pd.isna(r4["temperature_c"]) and r4["temperature_statut"] == "aberrante"
    assert r4["dort_sous_milda"] == "Non renseigné"
    assert df["est_positif"].all()
