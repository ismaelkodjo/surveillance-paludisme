"""Génère notebooks/01_analyse_exploratoire.ipynb (cellules markdown + code).

python notebooks/construire_notebook.py
puis exécution : jupyter nbconvert --to notebook --execute --inplace notebooks/01_analyse_exploratoire.ipynb
"""
from pathlib import Path

import nbformat as nbf

cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip()))

md("""
# Analyse exploratoire : surveillance du paludisme (2023-2025)

**Données 100 % fictives** : 22 000 consultations pour fièvre dans 6 districts, issues d'un export
KoboToolbox nettoyé par `src/nettoyage.py`, et une table mensuelle par district (population,
pluviométrie, intrants, MILDA, CPS).

Questions :
1. Quelle est la saisonnalité des cas ?
2. Qui sont les cas confirmés ?
3. La pluviométrie précède-t-elle les cas, et avec quel décalage (0 à 2 mois) ?
4. Dormir sous MILDA est-il associé à une positivité plus faible ?
5. La campagne MILDA de juin 2024 et la CPS ont-elles un effet visible ?
""")

code("""
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

RACINE = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(RACINE))
from src import indicateurs as ind

plt.rcParams.update({"figure.figsize": (10, 4), "axes.spines.top": False,
                     "axes.spines.right": False, "axes.grid": True, "grid.alpha": .3})
pd.set_option("display.precision", 2)

df = pd.read_csv(RACINE / "data/clean/consultations_clean.csv", parse_dates=["date_consultation"])
mens = pd.read_csv(RACINE / "data/clean/mensuel_district.csv")
conf = df[ind.est_confirme(df)]
print(f"{len(df):,} consultations | {len(conf):,} cas confirmés | {df.district.nunique()} districts")
""")

md("## 1. Vue d'ensemble par année")
code("""
annuel = ind.tableau_indicateurs(df, "annee").set_index("annee")
pop = mens.groupby("annee")["population"].mean() * mens["district"].nunique()
annuel["incidence_1000"] = annuel["cas_confirmes"] / pop * 1000
annuel
""")

md("## 2. Saisonnalité")
code("""
mensuel_cas = conf.groupby(["annee", "mois"]).size().unstack(0)
fig, ax = plt.subplots()
for a in mensuel_cas:
    ax.plot(mensuel_cas.index, mensuel_cas[a], marker="o", label=a)
ax.set(xticks=range(1, 13), xlabel="Mois", ylabel="Cas confirmés",
       title="Cas confirmés par mois : même profil chaque année")
ax.legend(title="Année")
plt.show()

part_haute_saison = conf["mois"].between(8, 10).mean()
print(f"Août-octobre = {part_haute_saison:.0%} des cas confirmés de l'année")
""")
code("""
pos_mois = df.groupby("mois").apply(ind.taux_positivite)
ax = pos_mois.plot(kind="bar", color="#3b6ea8", title="Taux de positivité par mois (%)")
ax.set(xlabel="Mois", ylabel="%")
plt.show()
pos_mois.round(1).to_frame("positivité %").T
""")
md("""
Le pic se situe en **septembre**, 1 à 2 mois après le maximum des pluies (juillet-août). La
positivité suit la même courbe : en saison sèche, une fièvre sur trois environ est due au paludisme,
contre près de deux sur trois au pic.
""")

md("## 3. Profil des cas confirmés")
code("""
profil = pd.concat({
    "Tranche d'âge": conf["tranche_age"].value_counts(normalize=True),
    "Sexe": conf["sexe"].value_counts(normalize=True),
    "Milieu": conf["milieu"].value_counts(normalize=True),
    "Classification": conf["classification"].value_counts(normalize=True),
}).mul(100).round(1).rename("%")
profil.to_frame()
""")
code("""
fig, axes = plt.subplots(1, 2, figsize=(12, 4))
conf["signe_gravite"][conf["signe_gravite"] != "Aucun"].value_counts().sort_values().plot(
    kind="barh", ax=axes[0], color="#c0504d", title="Signe de gravité principal (cas graves)")
df.groupby("tranche_age").apply(ind.taux_positivite).plot(
    kind="bar", ax=axes[1], color="#3b6ea8", title="Positivité par tranche d'âge (%)")
plt.tight_layout(); plt.show()
print(f"% <5 ans parmi les confirmés : {ind.pct_moins_5_ans(df):.1f} %")
print(f"% femmes enceintes : {ind.pct_femmes_enceintes(df):.1f} %")
print(f"% graves : {ind.pct_cas_graves(df):.1f} % | létalité des cas graves : {ind.letalite(df):.1f} %")
""")
code("""
graves = df[ind.est_grave(df)]
graves.groupby("tranche_age").apply(lambda g: pd.Series({
    "cas_graves": len(g), "deces": ind.est_deces(g).sum(), "letalite_%": ind.letalite(g)}))
""")

