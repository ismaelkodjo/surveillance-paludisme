"""Nettoyage de l'export KoboToolbox brut des consultations pour fièvre.

Usage :
    python -m src.nettoyage

Entrée  : data/raw/projet3_paludisme_brut_kobo.csv (séparateur « ; », UTF-8 BOM)
Sorties : data/clean/consultations_clean.csv
          data/clean/rapport_qualite.md
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
FICHIER_BRUT = RACINE / "data" / "raw" / "projet3_paludisme_brut_kobo.csv"
DOSSIER_CLEAN = RACINE / "data" / "clean"

DISTRICTS = ["Bandiala", "Dabaro", "Mokéla", "Niafara", "Sikoura", "Tioronso"]
AGE_MIN, AGE_MAX = 0, 110
TEMP_MIN, TEMP_MAX = 34.0, 43.0
NON_RENSEIGNE = "Non renseigné"

COLONNES_NUMERIQUES = [
    "_id", "annee", "mois", "semaine_epi", "age_annees",
    "temperature_c", "delai_consultation_jours", "_index",
]


@dataclass
class Journal:
    """Compte les corrections pour le rapport qualité."""

    lignes: list[tuple[str, str, int]] = field(default_factory=list)

    def ajouter(self, etape: str, detail: str, n: int) -> None:
        self.lignes.append((etape, detail, int(n)))

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.lignes, columns=["etape", "detail", "n_lignes"])


# --------------------------------------------------------------------------
# Fonctions unitaires (testées dans tests/test_nettoyage.py)
# --------------------------------------------------------------------------
def lire_brut(chemin: Path | str = FICHIER_BRUT) -> pd.DataFrame:
    """Lit l'export Kobo en texte brut : aucune conversion implicite."""
    return pd.read_csv(chemin, sep=";", encoding="utf-8-sig", dtype=str,
                       keep_default_na=False)


def _sans_accents(texte: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texte)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


_CLE_DISTRICT = {_sans_accents(d).lower(): d for d in DISTRICTS}


def harmoniser_district(valeur: str) -> str | float:
    """« ␣MOKELA␣ », « mokéla », « Mokela » deviennent « Mokéla ». Inconnu : NaN."""
    if not isinstance(valeur, str) or not valeur.strip():
        return np.nan
    cle = _sans_accents(" ".join(valeur.split())).lower()
    return _CLE_DISTRICT.get(cle, np.nan)


