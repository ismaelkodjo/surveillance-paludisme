"""Dashboard de surveillance épidémiologique du paludisme (données fictives).

Lancer : streamlit run app.py
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from src import indicateurs as ind

RACINE = Path(__file__).resolve().parent
CLEAN = RACINE / "data" / "clean"

BLEU, ORANGE, AQUA, VIOLET = "#2a78d6", "#eb6834", "#1baf7a", "#6250d6"
ROUGE_ALERTE, GRIS = "#e34948", "#8a8984"
TRANCHES = ["0-4 ans", "5-14 ans", "15 ans et +"]
MOIS_FR = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août",
           "sept.", "oct.", "nov.", "déc."]

st.set_page_config(page_title="Surveillance paludisme", page_icon="🦟", layout="wide")


# --------------------------------------------------------------------------
# Données
# --------------------------------------------------------------------------
@st.cache_data(show_spinner="Chargement des données…")
def charger() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    df = pd.read_csv(CLEAN / "consultations_clean.csv", parse_dates=["date_consultation"])
    mens = pd.read_csv(CLEAN / "mensuel_district.csv")
    mens["date"] = pd.to_datetime(mens["periode"] + "-01")
    coords = pd.read_csv(CLEAN / "coordonnees_districts.csv")
    return df, mens, coords


def fmt_pct(v: float, dec: int = 1) -> str:
    return "n.d." if pd.isna(v) else f"{v:.{dec}f} %".replace(".", ",")


def fmt_nb(v: float, dec: int = 0) -> str:
    return "n.d." if pd.isna(v) else f"{v:,.{dec}f}".replace(",", " ").replace(".", ",")


def mise_en_page(fig: go.Figure, hauteur: int = 380, **kw) -> go.Figure:
    options = dict(height=hauteur, margin=dict(l=10, r=10, t=50, b=10),
                   hovermode="x unified", legend=dict(orientation="h", y=-0.15),
                   separators=", ")
    fig.update_layout(**{**options, **kw})
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="rgba(128,128,128,.2)", zeroline=False)
    return fig


df_all, mens_all, coords = charger()

# --------------------------------------------------------------------------
# Filtres latéraux (communs à toutes les pages)
# --------------------------------------------------------------------------
with st.sidebar:
    st.header("Filtres")
    dmin, dmax = df_all["date_consultation"].min().date(), df_all["date_consultation"].max().date()
    periode = st.date_input("Période", value=(dmin, dmax), min_value=dmin, max_value=dmax,
                            format="DD/MM/YYYY")
    if not isinstance(periode, tuple) or len(periode) != 2:
        st.info("Choisissez une date de fin.")
        st.stop()
    debut, fin = map(pd.Timestamp, periode)
    districts_tous = sorted(df_all["district"].unique())
    districts = st.multiselect("District", districts_tous, default=districts_tous)
    tranches = st.multiselect("Tranche d'âge", TRANCHES, default=TRANCHES)
    sexes_tous = ["Féminin", "Masculin", "Non renseigné"]
    sexes = st.multiselect("Sexe", sexes_tous, default=sexes_tous)
    st.caption("Données 100 % fictives, projet portfolio.")

if not (districts and tranches and sexes):
    st.warning("Sélectionnez au moins une valeur pour chaque filtre.")
    st.stop()

# Filtres hors période (servent au seuil épidémique, qui a besoin des années passées)
masque_pop = (df_all["district"].isin(districts) & df_all["tranche_age"].isin(tranches)
              & df_all["sexe"].isin(sexes))
df_hors_periode = df_all[masque_pop]
df = df_hors_periode[df_hors_periode["date_consultation"].between(debut, fin)]
mens = mens_all[mens_all["district"].isin(districts)
                & mens_all["date"].between(debut.replace(day=1), fin)]

filtre_demographique = set(tranches) != set(TRANCHES) or set(sexes) != set(sexes_tous)


def denominateur_population(m: pd.DataFrame) -> tuple[float, str]:
    """Population adaptée au filtre d'âge (seul le <5 ans est disponible)."""
    if tranches == ["0-4 ans"]:
        return float(m.groupby("district")["population_moins_5_ans"].mean().sum()), "<5 ans"
    return ind.population_moyenne(m), "totale"