md("""
## 4. Pluviométrie et cas : corrélation avec décalage

On croise les cas confirmés mensuels de chaque district avec la pluie du même mois (lag 0),
du mois précédent (lag 1) et d'il y a deux mois (lag 2). 6 districts × 36 mois = 216 points.
""")
code("""
cas_m = conf.groupby(["district", "annee", "mois"]).size().rename("cas").reset_index()
x = (mens.merge(cas_m, on=["district", "annee", "mois"], how="left")
         .fillna({"cas": 0}).sort_values(["district", "annee", "mois"]))
x["incidence_1000"] = x["cas"] / x["population"] * 1000
for lag in (0, 1, 2):
    x[f"pluie_lag{lag}"] = x.groupby("district")["pluviometrie_mm"].shift(lag)

correl = pd.DataFrame({
    "Pearson": [x["incidence_1000"].corr(x[f"pluie_lag{l}"]) for l in (0, 1, 2)],
    "Spearman": [ind.spearman(x["incidence_1000"], x[f"pluie_lag{l}"]) for l in (0, 1, 2)],
    "n": [x[f"pluie_lag{l}"].notna().sum() for l in (0, 1, 2)],
}, index=["lag 0", "lag 1", "lag 2"]).round(2)
correl
""")
code("""
par_district = pd.DataFrame({
    f"lag {l}": x.groupby("district").apply(lambda g: g["incidence_1000"].corr(g[f"pluie_lag{l}"]))
    for l in (0, 1, 2)}).round(2)
par_district
""")
code("""
fig, axes = plt.subplots(1, 3, figsize=(14, 4), sharey=True)
for ax, l in zip(axes, (0, 1, 2)):
    ax.scatter(x[f"pluie_lag{l}"], x["incidence_1000"], s=12, alpha=.6)
    ax.set(title=f"Pluie M-{l} (r = {correl.loc[f'lag {l}', 'Pearson']})", xlabel="mm")
axes[0].set_ylabel("Incidence mensuelle /1 000")
plt.tight_layout(); plt.show()
""")
md("""
La corrélation est **maximale avec un décalage d'un mois** (Pearson r = 0,88) : le temps pour que les gîtes
larvaires se forment, que la population de moustiques augmente et que l'incubation se fasse. La
pluie du mois même est moins prédictive (r = 0,58). C'est une corrélation écologique sur données
agrégées, saisonnières des deux côtés : elle décrit un calendrier, pas une causalité démontrée.
""")

md("## 5. MILDA : utilisation et positivité")
code("""
milda = df[df["dort_sous_milda"].isin(["oui", "non"])]
tab = pd.crosstab(milda["dort_sous_milda"], milda["resultat_test"].eq("Positif"))
tab.columns = ["négatif/non testé", "positif"]
tab["positivité_%"] = milda.groupby("dort_sous_milda").apply(ind.taux_positivite)
a, b = tab.loc["oui", "positif"], tab.loc["oui", "négatif/non testé"]
c, d = tab.loc["non", "positif"], tab.loc["non", "négatif/non testé"]
odds_ratio = (a * d) / (b * c)
se = np.sqrt(1/a + 1/b + 1/c + 1/d)
ic = np.exp(np.log(odds_ratio) + np.array([-1.96, 1.96]) * se)
print(f"OR (positif | dort sous MILDA vs non) = {odds_ratio:.2f}  IC95 % [{ic[0]:.2f} ; {ic[1]:.2f}]")
tab
""")
code("""
strat = milda.groupby(["tranche_age", "dort_sous_milda"]).apply(ind.taux_positivite).unstack().round(1)
strat["écart (pts)"] = strat["non"] - strat["oui"]
strat
""")
md("""
Parmi les consultants fébriles, ceux qui ont dormi sous MILDA sont nettement moins souvent positifs,
dans toutes les tranches d'âge. Limite : il s'agit de patients venus consulter (biais de sélection)
et l'utilisation est déclarative ; l'OR n'est pas ajusté (milieu, saison, district).
""")