def supprimer_doublons(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Garde la première soumission de chaque _uuid."""
    avant = len(df)
    df = df.drop_duplicates(subset="_uuid", keep="first").reset_index(drop=True)
    return df, avant - len(df)


def corriger_temperature(t: float) -> tuple[float, str]:
    """Retourne (valeur corrigée, statut).

    statut ∈ {"ok", "manquante", "virgule_corrigee", "aberrante"}.
    Une valeur hors [34 ; 43] °C est testée comme une erreur de virgule
    (385 lu 38,5 ; 3,8 lu 38) ; si la correction tombe dans la plage elle est
    retenue, sinon la valeur est mise à manquante.
    """
    if t is None or pd.isna(t):
        return np.nan, "manquante"
    if TEMP_MIN <= t <= TEMP_MAX:
        return float(t), "ok"
    for facteur in (0.1, 10.0, 0.01):
        candidat = round(t * facteur, 1)
        if TEMP_MIN <= candidat <= TEMP_MAX:
            return candidat, "virgule_corrigee"
    return np.nan, "aberrante"


def nettoyer_age(age: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Âges < 0 ou > 110 mis à NaN. Retourne (âge nettoyé, masque aberrant)."""
    age = pd.to_numeric(age, errors="coerce")
    aberrant = (age < AGE_MIN) | (age > AGE_MAX)
    return age.mask(aberrant).astype("Int64"), aberrant


def tranche_depuis_age(age: float) -> str | float:
    if pd.isna(age):
        return np.nan
    if age < 5:
        return "0-4 ans"
    if age < 15:
        return "5-14 ans"
    return "15 ans et +"


# --------------------------------------------------------------------------
# Pipeline
# --------------------------------------------------------------------------
def nettoyer(df_brut: pd.DataFrame) -> tuple[pd.DataFrame, Journal, dict]:
    j = Journal()
    df = df_brut.copy()
    stats_brut = {"lignes": len(df), "colonnes": df.shape[1]}

    # 0. Cellules vides en NaN, espaces superflus
    # (le district garde ses espaces pour mesurer les variantes de saisie)
    autres = df.columns.difference(["district"])
    df[autres] = df[autres].apply(lambda s: s.str.strip())
    df = df.replace("", np.nan)
    manquants_brut = df.isna().sum()

    # 1. Doublons
    df, n = supprimer_doublons(df)
    j.ajouter("Doublons", "Soumissions en double sur _uuid supprimées", n)

    # 2. Districts
    bruts = df["district"].copy()
    df["district"] = df["district"].map(harmoniser_district)
    modifies = (bruts.fillna("") != df["district"].fillna("")).sum()
    j.ajouter("Districts", f"Graphies harmonisées ({bruts.nunique()} variantes ramenées à "
              f"{df['district'].nunique()} districts)", modifies)
    j.ajouter("Districts", "District non reconnu (mis à manquant)",
              df["district"].isna().sum())

    # 3. Types numériques
    for c in COLONNES_NUMERIQUES:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in ["annee", "mois", "semaine_epi", "delai_consultation_jours", "_id", "_index"]:
        df[c] = df[c].astype("Int64")
    df["date_consultation"] = pd.to_datetime(df["date_consultation"], errors="coerce")

    # 4. Âges aberrants (la tranche d'âge saisie est conservée : elle est cohérente)
    df["age_annees"], aberrant = nettoyer_age(df["age_annees"])
    j.ajouter("Âge", f"Âge < {AGE_MIN} ou > {AGE_MAX} ans mis à manquant "
              "(tranche_age saisie conservée)", aberrant.sum())
    tranche_calc = df["age_annees"].map(tranche_depuis_age)
    incoherent = tranche_calc.notna() & (tranche_calc != df["tranche_age"])
    j.ajouter("Âge", "Tranche d'âge incohérente avec l'âge, recalculée", incoherent.sum())
    df.loc[incoherent, "tranche_age"] = tranche_calc[incoherent]

    # 5. Températures
    res = df["temperature_c"].map(corriger_temperature)
    df["temperature_c"] = res.map(lambda r: r[0])
    df["temperature_statut"] = res.map(lambda r: r[1])
    j.ajouter("Température", "Erreur de virgule corrigée (ex. 385 lu 38,5 ; 3,8 lu 38)",
              (df["temperature_statut"] == "virgule_corrigee").sum())
    j.ajouter("Température", f"Hors {TEMP_MIN:g}-{TEMP_MAX:g} °C non corrigeable, mis à manquant",
              (df["temperature_statut"] == "aberrante").sum())

    # 6. Valeurs manquantes catégorielles
    sexe_impute = df["sexe"].isna() & (df["femme_enceinte"] == "oui")
    df.loc[sexe_impute, "sexe"] = "Féminin"
    j.ajouter("Manquants", "Sexe manquant déduit (femme enceinte = oui, donc Féminin)",
              sexe_impute.sum())
    for c in ["sexe", "dort_sous_milda"]:
        n = df[c].isna().sum()
        df[c] = df[c].fillna(NON_RENSEIGNE)
        j.ajouter("Manquants", f"{c} manquant codé « {NON_RENSEIGNE} »", n)
    j.ajouter("Manquants", "age_annees manquant (non imputé ; tranche_age disponible)",
              df["age_annees"].isna().sum() - aberrant.sum())
    j.ajouter("Manquants", "temperature_c manquante (laissée vide, non imputée)",
              (df["temperature_statut"] == "manquante").sum())
    # Champs conditionnels Kobo : vides par construction, pas des manquants
    df["espece_plasmodium"] = df["espece_plasmodium"].fillna("Sans objet")
    df["signe_gravite"] = df["signe_gravite"].fillna("Aucun")

    # 7. Contrôles de cohérence (signalés, non modifiés)
    controles = {
        "Femme enceinte de sexe masculin":
            ((df["femme_enceinte"] == "oui") & (df["sexe"] == "Masculin")).sum(),
        "Cas grave sans signe de gravité":
            ((df["classification"] == "Paludisme grave") & (df["signe_gravite"] == "Aucun")).sum(),
        "Positif sans traitement antipaludique":
            ((df["resultat_test"] == "Positif") & (df["traitement"] == "Aucun")).sum(),
        "Date de consultation invalide": df["date_consultation"].isna().sum(),
        "semaine_epi ≠ semaine ISO de la date":
            (df["semaine_epi"] != df["date_consultation"].dt.isocalendar().week).sum(),
    }

    # 8. Variables dérivées utiles à l'analyse
    iso = df["date_consultation"].dt.isocalendar()
    df["annee_epi"] = iso.year.astype("Int64")  # 1er janv. 2023 = S52 de 2022
    df["est_positif"] = df["resultat_test"] == "Positif"
    df["est_teste"] = df["test_realise"] != "Aucun"
    df["est_grave"] = df["classification"] == "Paludisme grave"
    df["est_deces"] = df["issue"] == "Décédé"

    df = df.sort_values(["date_consultation", "_id"]).reset_index(drop=True)
    meta = {"brut": stats_brut, "manquants_brut": manquants_brut, "controles": controles}
    return df, j, meta


def rapport_qualite(df: pd.DataFrame, journal: Journal, meta: dict) -> str:
    b = meta["brut"]
    mb = meta["manquants_brut"]
    mb = mb[mb > 0].sort_values(ascending=False)
    conditionnels = {"espece_plasmodium", "signe_gravite"}
    lignes = [
        "# Rapport qualité : export Kobo paludisme",
        "",
        "Généré par `src/nettoyage.py`. Données 100 % fictives.",
        "",
        "## Volumétrie",
        "",
        "| | Lignes | Colonnes |",
        "|---|---:|---:|",
        f"| Brut | {b['lignes']:,} | {b['colonnes']} |".replace(",", " "),
        f"| Nettoyé | {len(df):,} | {df.shape[1]} |".replace(",", " "),
        "",
        "## Corrections appliquées",
        "",
        "| Étape | Détail | Lignes |",
        "|---|---|---:|",
    ]
    for _, r in journal.to_frame().iterrows():
        lignes.append(f"| {r.etape} | {r.detail} | {r.n_lignes} |")
    lignes += ["", "## Cellules vides dans le brut (avant dédoublonnage)", "",
               "| Variable | Vides | % | Nature |", "|---|---:|---:|---|"]
    for var, n in mb.items():
        nature = ("Conditionnelle (vide si non applicable)" if var in conditionnels
                  else "Manquant réel")
        lignes.append(f"| {var} | {n} | {n / b['lignes']:.1%} | {nature} |")
    lignes += ["", "## Contrôles de cohérence (après nettoyage)", "",
               "| Contrôle | Lignes |", "|---|---:|"]
    for k, v in meta["controles"].items():
        lignes.append(f"| {k} | {int(v)} |")
    lignes += [
        "",
        "## Règles retenues",
        "",
        "- **Doublons** : même `_uuid` = même soumission renvoyée ; la première est gardée.",
        "- **Districts** : suppression des espaces, de la casse et des accents puis "
        "rapprochement avec la liste officielle des 6 districts.",
        f"- **Âge** : hors [{AGE_MIN} ; {AGE_MAX}] ans : valeur mise à manquant. La `tranche_age` saisie "
        "est conservée (cohérente avec l'âge réel dans le formulaire).",
        f"- **Température** : hors [{TEMP_MIN:g} ; {TEMP_MAX:g}] °C : on teste ÷10, ×10, ÷100 ; "
        "si le résultat est plausible il est retenu (`temperature_statut = virgule_corrigee`), "
        "sinon manquant (`aberrante`).",
        "- **Manquants** : sexe déduit quand la patiente est enceinte, sinon "
        f"« {NON_RENSEIGNE} » ; température non imputée ; `espece_plasmodium` et "
        "`signe_gravite` vides par construction (cas négatifs / non graves).",
    ]
    return "\n".join(lignes) + "\n"


def exporter_references() -> None:
    """Copie en CSV les tables propres du classeur (mensuel district, structures)."""
    xlsx = RACINE / "data" / "raw" / "projet3_paludisme.xlsx"
    mens = pd.read_excel(xlsx, sheet_name="donnees_mensuelles_district")
    mens = mens.rename(columns={"cpS_enfants_traites": "cps_enfants_traites"})
    mens.to_csv(DOSSIER_CLEAN / "mensuel_district.csv", index=False, encoding="utf-8")
    pd.read_excel(xlsx, sheet_name="ref_structures").to_csv(
        DOSSIER_CLEAN / "ref_structures.csv", index=False, encoding="utf-8")
    coords = pd.read_csv(RACINE / "data" / "raw" / "coordonnees_districts.csv")
    coords.to_csv(DOSSIER_CLEAN / "coordonnees_districts.csv", index=False, encoding="utf-8")


def main() -> None:
    DOSSIER_CLEAN.mkdir(parents=True, exist_ok=True)
    exporter_references()
    df, journal, meta = nettoyer(lire_brut())
    df.to_csv(DOSSIER_CLEAN / "consultations_clean.csv", index=False, encoding="utf-8")
    (DOSSIER_CLEAN / "rapport_qualite.md").write_text(
        rapport_qualite(df, journal, meta), encoding="utf-8")
    print(journal.to_frame().to_string(index=False))
    print(f"\n{len(df)} lignes écrites dans {DOSSIER_CLEAN}")


if __name__ == "__main__":
    main()