with st.sidebar:
    st.divider()
    st.download_button(
        "⬇️ Télécharger les données filtrées (CSV)",
        df.to_csv(index=False).encode("utf-8-sig"),
        file_name=f"paludisme_filtre_{debut:%Y%m%d}_{fin:%Y%m%d}.csv",
        mime="text/csv", width="stretch")
    st.caption(f"{len(df):,} consultations sélectionnées".replace(",", " "))

if df.empty:
    st.warning("Aucune consultation ne correspond aux filtres.")
    st.stop()


# --------------------------------------------------------------------------
# Page 1 : Vue d'ensemble
# --------------------------------------------------------------------------
def page_vue_ensemble():
    st.title("Surveillance du paludisme : vue d'ensemble")
    st.caption(f"Du {debut:%d/%m/%Y} au {fin:%d/%m/%Y} · {len(districts)} district(s)")

    pop, type_pop = denominateur_population(mens)
    n_conf = ind.nb_cas_confirmes(df)
    incid = ind.incidence_pour_1000(n_conf, pop)

    c = st.columns(5)
    c[0].metric("Cas suspects (fièvre)", fmt_nb(len(df)))
    c[1].metric("Cas confirmés", fmt_nb(n_conf))
    c[2].metric("Incidence /1 000 hab.", fmt_nb(incid, 2),
                help=f"Cumulée sur la période : cas confirmés / population {type_pop} moyenne × 1 000")
    c[3].metric("Taux de positivité", fmt_pct(ind.taux_positivite(df)),
                help="Tests positifs / cas testés")
    c[4].metric("Taux de test", fmt_pct(ind.taux_test(df)), help="Cas testés / cas suspects")
    c = st.columns(5)
    c[0].metric("% cas graves", fmt_pct(ind.pct_cas_graves(df)), help="Parmi les cas confirmés")
    c[1].metric("Létalité (cas graves)", fmt_pct(ind.letalite(df)),
                help="Décès / cas de paludisme grave")
    c[2].metric("% moins de 5 ans", fmt_pct(ind.pct_moins_5_ans(df)), help="Parmi les cas confirmés")
    c[3].metric("% femmes enceintes", fmt_pct(ind.pct_femmes_enceintes(df)),
                help="Parmi les cas confirmés")
    c[4].metric("Taux d'hospitalisation", fmt_pct(ind.taux_hospitalisation(df)),
                help="Cas confirmés hospitalisés")
    if filtre_demographique and type_pop == "totale":
        st.caption("⚠️ Filtre âge/sexe actif : l'incidence est rapportée à la population totale "
                   "(pas de dénominateur par sexe ou 5-14 / 15+ ans).")

    # Courbe hebdomadaire + seuil épidémique
    hebdo = ind.serie_hebdomadaire(df_hors_periode)
    hebdo = hebdo[hebdo["annee_epi"].between(2023, 2025)]  # semaines partielles exclues
    hebdo = ind.seuil_epidemique(hebdo)
    vue = hebdo[hebdo["debut_semaine"].between(debut - pd.Timedelta(days=6), fin)]

    st.subheader("Cas confirmés par semaine épidémiologique")
    fig = go.Figure()
    fig.add_scatter(x=vue["debut_semaine"], y=vue["cas"], name="Cas confirmés",
                    line=dict(color=BLEU, width=2),
                    customdata=np.stack([vue["annee_epi"], vue["semaine_epi"]], axis=-1),
                    hovertemplate="S%{customdata[1]} %{customdata[0]} : %{y} cas<extra></extra>")
    fig.add_scatter(x=vue["debut_semaine"], y=vue["seuil"], name="Seuil épidémique (moy. + 2 ET)",
                    line=dict(color=GRIS, width=2, dash="dash"),
                    hovertemplate="Seuil : %{y:.1f}<extra></extra>")
    al = vue[vue["alerte"]]
    fig.add_scatter(x=al["debut_semaine"], y=al["cas"], mode="markers", name="Alerte (> seuil)",
                    marker=dict(color=ROUGE_ALERTE, size=10, symbol="triangle-up",
                                line=dict(color="white", width=1.5)),
                    hovertemplate="⚠️ Alerte : %{y} cas<extra></extra>")
    st.plotly_chart(mise_en_page(fig, 400, yaxis_title="Cas / semaine"), width="stretch")
    st.caption("Seuil d'une semaine *w* de l'année *A* = moyenne + 2 écarts-types des semaines "
               "*w*-2 à *w*+2 de toutes les années antérieures à *A*. Pas de seuil en 2023 "
               "(aucune année de référence).")

    if al.empty:
        st.success("Aucune semaine au-dessus du seuil épidémique sur la période.")
    else:
        st.error(f"⚠️ {len(al)} semaine(s) au-dessus du seuil épidémique")
        tab = al.assign(
            semaine=lambda d: "S" + d["semaine_epi"].astype(str).str.zfill(2) + "-" + d["annee_epi"].astype(str),
            depassement=lambda d: (d["cas"] / d["seuil"] - 1) * 100,
        )[["semaine", "debut_semaine", "cas", "seuil", "depassement"]]
        st.dataframe(tab, hide_index=True, width="stretch", column_config={
            "semaine": "Semaine épi.",
            "debut_semaine": st.column_config.DateColumn("Lundi", format="DD/MM/YYYY"),
            "cas": "Cas", "seuil": st.column_config.NumberColumn("Seuil", format="%.1f"),
            "depassement": st.column_config.NumberColumn("Dépassement", format="+%.0f %%"),
        })