md("""
## 6. Campagne MILDA de juin 2024

Comparaison de la saison de transmission (juillet-décembre) avant et après la distribution de masse.
Comme la pluie varie d'une année à l'autre, on regarde aussi le **ratio cas / pluie du mois précédent**.
""")
code("""
dist = mens.groupby(["annee", "mois"])["milda_distribuees"].sum().unstack(0)
ax = dist.plot(kind="bar", figsize=(10, 3.5), title="MILDA distribuées par mois (6 districts)")
ax.set(xlabel="Mois", ylabel="MILDA"); plt.show()
print(f"Juin 2024 : {dist.loc[6, 2024]:,.0f} MILDA, soit "
      f"{dist.loc[6, 2024] / mens.query('annee == 2024 and mois == 6')['population'].sum() * 100:.0f} "
      "pour 100 habitants")
""")
code("""
saison = x[x["mois"].between(7, 12)].groupby("annee").agg(
    cas=("cas", "sum"), pluie_lag1=("pluie_lag1", "sum"), population=("population", "sum"))
saison["incidence_1000_saison"] = saison["cas"] / (saison["population"] / 6) * 1000
saison["cas_pour_100mm"] = saison["cas"] / saison["pluie_lag1"] * 100
s = df[df["mois"].between(7, 12)]
saison["positivité_%"] = s.groupby("annee").apply(ind.taux_positivite)
saison["usage_MILDA_%"] = s.groupby("annee")["dort_sous_milda"].apply(lambda v: (v == "oui").mean() * 100)
saison["évol. incidence vs 2023 %"] = (saison["incidence_1000_saison"] / saison.loc[2023, "incidence_1000_saison"] - 1) * 100
saison.round(2)
""")
md("""
Après la campagne, l'incidence de la saison de transmission baisse (-6 % en 2024, -12 % en 2025
par rapport à 2023) ainsi que la positivité. **Mais rapportés à la pluie du mois précédent, les cas
ne baissent pas** (de 54 à 57 cas pour 100 mm) : les saisons 2024 et 2025 ont été moins pluvieuses.
L'usage déclaré de la MILDA par les consultants ne bouge pas non plus (≈ 62 %). Avec 3 saisons,
sans groupe témoin, on ne peut donc pas attribuer la baisse à la campagne : il faudrait une série
plus longue (séries temporelles interrompues ajustées sur la pluie) ou des districts de comparaison.
""")

md("""
## 7. Chimioprévention du paludisme saisonnier (CPS)

La CPS cible les enfants de 3 à 59 mois de juillet à octobre, chaque année et dans tous les districts :
il n'y a donc pas de période ni de zone sans CPS pour comparer. On regarde deux indices indirects :
la **part des <5 ans** parmi les cas pendant les mois CPS, et l'association entre la **couverture
CPS** d'un district et l'incidence chez les <5 ans.
""")
code("""
conf_cps = conf.assign(periode_cps=conf["mois"].between(7, 10).map({True: "Juil-oct (CPS)", False: "Autres mois"}))
part = conf_cps.groupby(["annee", "periode_cps"])["tranche_age"].apply(lambda v: (v == "0-4 ans").mean() * 100).unstack()
part.round(1)
""")
code("""
cps = mens[mens["mois"].between(7, 10)].groupby(["district", "annee"]).agg(
    enfants_traites=("cps_enfants_traites", "mean"), pop_u5=("population_moins_5_ans", "mean"))
cps["couverture_cps_%"] = cps["enfants_traites"] / cps["pop_u5"] * 100
cas_u5 = (conf[conf["tranche_age"].eq("0-4 ans") & conf["mois"].between(7, 10)]
          .groupby(["district", "annee"]).size())
cps["incidence_u5_1000"] = cas_u5 / cps["pop_u5"] * 1000
print("Corrélation couverture CPS / incidence <5 ans (district-année, n = 18) :",
      round(cps["couverture_cps_%"].corr(cps["incidence_u5_1000"]), 2))
cps.round(1)
""")
md("""
La part des moins de 5 ans parmi les cas reste stable (≈ 41-44 %) que l'on soit en période CPS
ou non : rien n'indique un effet protecteur spécifique de la CPS dans ces données. Une évaluation
sérieuse exigerait des données de couverture par passage et une zone de comparaison.
""")

md("""
## 8. Synthèse

| Question | Constat |
|---|---|
| Saisonnalité | 63 % des cas entre août et octobre ; pic en septembre |
| Profil | 42 % de moins de 5 ans ; 10 % de cas graves, létalité 7,7 % (9,6 % chez les <5 ans) |
| Pluie et cas | corrélation maximale avec 1 mois de décalage (r = 0,88) |
| MILDA | positivité 43 % sous MILDA vs 64 % sans (OR 0,45) |
| Campagne 2024 / CPS | baisse brute des cas expliquée par une pluie plus faible ; pas de signal CPS |

Les chiffres exacts sont recalculés dans les cellules ci-dessus et repris dans le README.
""")

nb = nbf.v4.new_notebook(cells=cells, metadata={
    "kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
    "language_info": {"name": "python"}})
sortie = Path(__file__).with_name("01_analyse_exploratoire.ipynb")
nbf.write(nb, sortie)
print("écrit :", sortie)
