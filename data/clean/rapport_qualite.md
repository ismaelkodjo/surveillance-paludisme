# Rapport qualité : export Kobo paludisme

Généré par `src/nettoyage.py`. Données 100 % fictives.

## Volumétrie

| | Lignes | Colonnes |
|---|---:|---:|
| Brut | 22 220 | 35 |
| Nettoyé | 22 000 | 41 |

## Corrections appliquées

| Étape | Détail | Lignes |
|---|---|---:|
| Doublons | Soumissions en double sur _uuid supprimées | 220 |
| Districts | Graphies harmonisées (25 variantes ramenées à 6 districts) | 488 |
| Districts | District non reconnu (mis à manquant) | 0 |
| Âge | Âge < 0 ou > 110 ans mis à manquant (tranche_age saisie conservée) | 27 |
| Âge | Tranche d'âge incohérente avec l'âge, recalculée | 0 |
| Température | Erreur de virgule corrigée (ex. 385 lu 38,5 ; 3,8 lu 38) | 22 |
| Température | Hors 34-43 °C non corrigeable, mis à manquant | 5 |
| Manquants | Sexe manquant déduit (femme enceinte = oui, donc Féminin) | 8 |
| Manquants | sexe manquant codé « Non renseigné » | 333 |
| Manquants | dort_sous_milda manquant codé « Non renseigné » | 344 |
| Manquants | age_annees manquant (non imputé ; tranche_age disponible) | 290 |
| Manquants | temperature_c manquante (laissée vide, non imputée) | 312 |

## Cellules vides dans le brut (avant dédoublonnage)

| Variable | Vides | % | Nature |
|---|---:|---:|---|
| signe_gravite | 21107 | 95.0% | Conditionnelle (vide si non applicable) |
| espece_plasmodium | 11267 | 50.7% | Conditionnelle (vide si non applicable) |
| dort_sous_milda | 346 | 1.6% | Manquant réel |
| sexe | 344 | 1.5% | Manquant réel |
| temperature_c | 316 | 1.4% | Manquant réel |
| age_annees | 294 | 1.3% | Manquant réel |

## Contrôles de cohérence (après nettoyage)

| Contrôle | Lignes |
|---|---:|
| Femme enceinte de sexe masculin | 0 |
| Cas grave sans signe de gravité | 0 |
| Positif sans traitement antipaludique | 0 |
| Date de consultation invalide | 0 |
| semaine_epi ≠ semaine ISO de la date | 0 |

## Règles retenues

- **Doublons** : même `_uuid` = même soumission renvoyée ; la première est gardée.
- **Districts** : suppression des espaces, de la casse et des accents puis rapprochement avec la liste officielle des 6 districts.
- **Âge** : hors [0 ; 110] ans : valeur mise à manquant. La `tranche_age` saisie est conservée (cohérente avec l'âge réel dans le formulaire).
- **Température** : hors [34 ; 43] °C : on teste ÷10, ×10, ÷100 ; si le résultat est plausible il est retenu (`temperature_statut = virgule_corrigee`), sinon manquant (`aberrante`).
- **Manquants** : sexe déduit quand la patiente est enceinte, sinon « Non renseigné » ; température non imputée ; `espece_plasmodium` et `signe_gravite` vides par construction (cas négatifs / non graves).