# --------------------------------------------------------------------------
# Page 2 : Districts
# --------------------------------------------------------------------------
def page_districts():
    st.title("Comparaison des districts")
    tab = ind.tableau_indicateurs(df, "district")
    pop = mens.groupby("district")["population"].mean().rename("population")
    tab = tab.merge(pop, on="district", how="left")
    tab["incidence_1000"] = tab["cas_confirmes"] / tab["population"] * 1000
    tab = tab.merge(coords, on="district", how="left").sort_values("incidence_1000", ascending=False)

    c1, c2 = st.columns(2)
    f1 = px.bar(tab, x="incidence_1000", y="district", orientation="h",
                title="Incidence pour 1 000 habitants (période)", color_discrete_sequence=[BLEU],
                labels={"incidence_1000": "Incidence /1 000", "district": ""}, text_auto=".2f")
    f1.update_yaxes(categoryorder="total ascending")
    c1.plotly_chart(mise_en_page(f1, hovermode="closest"), width="stretch")
    t2 = tab.sort_values("taux_positivite")
    f2 = px.bar(t2, x="taux_positivite", y="district", orientation="h",
                title="Taux de positivité (%)", color_discrete_sequence=[BLEU],
                labels={"taux_positivite": "%", "district": ""}, text_auto=".1f")
    f2.update_xaxes(range=[0, max(100, t2["taux_positivite"].max())])
    c2.plotly_chart(mise_en_page(f2, hovermode="closest"), width="stretch")

    st.subheader("Carte (bulles)")
    carte = px.scatter_geo(
        tab, lat="latitude", lon="longitude", size="cas_confirmes", color="incidence_1000",
        hover_name="district", text="district", color_continuous_scale=px.colors.sequential.Blues[3:],
        size_max=40,
        hover_data={"cas_confirmes": True, "incidence_1000": ":.2f", "taux_positivite": ":.1f",
                    "latitude": False, "longitude": False, "district": False},
        labels={"incidence_1000": "Incidence /1 000", "cas_confirmes": "Cas confirmés",
                "taux_positivite": "Positivité %"})
    carte.update_traces(textposition="top center", marker=dict(line=dict(color="white", width=1.5)))
    carte.update_geos(showcountries=True, countrycolor="#b5b4ae",
                      showland=True, landcolor="#f4f3ef", showocean=False, showlakes=False,
                      projection_type="mercator", lataxis_range=[10.3, 14.4],
                      lonaxis_range=[-9.0, -4.8])
    carte.update_layout(height=450, margin=dict(l=0, r=0, t=10, b=0))
    st.plotly_chart(carte, width="stretch")
    st.caption("Taille = cas confirmés ; couleur = incidence. Districts et coordonnées **fictifs** "
               "(positions approximatives choisies pour l'illustration, pas de limites administratives).")

    st.subheader("Tableau des indicateurs")
    st.dataframe(
        tab[["district", "population", "cas_suspects", "cas_confirmes", "incidence_1000",
             "taux_test", "taux_positivite", "pct_graves", "letalite_graves",
             "pct_moins_5_ans", "taux_hospitalisation"]],
        hide_index=True, width="stretch",
        column_config={
            "district": "District",
            "population": st.column_config.NumberColumn("Population", format="%d"),
            "cas_suspects": "Suspects", "cas_confirmes": "Confirmés",
            "incidence_1000": st.column_config.NumberColumn("Incidence /1 000", format="%.2f"),
            **{k: st.column_config.NumberColumn(v, format="%.1f %%") for k, v in {
                "taux_test": "Taux test", "taux_positivite": "Positivité", "pct_graves": "% graves",
                "letalite_graves": "Létalité", "pct_moins_5_ans": "% <5 ans",
                "taux_hospitalisation": "Hospit."}.items()},
        })


# --------------------------------------------------------------------------
# Page 3 : Cas graves et létalité
# --------------------------------------------------------------------------
def page_graves():
    st.title("Cas graves et létalité")
    graves = df[ind.est_grave(df)]
    c = st.columns(4)
    c[0].metric("Cas de paludisme grave", fmt_nb(len(graves)))
    c[1].metric("Décès", fmt_nb(ind.est_deces(graves).sum()))
    c[2].metric("Létalité des cas graves", fmt_pct(ind.letalite(df)))
    c[3].metric("Cas graves hospitalisés", fmt_pct(graves["hospitalise"].eq("oui").mean() * 100
                                                    if len(graves) else np.nan))
    if graves.empty:
        st.info("Aucun cas grave sur la sélection.")
        return

    mensuel = (graves.assign(mois=graves["date_consultation"].dt.to_period("M").dt.to_timestamp())
               .groupby("mois").agg(cas_graves=("est_grave", "size"), deces=("est_deces", "sum"))
               .reset_index())
    fig = go.Figure()
    fig.add_bar(x=mensuel["mois"], y=mensuel["cas_graves"], name="Cas graves", marker_color=BLEU)
    fig.add_bar(x=mensuel["mois"], y=mensuel["deces"], name="Décès", marker_color=ORANGE)
    fig.update_layout(barmode="group", bargap=0.25, bargroupgap=0.05,
                      title="Cas graves et décès par mois")
    st.plotly_chart(mise_en_page(fig, yaxis_title="Nombre"), width="stretch")

    c1, c2 = st.columns(2)
    sig = (graves["signe_gravite"].value_counts().rename_axis("signe").reset_index(name="n")
           .sort_values("n"))
    f = px.bar(sig, x="n", y="signe", orientation="h", title="Signe de gravité principal",
               color_discrete_sequence=[BLEU], labels={"n": "Cas", "signe": ""}, text_auto=True)
    c1.plotly_chart(mise_en_page(f, hovermode="closest"), width="stretch")

    let = (graves.groupby("tranche_age")
           .agg(cas=("est_grave", "size"), deces=("est_deces", "sum")).reindex(TRANCHES).dropna()
           .reset_index())
    let["letalite"] = let["deces"] / let["cas"] * 100
    f = px.bar(let, x="tranche_age", y="letalite", title="Létalité par tranche d'âge (%)",
               color_discrete_sequence=[BLEU], text_auto=".1f",
               hover_data={"cas": True, "deces": True},
               labels={"tranche_age": "", "letalite": "Létalité %", "cas": "Cas graves",
                       "deces": "Décès"})
    c2.plotly_chart(mise_en_page(f, hovermode="closest"), width="stretch")

    let_d = ind.tableau_indicateurs(df, "district")[["district", "pct_graves", "letalite_graves"]]
    let_d = let_d.merge(graves.groupby("district").agg(cas_graves=("est_grave", "size"),
                                                       deces=("est_deces", "sum")).reset_index())
    st.dataframe(let_d, hide_index=True, width="stretch", column_config={
        "district": "District", "cas_graves": "Cas graves", "deces": "Décès",
        "pct_graves": st.column_config.NumberColumn("% graves / confirmés", format="%.1f %%"),
        "letalite_graves": st.column_config.NumberColumn("Létalité", format="%.1f %%")})
    st.caption("Létalité = décès / cas de paludisme grave. Les effectifs de décès sont faibles : "
               "interpréter les écarts entre districts avec prudence.")


# --------------------------------------------------------------------------
# Page 4 : Pluviométrie
# --------------------------------------------------------------------------
def page_pluie():
    st.title("Pluviométrie et cas confirmés")
    cas = (df[ind.est_confirme(df)].groupby(["district", "annee", "mois"]).size()
           .rename("cas").reset_index())
    # séries mensuelles complètes (pour le décalage on repart de toute la table mensuelle)
    m = mens_all[mens_all["district"].isin(districts)]
    m = m.merge(cas, on=["district", "annee", "mois"], how="left").fillna({"cas": 0})
    serie = m.groupby("date").agg(pluie=("pluviometrie_mm", "mean"), cas=("cas", "sum")).reset_index()
    serie = serie[serie["date"].between(debut.replace(day=1), fin)]

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_bar(x=serie["date"], y=serie["pluie"], name="Pluviométrie moyenne (mm)",
                marker_color=AQUA, opacity=0.6, secondary_y=False)
    fig.add_scatter(x=serie["date"], y=serie["cas"], name="Cas confirmés", mode="lines+markers",
                    line=dict(color=BLEU, width=2), marker=dict(size=8), secondary_y=True)
    fig.update_yaxes(title_text="Pluie (mm)", secondary_y=False, rangemode="tozero")
    fig.update_yaxes(title_text="Cas confirmés", secondary_y=True, showgrid=False, rangemode="tozero")
    st.plotly_chart(mise_en_page(fig, 420, title="Pluie mensuelle et cas confirmés (double axe)"),
                    width="stretch")

    st.subheader("Corrélation avec décalage")
    m = m.sort_values(["district", "date"])
    m["incidence"] = m["cas"] / m["population"] * 1000
    lignes = []
    for lag in (0, 1, 2):
        m[f"pluie_lag{lag}"] = m.groupby("district")["pluviometrie_mm"].shift(lag)
        sel = m[m["date"].between(debut.replace(day=1), fin)].dropna(subset=[f"pluie_lag{lag}"])
        lignes.append({"Décalage": f"{lag} mois", "Pearson r": sel["incidence"].corr(sel[f"pluie_lag{lag}"]),
                       "Spearman ρ": ind.spearman(sel["incidence"], sel[f"pluie_lag{lag}"]),
                       "n": len(sel)})
    corr = pd.DataFrame(lignes)
    c1, c2 = st.columns([1, 2])
    c1.dataframe(corr, hide_index=True, width="stretch",
                 column_config={"Pearson r": st.column_config.NumberColumn(format="%.2f"),
                                "Spearman ρ": st.column_config.NumberColumn(format="%.2f")})
    meilleur = corr.loc[corr["Pearson r"].idxmax()] if corr["Pearson r"].notna().any() else None
    if meilleur is not None:
        c1.info(f"Corrélation maximale avec un décalage de **{meilleur['Décalage']}** "
                f"(r = {meilleur['Pearson r']:.2f}).".replace(".", ",", 1))
    lag = c2.radio("Décalage affiché", [0, 1, 2], index=1, horizontal=True,
                   format_func=lambda v: f"Pluie M-{v}")
    sel = m[m["date"].between(debut.replace(day=1), fin)]
    f = px.scatter(sel, x=f"pluie_lag{lag}", y="incidence", color="district",
                   labels={f"pluie_lag{lag}": f"Pluie du mois M-{lag} (mm)",
                           "incidence": "Incidence mensuelle /1 000"},
                   color_discrete_sequence=[BLEU, ORANGE, AQUA, "#eda100", "#e87ba4", "#008300"],
                   category_orders={"district": sorted(districts_tous)})
    f.update_traces(marker=dict(size=9, line=dict(color="white", width=1)))
    c2.plotly_chart(mise_en_page(f, 360, hovermode="closest"), width="stretch")
    st.caption("Corrélation écologique sur données agrégées (district × mois), toutes deux "
               "saisonnières : elle décrit le calendrier de transmission, pas une causalité.")


# --------------------------------------------------------------------------
# Page 5 : Intrants
# --------------------------------------------------------------------------
def page_intrants():
    st.title("Intrants : TDR et ACT")
    r = ind.jours_rupture(mens)
    nb_mois = len(mens)
    c = st.columns(4)
    c[0].metric("Jours de rupture TDR", fmt_nb(r["tdr"]))
    c[1].metric("Jours de rupture ACT", fmt_nb(r["act"]))
    c[2].metric("District-mois avec rupture TDR",
                f"{(mens['jours_rupture_tdr'] > 0).sum()} / {nb_mois}")
    c[3].metric("District-mois avec rupture ACT",
                f"{(mens['jours_rupture_act'] > 0).sum()} / {nb_mois}")

    produit = st.radio("Intrant", ["TDR", "ACT"], horizontal=True)
    col = f"jours_rupture_{produit.lower()}"
    pivot = mens.pivot_table(index="district", columns="periode", values=col, aggfunc="sum")
    f = px.imshow(pivot, color_continuous_scale="Oranges", aspect="auto",
                  labels=dict(x="Mois", y="", color="Jours"),
                  title=f"Jours de rupture de {produit} par district et par mois")
    f.update_traces(xgap=2, ygap=2,
                    hovertemplate="%{y} · %{x}<br>%{z} jour(s) de rupture<extra></extra>")
    st.plotly_chart(mise_en_page(f, 330, hovermode="closest"), width="stretch")

    # Rupture et taux de test : les ruptures de TDR font-elles baisser le dépistage ?
    test_m = (df.groupby(["district", "annee", "mois"])
              .apply(ind.taux_test, include_groups=False).rename("taux_test").reset_index())
    x = mens.merge(test_m, on=["district", "annee", "mois"], how="inner")
    x["rupture_tdr"] = np.where(x["jours_rupture_tdr"] > 0, "Mois avec rupture TDR", "Sans rupture")
    comp = x.groupby("rupture_tdr")["taux_test"].agg(["mean", "size"]).reset_index()
    c1, c2 = st.columns(2)
    stock = mens.groupby("date")[["stock_tdr_debut", "stock_act_debut"]].sum().reset_index()
    f = go.Figure()
    f.add_scatter(x=stock["date"], y=stock["stock_tdr_debut"], name="TDR", line=dict(color=BLEU, width=2))
    f.add_scatter(x=stock["date"], y=stock["stock_act_debut"], name="ACT", line=dict(color=ORANGE, width=2))
    c1.plotly_chart(mise_en_page(f, title="Stock en début de mois (districts sélectionnés)",
                                 yaxis_title="Unités"), width="stretch")
    f = px.bar(comp, x="rupture_tdr", y="mean", text_auto=".1f", color_discrete_sequence=[BLEU],
               hover_data={"size": True}, title="Taux de test moyen selon la rupture de TDR (%)",
               labels={"rupture_tdr": "", "mean": "Taux de test %", "size": "District-mois"})
    c2.plotly_chart(mise_en_page(f, hovermode="closest"), width="stretch")

    st.subheader("Détail des ruptures")
    detail = mens[(mens["jours_rupture_tdr"] > 0) | (mens["jours_rupture_act"] > 0)][
        ["periode", "district", "jours_rupture_tdr", "jours_rupture_act",
         "stock_tdr_debut", "stock_act_debut"]].sort_values(["periode", "district"])
    st.dataframe(detail, hide_index=True, width="stretch", column_config={
        "periode": "Mois", "district": "District", "jours_rupture_tdr": "Jours rupture TDR",
        "jours_rupture_act": "Jours rupture ACT", "stock_tdr_debut": "Stock TDR début",
        "stock_act_debut": "Stock ACT début"})
    st.caption("Les données d'intrants sont mensuelles par district : les filtres âge et sexe "
               "ne s'y appliquent pas.")


nav = st.navigation([
    st.Page(page_vue_ensemble, title="Vue d'ensemble", icon="📈", default=True),
    st.Page(page_districts, title="Districts", icon="🗺️", url_path="districts"),
    st.Page(page_graves, title="Cas graves et létalité", icon="🏥", url_path="graves"),
    st.Page(page_pluie, title="Pluviométrie", icon="🌧️", url_path="pluviometrie"),
    st.Page(page_intrants, title="Intrants", icon="📦", url_path="intrants"),
])
nav.run()
