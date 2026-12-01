"""Version web légère du tableau de bord (GitHub Pages, sans Python dans le navigateur).

Entrée  : data/clean/ (consultations, table mensuelle par district, coordonnées)
Sortie  : web/index.html (page autonome : agrégats intégrés, Chart.js chargé depuis cdnjs)

La page ne contient aucune donnée ligne par ligne : seulement des effectifs agrégés
par mois x district x tranche d'âge x sexe (et par semaine épidémiologique pour le
seuil). Les indicateurs sont recalculés dans le navigateur avec les définitions de
src/indicateurs.py. Le filtre de période se fait au mois près.

La concordance avec l'application Streamlit est contrôlée par
scripts/verification_page_web.py, qui exécute app.py et compare ses chiffres
à ceux du code JavaScript de la page.

Usage : python scripts/page_web.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
from src import indicateurs as ind  # noqa: E402

CLEAN = RACINE / "data" / "clean"
SORTIE = RACINE / "web" / "index.html"
DEPOT = "https://github.com/ismaelkodjo/surveillance-paludisme"
APPLI = "https://ismaelkodjo.github.io/surveillance-paludisme/"

TRANCHES = ["0-4 ans", "5-14 ans", "15 ans et +"]
SEXES = ["Féminin", "Masculin", "Non renseigné"]
MOIS_FR = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août",
           "sept.", "oct.", "nov.", "déc."]


def donnees() -> tuple[dict, dict]:
    """Agrégats intégrés à la page (D) et métadonnées (META)."""
    df = pd.read_csv(CLEAN / "consultations_clean.csv", parse_dates=["date_consultation"])
    mens = pd.read_csv(CLEAN / "mensuel_district.csv")
    coords = pd.read_csv(CLEAN / "coordonnees_districts.csv")

    districts = sorted(df["district"].unique())
    mois = sorted(mens["periode"].unique())
    periode = df["date_consultation"].dt.strftime("%Y-%m")
    assert set(periode) <= set(mois), "mois de consultation absent de la table mensuelle"
    nd, nt, ns, nm = len(districts), len(TRANCHES), len(SEXES), len(mois)

    d = df["district"].map({v: k for k, v in enumerate(districts)}).to_numpy()
    t = df["tranche_age"].map({v: k for k, v in enumerate(TRANCHES)}).to_numpy()
    s = df["sexe"].map({v: k for k, v in enumerate(SEXES)}).to_numpy()
    m = periode.map({v: k for k, v in enumerate(mois)}).to_numpy()
    assert not np.isnan(np.stack([d, t, s, m]).astype(float)).any(), "catégorie inconnue"
    cellule = ((m * nd + d) * nt + t) * ns + s

    teste, conf = ind.est_teste(df), ind.est_confirme(df)
    grave, deces = ind.est_grave(df), ind.est_deces(df)
    masques = {
        "n": pd.Series(True, index=df.index), "t": teste, "tp": teste & conf, "c": conf,
        "cg": conf & grave, "g": grave, "gd": grave & deces,
        "ce": conf & df["femme_enceinte"].eq("oui"), "ch": conf & df["hospitalise"].eq("oui"),
        "gh": grave & df["hospitalise"].eq("oui"),
    }
    taille = nm * nd * nt * ns
    cube = {k: np.bincount(cellule, weights=v.to_numpy(int), minlength=taille).astype(int).tolist()
            for k, v in masques.items()}

    # Semaines épidémiologiques : cas confirmés et consultations par semaine x district x âge x sexe
    heb = ind.serie_hebdomadaire(df)
    semaines = [[int(a), int(w), dt.strftime("%Y-%m-%d")]
                for a, w, dt in zip(heb["annee_epi"], heb["semaine_epi"], heb["debut_semaine"])]
    nw = len(semaines)
    rang = {(a, w): k for k, (a, w, _) in enumerate(semaines)}
    w = np.array([rang[(a, s_)] for a, s_ in zip(df["annee_epi"], df["semaine_epi"])])
    cle_w = ((d * nt + t) * ns + s) * nw + w
    wn = np.bincount(cle_w, minlength=nd * nt * ns * nw).astype(int).tolist()
    wc = np.bincount(cle_w, weights=conf.to_numpy(int), minlength=nd * nt * ns * nw).astype(int).tolist()

    # Signe de gravité des cas graves (liste creuse)
    signes = df.loc[grave, "signe_gravite"].value_counts().index.tolist()
    g = pd.DataFrame({"m": m, "d": d, "t": t, "s": s, "k": df["signe_gravite"]})[grave.to_numpy()]
    g["k"] = g["k"].map({v: k for k, v in enumerate(signes)})
    lignes_signes = g.groupby(["m", "d", "t", "s", "k"]).size().reset_index().to_numpy().tolist()

    mens = mens.assign(m=mens["periode"].map({v: k for k, v in enumerate(mois)}),
                       d=mens["district"].map({v: k for k, v in enumerate(districts)}))
    mens = mens.sort_values(["d", "m"])
    colonnes = ["m", "d", "population", "population_moins_5_ans", "pluviometrie_mm",
                "jours_rupture_tdr", "jours_rupture_act", "stock_tdr_debut", "stock_act_debut"]
    lignes_mens = [[int(r[0]), int(r[1]), int(r[2]), int(r[3]), float(r[4]), *map(int, r[5:])]
                   for r in mens[colonnes].itertuples(index=False)]

    co = coords.set_index("district").loc[districts]
    D = {"cube": cube, "wn": wn, "wc": wc, "signes": lignes_signes, "mens": lignes_mens}
    META = {
        "districts": districts, "tranches": TRANCHES, "sexes": SEXES, "mois": mois,
        "moisFr": [f"{MOIS_FR[int(p[5:]) - 1]} {p[:4]}" for p in mois],
        "semaines": semaines, "signes": signes,
        "coords": co[["latitude", "longitude"]].to_numpy().tolist(),
    }
    return D, META


# Fonctions de calcul : utilisées par la page ET par la vérification (Node.js)
CALC = r"""
const ND = META.districts.length, NT = META.tranches.length, NS = META.sexes.length;
const NM = META.mois.length, NW = META.semaines.length;
const CHAMPS = ["n", "t", "tp", "c", "cg", "g", "gd", "ce", "ch", "gh"];
const MENS = D.mens.map(([m, d, pop, pop5, pluie, rt, ra, st, sa]) => ({m, d, pop, pop5, pluie, rt, ra, st, sa}));
const ratio = (a, b, k = 100) => (b ? a / b * k : null);
const somme = (v) => v.reduce((x, y) => x + y, 0);
const moyenne = (v) => somme(v) / v.length;

function nouveau() { const a = {c5: 0}; for (const k of CHAMPS) a[k] = 0; return a; }

// Somme des cellules mois x district x tranche x sexe retenues, regroupées par clé.
// Les groupes sans consultation sont absents, comme avec pandas groupby.
function cumul(f, cle) {
  const out = new Map();
  for (let m = f.m0; m <= f.m1; m++) for (const d of f.d) for (const t of f.t) for (const s of f.s) {
    const i = ((m * ND + d) * NT + t) * NS + s;
    if (!D.cube.n[i]) continue;
    const k = cle ? cle(m, d, t, s) : 0;
    let a = out.get(k);
    if (!a) out.set(k, (a = nouveau()));
    for (const ch of CHAMPS) a[ch] += D.cube[ch][i];
    if (t === 0) a.c5 += D.cube.c[i];   // tranche 0 : moins de 5 ans
  }
  return out;
}
const cles = (map) => [...map.keys()].sort((a, b) => a - b);

function indicateurs(a) {
  return {
    suspects: a.n, confirmes: a.c, tauxTest: ratio(a.t, a.n), positivite: ratio(a.tp, a.t),
    pctGraves: ratio(a.cg, a.c), letalite: ratio(a.gd, a.g), moins5: ratio(a.c5, a.c),
    enceintes: ratio(a.ce, a.c), hospit: ratio(a.ch, a.c),
  };
}

function lignesMens(f, toutePeriode = false) {
  const sel = new Set(f.d);
  return MENS.filter((r) => sel.has(r.d) && (toutePeriode || (r.m >= f.m0 && r.m <= f.m1)));
}

// Population moyenne de la période par district (ind.population_moyenne avant la somme)
function populationParDistrict(lignes, col) {
  const acc = new Map();
  for (const r of lignes) { const v = acc.get(r.d) || []; v.push(r[col]); acc.set(r.d, v); }
  return new Map(cles(acc).map((d) => [d, moyenne(acc.get(d))]));
}

const iso = (t) => new Date(t).toISOString().slice(0, 10);
function bornes(f) {
  const [a0, m0] = META.mois[f.m0].split("-").map(Number), [a1, m1] = META.mois[f.m1].split("-").map(Number);
  return {debut: iso(Date.UTC(a0, m0 - 1, 1)), fin: iso(Date.UTC(a1, m1, 0)), debutMoins6: iso(Date.UTC(a0, m0 - 1, 1 - 6))};
}

// Cas confirmés par semaine épidémiologique et seuil (ind.serie_hebdomadaire, ind.seuil_epidemique)
function hebdomadaire(f) {
  const h = [];
  for (let w = 0; w < NW; w++) {
    let n = 0, cas = 0;
    for (const d of f.d) for (const t of f.t) for (const s of f.s) {
      const k = ((d * NT + t) * NS + s) * NW + w;
      n += D.wn[k]; cas += D.wc[k];
    }
    const [annee, semaine, debut] = META.semaines[w];
    if (n > 0 && annee >= 2023 && annee <= 2025) h.push({annee, semaine, debut, cas});
  }
  for (const l of h) {
    const v = h.filter((r) => {
      const e = Math.abs(r.semaine - l.semaine);
      return r.annee < l.annee && Math.min(e, 52 - e) <= 2;
    }).map((r) => r.cas);
    if (v.length < 2) { l.seuil = null; continue; }
    const mu = moyenne(v);
    l.seuil = mu + 2 * Math.sqrt(somme(v.map((x) => (x - mu) ** 2)) / (v.length - 1));
  }
  for (const l of h) l.alerte = l.seuil !== null && l.cas > l.seuil;
  const b = bornes(f);
  return h.filter((l) => l.debut >= b.debutMoins6 && l.debut <= b.fin);
}

function pearson(x, y) {
  if (x.length < 2) return null;
  const mx = moyenne(x), my = moyenne(y);
  let sxy = 0, sxx = 0, syy = 0;
  for (let i = 0; i < x.length; i++) { sxy += (x[i] - mx) * (y[i] - my); sxx += (x[i] - mx) ** 2; syy += (y[i] - my) ** 2; }
  return sxx && syy ? sxy / Math.sqrt(sxx * syy) : null;
}
function rangs(v) {   // rang moyen en cas d'égalité (pandas rank)
  const o = v.map((x, i) => [x, i]).sort((a, b) => a[0] - b[0]), r = new Array(v.length);
  for (let i = 0; i < o.length;) {
    let j = i; while (j + 1 < o.length && o[j + 1][0] === o[i][0]) j++;
    for (let k = i; k <= j; k++) r[o[k][1]] = (i + j) / 2 + 1;
    i = j + 1;
  }
  return r;
}
const spearman = (x, y) => (x.length < 3 ? null : pearson(rangs(x), rangs(y)));

function calculer(f) {
  const tot = cumul(f).get(0) || nouveau();
  const lm = lignesMens(f);
  const moins5 = f.t.length === 1 && f.t[0] === 0;
  const popDistrict = populationParDistrict(lm, "pop");
  const pop = lm.length ? somme([...populationParDistrict(lm, moins5 ? "pop5" : "pop").values()]) : null;
  const R = {nb: tot.n, bornes: bornes(f)};

  // Vue d'ensemble
  R.vue = {...indicateurs(tot), population: pop, typePop: moins5 ? "<5 ans" : "totale",
    incidence: pop ? tot.c / pop * 1000 : null,
    filtreDemo: f.t.length !== NT || f.s.length !== NS, hebdo: hebdomadaire(f)};

  // Districts (trié par incidence décroissante)
  const parD = cumul(f, (m, d) => d);
  R.districts = cles(parD).map((d) => {
    const a = parD.get(d), p = popDistrict.has(d) ? popDistrict.get(d) : null;
    return {d, ...indicateurs(a), population: p, incidence: p ? a.c / p * 1000 : null};
  }).sort((x, y) => y.incidence - x.incidence);

  // Cas graves
  const parM = cumul(f, (m) => m), parT = cumul(f, (m, d, t) => t);
  const sel = {d: new Set(f.d), t: new Set(f.t), s: new Set(f.s)};
  const nSigne = META.signes.map(() => 0);
  for (const [m, d, t, s, k, n] of D.signes)
    if (m >= f.m0 && m <= f.m1 && sel.d.has(d) && sel.t.has(t) && sel.s.has(s)) nSigne[k] += n;
  R.graves = {
    nb: tot.g, deces: tot.gd, letalite: ratio(tot.gd, tot.g), hospit: ratio(tot.gh, tot.g),
    mensuel: cles(parM).filter((m) => parM.get(m).g > 0).map((m) => ({m, g: parM.get(m).g, deces: parM.get(m).gd})),
    signes: META.signes.map((signe, k) => ({signe, n: nSigne[k]})).filter((x) => x.n > 0).sort((a, b) => a.n - b.n),
    tranches: cles(parT).filter((t) => parT.get(t).g > 0)
      .map((t) => ({t, g: parT.get(t).g, deces: parT.get(t).gd, letalite: parT.get(t).gd / parT.get(t).g * 100})),
    districts: cles(parD).filter((d) => parD.get(d).g > 0).map((d) => {
      const a = parD.get(d);
      return {d, pctGraves: ratio(a.cg, a.c), letalite: ratio(a.gd, a.g), g: a.g, deces: a.gd};
    }),
  };

  // Pluviométrie : séries mensuelles complètes (pour le décalage), cas de la période seulement
  const parDM = cumul(f, (m, d) => d * NM + m);
  const lp = lignesMens(f, true).map((r) => {
    const cas = parDM.has(r.d * NM + r.m) ? parDM.get(r.d * NM + r.m).c : 0;
    return {...r, cas, incidence: cas / r.pop * 1000};
  }).sort((a, b) => a.d - b.d || a.m - b.m);
  for (let i = 0; i < lp.length; i++)
    lp[i].lag = [0, 1, 2].map((k) => (i - k >= 0 && lp[i - k].d === lp[i].d ? lp[i - k].pluie : null));
  const dansPeriode = lp.filter((r) => r.m >= f.m0 && r.m <= f.m1);
  const serie = [];
  for (let m = f.m0; m <= f.m1; m++) {
    const r = dansPeriode.filter((x) => x.m === m);
    if (r.length) serie.push({m, pluie: moyenne(r.map((x) => x.pluie)), cas: somme(r.map((x) => x.cas))});
  }
  const correlations = [0, 1, 2].map((k) => {
    const s = dansPeriode.filter((r) => r.lag[k] !== null);
    const x = s.map((r) => r.incidence), y = s.map((r) => r.lag[k]);
    return {lag: k, pearson: pearson(x, y), spearman: spearman(x, y), n: s.length};
  });
  let meilleur = null;
  for (const c of correlations) if (c.pearson !== null && (meilleur === null || c.pearson > meilleur.pearson)) meilleur = c;
  R.pluie = {serie, correlations, meilleur,
    points: dansPeriode.map((r) => ({d: r.d, incidence: r.incidence, lag: r.lag}))};

  // Intrants (données mensuelles par district : filtres âge et sexe sans effet, sauf taux de test)
  const comp = new Map();
  for (const r of lm) {
    const a = parDM.get(r.d * NM + r.m);
    if (!a) continue;
    const k = r.rt > 0 ? "Mois avec rupture TDR" : "Sans rupture";
    const v = comp.get(k) || []; v.push(ratio(a.t, a.n)); comp.set(k, v);
  }
  const moisPresents = [...new Set(lm.map((r) => r.m))].sort((a, b) => a - b);
  const districtsPresents = [...new Set(lm.map((r) => r.d))].sort((a, b) => a - b);
  const carte = (col) => districtsPresents.map((d) => moisPresents.map((m) => {
    const r = lm.find((x) => x.d === d && x.m === m); return r ? r[col] : null;
  }));
  R.intrants = {
    tdr: somme(lm.map((r) => r.rt)), act: somme(lm.map((r) => r.ra)), nb: lm.length,
    nbRuptTdr: lm.filter((r) => r.rt > 0).length, nbRuptAct: lm.filter((r) => r.ra > 0).length,
    mois: moisPresents, districts: districtsPresents, carte: {TDR: carte("rt"), ACT: carte("ra")},
    comparaison: [...comp.keys()].sort().map((k) => ({groupe: k, moyenne: moyenne(comp.get(k)), n: comp.get(k).length})),
    stock: moisPresents.map((m) => {
      const r = lm.filter((x) => x.m === m);
      return {m, tdr: somme(r.map((x) => x.st)), act: somme(r.map((x) => x.sa))};
    }),
    detail: lm.filter((r) => r.rt > 0 || r.ra > 0).sort((a, b) => a.m - b.m || a.d - b.d),
  };
  return R;
}
"""

HTML = r"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Surveillance du paludisme</title>
<meta name="description" content="Tableau de bord de surveillance épidémiologique du paludisme : 22 000 consultations pour fièvre, 6 districts, 2023-2025 (données fictives).">
<style>
:root{--marine:#0B3C5D;--bleu:#2a78d6;--orange:#eb6834;--aqua:#1baf7a;--rouge:#c0392b;
--fond:#F4F6F8;--carte:#FFFFFF;--bord:#D9DCE0;--texte:#252423;--gris:#5B6770}
*{box-sizing:border-box}
body{margin:0;background:var(--fond);color:var(--texte);font-family:"Segoe UI",Arial,Helvetica,sans-serif;font-size:14px;line-height:1.4}
header{background:var(--marine);color:#fff}
.wrap{max-width:1240px;margin:0 auto;padding:0 16px}
header .wrap{padding-top:16px;padding-bottom:0}
header h1{margin:0;font-size:22px;font-weight:600}
header p{margin:4px 0 0;font-size:13px;color:#D6E2EC}
nav{display:flex;gap:4px;margin-top:12px;overflow-x:auto}
nav button{font:inherit;font-size:13px;padding:8px 12px;border:0;border-radius:6px 6px 0 0;background:transparent;color:#D6E2EC;cursor:pointer;white-space:nowrap}
nav button[aria-selected="true"]{background:var(--fond);color:var(--marine);font-weight:600}
nav button:focus-visible{outline:2px solid #fff;outline-offset:-2px}
.filtres{position:sticky;top:0;z-index:5;background:#E4ECF2;border-bottom:1px solid var(--bord)}
.filtres .wrap{display:flex;flex-wrap:wrap;gap:10px 16px;align-items:end;padding-top:10px;padding-bottom:10px}
.filtres label,.filtres .champ{display:flex;flex-direction:column;gap:4px;font-size:12px;font-weight:600;color:var(--gris)}
.filtres select,.multi summary{font:inherit;font-weight:400;padding:6px 8px;min-width:120px;border:1px solid #9FB3C8;border-radius:4px;background:#fff;color:var(--texte);cursor:pointer}
.multi{position:relative}
.multi summary{list-style:none;min-width:150px}
.multi summary::-webkit-details-marker{display:none}
.multi summary::after{content:"";float:right;margin:7px 0 0 8px;border:5px solid transparent;border-top-color:var(--gris)}
.multi .opts{position:absolute;top:100%;left:0;z-index:6;margin-top:2px;background:#fff;border:1px solid #9FB3C8;border-radius:4px;padding:6px 0;min-width:100%;box-shadow:0 4px 12px rgba(0,0,0,.12)}
.multi .opts label{flex-direction:row;align-items:center;gap:8px;padding:5px 12px;font-weight:400;color:var(--texte);white-space:nowrap;cursor:pointer}
.multi .opts label:hover{background:#EAF2F8}
.filtres button{font:inherit;padding:6px 12px;border:1px solid var(--marine);border-radius:4px;background:#fff;color:var(--marine);cursor:pointer}
.filtres :focus-visible,.multi summary:focus-visible{outline:2px solid var(--bleu);outline-offset:2px}
.filtres .eff{margin-left:auto;font-size:13px;color:var(--gris)}
h2{font-size:19px;color:var(--marine);margin:22px 0 4px}
.sous{font-size:13px;color:var(--gris);margin:0 0 12px}
h3.sec{font-size:15px;color:var(--marine);margin:22px 0 8px;padding-bottom:6px;border-bottom:2px solid var(--bord)}
.cartes{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;margin-bottom:10px}
.cartes.quatre{grid-template-columns:repeat(4,1fr)}
.kpi{background:var(--carte);border:1px solid var(--bord);border-radius:6px;padding:12px 10px;text-align:center}
.kpi .l{font-size:12px;color:var(--gris);min-height:32px;display:flex;align-items:center;justify-content:center}
.kpi .v{font-size:24px;font-weight:600;color:var(--marine);margin-top:4px}
.kpi .s{font-size:11px;color:var(--gris);margin-top:2px}
.grille{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:14px}
.grille.un{grid-template-columns:1fr}
.grille.unDeux{grid-template-columns:1fr 2fr}
.bloc{background:var(--carte);border:1px solid var(--bord);border-radius:6px;padding:12px 14px;min-width:0}
.bloc h4{margin:0 0 4px;font-size:14px}
.note{font-size:12px;color:var(--gris);margin:8px 0 0}
.cv{position:relative;height:300px}
.cv.haut{height:400px}
.defile{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{padding:6px 8px;border-bottom:1px solid var(--bord);text-align:right;white-space:nowrap}
th:first-child,td:first-child{text-align:left}
th{background:var(--marine);color:#fff;font-weight:600}
#t-ruptures td:nth-child(2),#t-ruptures th:nth-child(2){text-align:left}
table.carte th,table.carte td{padding:4px 3px;font-size:11px;text-align:center;border:2px solid #fff}
table.carte th{background:#fff;color:var(--gris);font-weight:400}
table.carte td:first-child,table.carte th:first-child{text-align:left;color:var(--texte)}
.message{padding:10px 14px;border-radius:6px;margin:12px 0;font-size:14px}
.message.ok{background:#E3F4EC;color:#14613F}
.message.alerte{background:#FBE6E4;color:#8E2A1F}
.message.info{background:#E6F0FB;color:#1B4F8C}
.radio{display:flex;gap:14px;flex-wrap:wrap;margin:0 0 8px;font-size:13px}
.radio label{display:flex;gap:6px;align-items:center;cursor:pointer}
.legende-couleur{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--gris);margin-top:6px}
.legende-couleur span.barre{display:inline-block;width:140px;height:10px;border-radius:2px}
footer{font-size:12px;color:var(--gris);margin:28px 0 20px;line-height:1.6}
footer a{color:var(--bleu)}
[hidden]{display:none!important}
@media (max-width:1000px){.cartes{grid-template-columns:repeat(3,1fr)}.cartes.quatre{grid-template-columns:repeat(2,1fr)}.grille,.grille.unDeux{grid-template-columns:1fr}}
@media (max-width:560px){.cartes{grid-template-columns:repeat(2,1fr)}.filtres label,.filtres .champ{flex:1 1 45%}.filtres select,.multi summary{min-width:0;width:100%}.filtres .eff{margin-left:0}header h1{font-size:18px}.kpi .v{font-size:20px}}
</style>
</head>
<body>
<header><div class="wrap">
<h1>Surveillance du paludisme</h1>
<p>22 000 consultations pour fièvre, 6 districts, 2023-2025. Données fictives. Version web de l'application Streamlit.</p>
<nav role="tablist" aria-label="Pages du tableau de bord">
  <button type="button" role="tab" data-page="vue">Vue d'ensemble</button>
  <button type="button" role="tab" data-page="districts">Districts</button>
  <button type="button" role="tab" data-page="graves">Cas graves et létalité</button>
  <button type="button" role="tab" data-page="pluviometrie">Pluviométrie</button>
  <button type="button" role="tab" data-page="intrants">Intrants</button>
</nav>
</div></header>

<div class="filtres"><div class="wrap">
<label>Du mois<select id="f-m0"></select></label>
<label>Au mois<select id="f-m1"></select></label>
<div class="champ">District<details class="multi" id="f-d"></details></div>
<div class="champ">Tranche d'âge<details class="multi" id="f-t"></details></div>
<div class="champ">Sexe<details class="multi" id="f-s"></details></div>
<button type="button" id="raz">Réinitialiser</button>
<span class="eff" id="eff" aria-live="polite"></span>
</div></div>

<main class="wrap">
<div class="message alerte" id="vide" hidden></div>

<section id="p-vue" data-titre="vue">
<h2>Vue d'ensemble</h2>
<p class="sous" id="vue-sous"></p>
<div class="cartes" id="vue-kpi1"></div>
<div class="cartes" id="vue-kpi2"></div>
<p class="note" id="vue-note-pop" hidden>Filtre âge/sexe actif : l'incidence est rapportée à la population totale (pas de dénominateur par sexe ou 5-14 / 15+ ans).</p>
<h3 class="sec">Cas confirmés par semaine épidémiologique</h3>
<div class="bloc"><div class="cv haut"><canvas id="g-hebdo" role="img" aria-label="Cas confirmés par semaine et seuil épidémique"></canvas></div>
<p class="note">Seuil d'une semaine <i>w</i> de l'année <i>A</i> = moyenne + 2 écarts-types des semaines <i>w</i>-2 à <i>w</i>+2 de toutes les années antérieures à <i>A</i>. Pas de seuil en 2023 (aucune année de référence).</p></div>
<div class="message" id="vue-alerte"></div>
<div class="bloc defile" id="vue-alertes-bloc"><table id="t-alertes"></table></div>
</section>

<section id="p-districts" data-titre="districts" hidden>
<h2>Comparaison des districts</h2>
<div class="grille">
  <div class="bloc"><h4>Incidence pour 1 000 habitants (période)</h4><div class="cv"><canvas id="g-incidence" role="img" aria-label="Incidence par district"></canvas></div></div>
  <div class="bloc"><h4>Taux de positivité (%)</h4><div class="cv"><canvas id="g-positivite" role="img" aria-label="Taux de positivité par district"></canvas></div></div>
</div>
<h3 class="sec">Carte (bulles)</h3>
<div class="bloc"><div class="cv haut"><canvas id="g-carte" role="img" aria-label="Carte des districts : cas confirmés et incidence"></canvas></div>
<div class="legende-couleur">Incidence /1 000 : <span id="carte-min"></span><span class="barre" id="carte-barre"></span><span id="carte-max"></span></div>
<p class="note">Taille = cas confirmés ; couleur = incidence. Districts et coordonnées <b>fictifs</b> (positions approximatives choisies pour l'illustration, pas de limites administratives).</p></div>
<h3 class="sec">Tableau des indicateurs</h3>
<div class="bloc defile"><table id="t-districts"></table></div>
</section>

<section id="p-graves" data-titre="graves" hidden>
<h2>Cas graves et létalité</h2>
<div class="cartes quatre" id="graves-kpi"></div>
<div id="graves-contenu">
<div class="grille un"><div class="bloc"><h4>Cas graves et décès par mois</h4><div class="cv"><canvas id="g-graves-mois" role="img" aria-label="Cas graves et décès par mois"></canvas></div></div></div>
<div class="grille">
  <div class="bloc"><h4>Signe de gravité principal</h4><div class="cv"><canvas id="g-signes" role="img" aria-label="Signe de gravité principal"></canvas></div></div>
  <div class="bloc"><h4>Létalité par tranche d'âge (%)</h4><div class="cv"><canvas id="g-let-age" role="img" aria-label="Létalité par tranche d'âge"></canvas></div></div>
</div>
<div class="grille un"><div class="bloc defile"><table id="t-graves"></table>
<p class="note">Létalité = décès / cas de paludisme grave. Les effectifs de décès sont faibles : interpréter les écarts entre districts avec prudence.</p></div></div>
</div>
<div class="message info" id="graves-aucun" hidden>Aucun cas grave sur la sélection.</div>
</section>

<section id="p-pluviometrie" data-titre="pluviometrie" hidden>
<h2>Pluviométrie et cas confirmés</h2>
<div class="bloc"><h4>Pluie mensuelle et cas confirmés (double axe)</h4><div class="cv haut"><canvas id="g-pluie" role="img" aria-label="Pluie mensuelle et cas confirmés"></canvas></div></div>
<h3 class="sec">Corrélation avec décalage</h3>
<div class="grille unDeux">
  <div class="bloc"><table id="t-corr"></table><div class="message info" id="corr-max"></div></div>
  <div class="bloc"><div class="radio" role="radiogroup" aria-label="Décalage affiché" id="r-lag"></div>
    <div class="cv"><canvas id="g-nuage" role="img" aria-label="Incidence mensuelle selon la pluie décalée"></canvas></div></div>
</div>
<p class="note">Corrélation écologique sur données agrégées (district × mois), toutes deux saisonnières : elle décrit le calendrier de transmission, pas une causalité.</p>
</section>

<section id="p-intrants" data-titre="intrants" hidden>
<h2>Intrants : TDR et ACT</h2>
<div class="cartes quatre" id="intrants-kpi"></div>
<div class="bloc"><div class="radio" role="radiogroup" aria-label="Intrant" id="r-produit"></div>
<h4 id="carte-titre"></h4><div class="defile"><table class="carte" id="t-carte"></table></div></div>
<div class="grille">
  <div class="bloc"><h4>Stock en début de mois (districts sélectionnés)</h4><div class="cv"><canvas id="g-stock" role="img" aria-label="Stock de TDR et d'ACT en début de mois"></canvas></div></div>
  <div class="bloc"><h4>Taux de test moyen selon la rupture de TDR (%)</h4><div class="cv"><canvas id="g-rupture" role="img" aria-label="Taux de test selon la rupture de TDR"></canvas></div></div>
</div>
<h3 class="sec">Détail des ruptures</h3>
<div class="bloc defile"><table id="t-ruptures"></table>
<p class="note">Les données d'intrants sont mensuelles par district : les filtres âge et sexe ne s'y appliquent pas.</p></div>
</section>

<footer>
Définitions : cas suspect = consultation pour fièvre ; cas testé = TDR ou goutte épaisse ; cas confirmé = test positif.
Incidence = cas confirmés / population moyenne de la période × 1 000. Létalité = décès / cas de paludisme grave.
Les chiffres sont recalculés à partir d'effectifs agrégés (mois × district × tranche d'âge × sexe) et contrôlés contre l'application Streamlit.<br>
<a href="__DEPOT__">Code et méthode sur GitHub</a> |
<a href="__APPLI__">Application Streamlit complète (chargement plus long)</a> |
SAKPANI Nanliebe, <a href="https://www.linkedin.com/in/nanliebesakpani">LinkedIn</a>
</footer>
</main>

<script>
const D = __DATA__;
const META = __META__;
__CALC__
</script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<script>
const C = {bleu:"#2a78d6", orange:"#eb6834", aqua:"#1baf7a", rouge:"#e34948", gris:"#8a8984"};
const COUL_DISTRICTS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300"];
const BLEUS = [[158,202,225],[107,174,214],[66,146,198],[33,113,181],[8,81,156],[8,48,107]];
const ORANGES = [[255,245,235],[254,230,206],[253,208,162],[253,174,107],[253,141,60],[241,105,19],[217,72,1],[166,54,3],[127,39,4]];
const $ = (id) => document.getElementById(id);
const nd = (v) => v === null || v === undefined || Number.isNaN(v);
function fmtNb(v, dec = 0) {
  if (nd(v)) return "n.d.";
  const [e, d] = Math.abs(v).toFixed(dec).split(".");
  return (v < 0 ? "-" : "") + e.replace(/\B(?=(\d{3})+$)/g, " ") + (d ? "," + d : "");
}
const fmtPct = (v, dec = 1) => (nd(v) ? "n.d." : v.toFixed(dec).replace(".", ",") + " %");
const dateFr = (iso) => iso.slice(8, 10) + "/" + iso.slice(5, 7) + "/" + iso.slice(0, 4);
function couleur(gamme, x) {
  x = Math.max(0, Math.min(1, nd(x) ? 0 : x)) * (gamme.length - 1);
  const i = Math.min(Math.floor(x), gamme.length - 2), f = x - i;
  return "rgb(" + gamme[i].map((c, k) => Math.round(c + f * (gamme[i + 1][k] - c))).join(",") + ")";
}

Chart.defaults.font.family = '"Segoe UI", Arial, sans-serif';
Chart.defaults.color = "#3B3A39";
Chart.defaults.plugins.legend.labels.boxWidth = 12;
Chart.defaults.plugins.legend.position = "bottom";
Chart.defaults.maintainAspectRatio = false;
Chart.defaults.animation = false;
const GRILLE = {color: "rgba(128,128,128,.2)"};

const graphes = {};
function graphe(id, cfg) {
  if (graphes[id]) graphes[id].destroy();
  graphes[id] = new Chart($(id), cfg);
}
function barresH(id, labels, data, fmt, max) {
  graphe(id, {type: "bar", data: {labels, datasets: [{data, backgroundColor: C.bleu}]},
    options: {indexAxis: "y", plugins: {legend: {display: false}, tooltip: {callbacks: {label: (c) => fmt(c.raw)}}},
      scales: {x: {beginAtZero: true, max, grid: GRILLE}, y: {grid: {display: false}}}},
    plugins: [etiquettes(fmt)]});
}
// Valeur écrite au bout de chaque barre (comme text_auto de Plotly)
function etiquettes(fmt) {
  return {id: "etiquettes", afterDatasetsDraw(chart) {
    const ctx = chart.ctx; ctx.save(); ctx.font = "11px " + Chart.defaults.font.family; ctx.fillStyle = "#3B3A39";
    chart.data.datasets.forEach((ds, i) => chart.getDatasetMeta(i).data.forEach((el, j) => {
      if (nd(ds.data[j])) return;
      const h = chart.options.indexAxis === "y";
      ctx.textAlign = h ? "left" : "center"; ctx.textBaseline = h ? "middle" : "bottom";
      ctx.fillText(fmt(ds.data[j]), h ? el.x + 4 : el.x, h ? el.y : el.y - 3);
    }));
    ctx.restore();
  }};
}
function kpi(libelle, valeur, aide) {
  return `<div class="kpi" title="${aide || ""}"><div class="l">${libelle}</div><div class="v">${valeur}</div>${aide ? `<div class="s">${aide}</div>` : ""}</div>`;
}
function tableau(id, entetes, lignes) {
  $(id).innerHTML = "<thead><tr>" + entetes.map((e) => `<th scope="col">${e}</th>`).join("") + "</tr></thead><tbody>" +
    lignes.map((l) => "<tr>" + l.map((v) => `<td>${v}</td>`).join("") + "</tr>").join("") + "</tbody>";
}

// ---------------------------------------------------------------- filtres
const TOUS = {d: META.districts.map((_, k) => k), t: META.tranches.map((_, k) => k), s: META.sexes.map((_, k) => k)};
for (const id of ["f-m0", "f-m1"]) $(id).innerHTML = META.moisFr.map((l, k) => `<option value="${k}">${l}</option>`).join("");
function multi(id, libelles) {
  $(id).innerHTML = "<summary></summary><div class=\"opts\">" +
    libelles.map((l, k) => `<label><input type="checkbox" value="${k}" checked>${l}</label>`).join("") + "</div>";
}
multi("f-d", META.districts); multi("f-t", META.tranches); multi("f-s", META.sexes);
function coches(id) { return [...$(id).querySelectorAll("input:checked")].map((i) => +i.value); }
function resume(id, n) {
  const c = coches(id), libelles = [...$(id).querySelectorAll("label")].map((l) => l.textContent);
  $(id).querySelector("summary").textContent = c.length === n ? "Tous" : c.length === 0 ? "Aucun" : c.length === 1 ? libelles[c[0]] : `${c.length} sur ${n}`;
}
function raz() {
  $("f-m0").value = 0; $("f-m1").value = META.mois.length - 1;
  for (const id of ["f-d", "f-t", "f-s"]) $(id).querySelectorAll("input").forEach((i) => (i.checked = true));
}
document.addEventListener("click", (e) => {
  document.querySelectorAll("details.multi[open]").forEach((d) => { if (!d.contains(e.target)) d.open = false; });
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") document.querySelectorAll("details.multi[open]").forEach((d) => { d.open = false; d.querySelector("summary").focus(); });
});

let R = null, page = "vue", lag = 1, produit = "TDR";
function maj() {
  let m0 = +$("f-m0").value, m1 = +$("f-m1").value;
  if (m1 < m0) { m1 = m0; $("f-m1").value = m1; }
  const f = {m0, m1, d: coches("f-d"), t: coches("f-t"), s: coches("f-s")};
  resume("f-d", META.districts.length); resume("f-t", META.tranches.length); resume("f-s", META.sexes.length);
  const vide = !(f.d.length && f.t.length && f.s.length);
  R = vide ? null : calculer(f);
  if (R) R.f = f;
  const message = vide ? "Sélectionnez au moins une valeur pour chaque filtre." : R.nb === 0 ? "Aucune consultation ne correspond aux filtres." : "";
  $("vide").textContent = message; $("vide").hidden = !message;
  $("eff").textContent = R ? `${fmtNb(R.nb)} consultations sélectionnées` : "";
  afficher();
}
function afficher() {
  for (const b of document.querySelectorAll("nav button")) b.setAttribute("aria-selected", b.dataset.page === page);
  for (const s of document.querySelectorAll("main section")) s.hidden = !R || R.nb === 0 || s.dataset.titre !== page;
  if (!R || R.nb === 0) return;
  ({vue: pageVue, districts: pageDistricts, graves: pageGraves, pluviometrie: pagePluie, intrants: pageIntrants})[page]();
}

// ---------------------------------------------------------------- pages
function pageVue() {
  const v = R.vue, b = R.bornes;
  $("vue-sous").textContent = `Du ${dateFr(b.debut)} au ${dateFr(b.fin)} · ${R.f.d.length} district(s)`;
  $("vue-kpi1").innerHTML = kpi("Cas suspects (fièvre)", fmtNb(v.suspects)) + kpi("Cas confirmés", fmtNb(v.confirmes)) +
    kpi("Incidence /1 000 hab.", fmtNb(v.incidence, 2), `Cumulée sur la période, population ${v.typePop}`) +
    kpi("Taux de positivité", fmtPct(v.positivite), "Tests positifs / cas testés") +
    kpi("Taux de test", fmtPct(v.tauxTest), "Cas testés / cas suspects");
  $("vue-kpi2").innerHTML = kpi("% cas graves", fmtPct(v.pctGraves), "Parmi les cas confirmés") +
    kpi("Létalité (cas graves)", fmtPct(v.letalite), "Décès / cas de paludisme grave") +
    kpi("% moins de 5 ans", fmtPct(v.moins5), "Parmi les cas confirmés") +
    kpi("% femmes enceintes", fmtPct(v.enceintes), "Parmi les cas confirmés") +
    kpi("Taux d'hospitalisation", fmtPct(v.hospit), "Cas confirmés hospitalisés");
  $("vue-note-pop").hidden = !(v.filtreDemo && v.typePop === "totale");
  const h = v.hebdo;
  graphe("g-hebdo", {type: "line", data: {labels: h.map((l) => dateFr(l.debut)), datasets: [
      {label: "Cas confirmés", data: h.map((l) => l.cas), borderColor: C.bleu, backgroundColor: C.bleu, borderWidth: 2, pointRadius: 0},
      {label: "Seuil épidémique (moy. + 2 ET)", data: h.map((l) => l.seuil), borderColor: C.gris, backgroundColor: C.gris, borderWidth: 2, borderDash: [6, 4], pointRadius: 0},
      {label: "Alerte (> seuil)", data: h.map((l) => (l.alerte ? l.cas : null)), showLine: false, pointStyle: "triangle", pointRadius: 7,
       backgroundColor: C.rouge, borderColor: "#fff", borderWidth: 1.5}]},
    options: {interaction: {mode: "index", intersect: false},
      plugins: {tooltip: {callbacks: {
        title: (it) => { const l = h[it[0].dataIndex]; return `S${l.semaine} ${l.annee} (lundi ${dateFr(l.debut)})`; },
        label: (c) => nd(c.raw) ? null : c.datasetIndex === 1 ? `Seuil : ${fmtNb(c.raw, 1)}` : c.datasetIndex === 2 ? `Alerte : ${c.raw} cas` : `${c.raw} cas`}}},
      scales: {x: {grid: {display: false}, ticks: {maxTicksLimit: 12, maxRotation: 0}}, y: {beginAtZero: true, grid: GRILLE, title: {display: true, text: "Cas / semaine"}}}}});
  const al = h.filter((l) => l.alerte);
  $("vue-alerte").className = "message " + (al.length ? "alerte" : "ok");
  $("vue-alerte").textContent = al.length ? `${al.length} semaine(s) au-dessus du seuil épidémique` : "Aucune semaine au-dessus du seuil épidémique sur la période.";
  $("vue-alertes-bloc").hidden = !al.length;
  tableau("t-alertes", ["Semaine épi.", "Lundi", "Cas", "Seuil", "Dépassement"], al.map((l) => [
    `S${String(l.semaine).padStart(2, "0")}-${l.annee}`, dateFr(l.debut), l.cas, fmtNb(l.seuil, 1),
    "+" + fmtNb((l.cas / l.seuil - 1) * 100, 0) + " %"]));
}

function pageDistricts() {
  const t = R.districts, nom = (x) => META.districts[x.d];
  const inc = [...t].sort((a, b) => b.incidence - a.incidence);
  barresH("g-incidence", inc.map(nom), inc.map((x) => x.incidence), (v) => fmtNb(v, 2));
  const pos = [...t].sort((a, b) => b.positivite - a.positivite);
  barresH("g-positivite", pos.map(nom), pos.map((x) => x.positivite), (v) => fmtNb(v, 1), Math.max(100, ...pos.map((x) => x.positivite ?? 0)));
  const vi = t.map((x) => x.incidence), lo = Math.min(...vi), hi = Math.max(...vi), cmax = Math.max(...t.map((x) => x.confirmes));
  const pt = (x) => (hi > lo ? (x.incidence - lo) / (hi - lo) : 1);
  graphe("g-carte", {type: "bubble", data: {datasets: [{data: t.map((x) => ({x: META.coords[x.d][1], y: META.coords[x.d][0],
      r: Math.max(3, 20 * Math.sqrt(x.confirmes / cmax)), info: x})),
      backgroundColor: t.map((x) => couleur(BLEUS, pt(x))), borderColor: "#fff", borderWidth: 1.5}]},
    options: {plugins: {legend: {display: false}, tooltip: {callbacks: {
        title: (it) => nom(it[0].raw.info),
        label: (c) => [`Cas confirmés : ${fmtNb(c.raw.info.confirmes)}`, `Incidence /1 000 : ${fmtNb(c.raw.info.incidence, 2)}`, `Positivité : ${fmtNb(c.raw.info.positivite, 1)} %`]}}},
      scales: {x: {min: -9, max: -4.8, grid: GRILLE, title: {display: true, text: "Longitude"}}, y: {min: 10.3, max: 14.4, grid: GRILLE, title: {display: true, text: "Latitude"}}}},
    plugins: [{id: "noms", afterDatasetsDraw(chart) {
      const ctx = chart.ctx; ctx.save(); ctx.font = "12px " + Chart.defaults.font.family; ctx.fillStyle = "#252423"; ctx.textAlign = "center";
      chart.getDatasetMeta(0).data.forEach((el, j) => ctx.fillText(nom(t[j]), el.x, el.y - chart.data.datasets[0].data[j].r - 4));
      ctx.restore();
    }}]});
  $("carte-min").textContent = fmtNb(lo, 2); $("carte-max").textContent = fmtNb(hi, 2);
  $("carte-barre").style.background = `linear-gradient(90deg, ${couleur(BLEUS, 0)}, ${couleur(BLEUS, .5)}, ${couleur(BLEUS, 1)})`;
  tableau("t-districts", ["District", "Population", "Suspects", "Confirmés", "Incidence /1 000", "Taux test", "Positivité", "% graves", "Létalité", "% &lt;5 ans", "Hospit."],
    t.map((x) => [nom(x), fmtNb(x.population), fmtNb(x.suspects), fmtNb(x.confirmes), fmtNb(x.incidence, 2),
      fmtPct(x.tauxTest), fmtPct(x.positivite), fmtPct(x.pctGraves), fmtPct(x.letalite), fmtPct(x.moins5), fmtPct(x.hospit)]));
}

function pageGraves() {
  const g = R.graves;
  $("graves-kpi").innerHTML = kpi("Cas de paludisme grave", fmtNb(g.nb)) + kpi("Décès", fmtNb(g.deces)) +
    kpi("Létalité des cas graves", fmtPct(g.letalite)) + kpi("Cas graves hospitalisés", fmtPct(g.hospit));
  $("graves-contenu").hidden = !g.nb; $("graves-aucun").hidden = !!g.nb;
  if (!g.nb) return;
  graphe("g-graves-mois", {type: "bar", data: {labels: g.mensuel.map((x) => META.moisFr[x.m]), datasets: [
      {label: "Cas graves", data: g.mensuel.map((x) => x.g), backgroundColor: C.bleu},
      {label: "Décès", data: g.mensuel.map((x) => x.deces), backgroundColor: C.orange}]},
    options: {interaction: {mode: "index", intersect: false}, scales: {x: {grid: {display: false}}, y: {beginAtZero: true, grid: GRILLE, title: {display: true, text: "Nombre"}}}}});
  const sg = [...g.signes].reverse();
  barresH("g-signes", sg.map((x) => x.signe), sg.map((x) => x.n), (v) => fmtNb(v));
  graphe("g-let-age", {type: "bar", data: {labels: g.tranches.map((x) => META.tranches[x.t]), datasets: [{data: g.tranches.map((x) => x.letalite), backgroundColor: C.bleu}]},
    options: {plugins: {legend: {display: false}, tooltip: {callbacks: {label: (c) => {
        const x = g.tranches[c.dataIndex]; return [`Létalité : ${fmtNb(x.letalite, 1)} %`, `Cas graves : ${x.g}`, `Décès : ${x.deces}`]; }}}},
      scales: {x: {grid: {display: false}}, y: {beginAtZero: true, grid: GRILLE, title: {display: true, text: "Létalité %"}}}},
    plugins: [etiquettes((v) => fmtNb(v, 1))]});
  tableau("t-graves", ["District", "% graves / confirmés", "Létalité", "Cas graves", "Décès"],
    g.districts.map((x) => [META.districts[x.d], fmtPct(x.pctGraves), fmtPct(x.letalite), fmtNb(x.g), fmtNb(x.deces)]));
}

function pagePluie() {
  const p = R.pluie;
  graphe("g-pluie", {data: {labels: p.serie.map((x) => META.moisFr[x.m]), datasets: [
      {type: "line", label: "Cas confirmés", data: p.serie.map((x) => x.cas), yAxisID: "y1", borderColor: C.bleu, backgroundColor: C.bleu, borderWidth: 2, pointRadius: 4},
      {type: "bar", label: "Pluviométrie moyenne (mm)", data: p.serie.map((x) => x.pluie), yAxisID: "y", backgroundColor: "rgba(27,175,122,.6)"}]},
    options: {interaction: {mode: "index", intersect: false},
      plugins: {tooltip: {callbacks: {label: (c) => `${c.dataset.label} : ${fmtNb(c.raw, c.datasetIndex ? 1 : 0)}`}}},
      scales: {x: {grid: {display: false}}, y: {beginAtZero: true, grid: GRILLE, title: {display: true, text: "Pluie (mm)"}},
        y1: {beginAtZero: true, position: "right", grid: {display: false}, title: {display: true, text: "Cas confirmés"}}}}});
  const r2 = (v) => (nd(v) ? "n.d." : v.toFixed(2).replace(".", ","));
  tableau("t-corr", ["Décalage", "Pearson r", "Spearman ρ", "n"], p.correlations.map((c) => [`${c.lag} mois`, r2(c.pearson), r2(c.spearman), c.n]));
  $("corr-max").hidden = !p.meilleur;
  if (p.meilleur) $("corr-max").innerHTML = `Corrélation maximale avec un décalage de <b>${p.meilleur.lag} mois</b> (r = ${r2(p.meilleur.pearson)}).`;
  graphe("g-nuage", {type: "scatter", data: {datasets: R.f.d.map((d) => ({label: META.districts[d],
      data: p.points.filter((x) => x.d === d && x.lag[lag] !== null).map((x) => ({x: x.lag[lag], y: x.incidence})),
      backgroundColor: COUL_DISTRICTS[d % COUL_DISTRICTS.length], borderColor: "#fff", borderWidth: 1, pointRadius: 5}))},
    options: {plugins: {tooltip: {callbacks: {label: (c) => `${c.dataset.label} : pluie ${fmtNb(c.raw.x, 1)} mm, incidence ${fmtNb(c.raw.y, 2)}`}}},
      scales: {x: {grid: GRILLE, title: {display: true, text: `Pluie du mois M-${lag} (mm)`}}, y: {beginAtZero: true, grid: GRILLE, title: {display: true, text: "Incidence mensuelle /1 000"}}}}});
}

function pageIntrants() {
  const it = R.intrants;
  $("intrants-kpi").innerHTML = kpi("Jours de rupture TDR", fmtNb(it.tdr)) + kpi("Jours de rupture ACT", fmtNb(it.act)) +
    kpi("District-mois avec rupture TDR", `${it.nbRuptTdr} / ${it.nb}`) + kpi("District-mois avec rupture ACT", `${it.nbRuptAct} / ${it.nb}`);
  $("carte-titre").textContent = `Jours de rupture de ${produit} par district et par mois`;
  const z = it.carte[produit], zmax = Math.max(1, ...z.flat().map((v) => v ?? 0));
  $("t-carte").innerHTML = "<thead><tr><th scope=\"col\"></th>" + it.mois.map((m) => `<th scope="col">${META.mois[m]}</th>`).join("") + "</tr></thead><tbody>" +
    it.districts.map((d, i) => `<tr><td>${META.districts[d]}</td>` + z[i].map((v, j) =>
      `<td style="background:${couleur(ORANGES, v / zmax)};color:${v / zmax > .55 ? "#fff" : "#252423"}" title="${META.districts[d]} · ${META.mois[it.mois[j]]} : ${v} jour(s) de rupture">${v || ""}</td>`).join("") + "</tr>").join("") + "</tbody>";
  graphe("g-stock", {type: "line", data: {labels: it.stock.map((x) => META.moisFr[x.m]), datasets: [
      {label: "TDR", data: it.stock.map((x) => x.tdr), borderColor: C.bleu, backgroundColor: C.bleu, borderWidth: 2, pointRadius: 0},
      {label: "ACT", data: it.stock.map((x) => x.act), borderColor: C.orange, backgroundColor: C.orange, borderWidth: 2, pointRadius: 0}]},
    options: {interaction: {mode: "index", intersect: false}, scales: {x: {grid: {display: false}}, y: {beginAtZero: true, grid: GRILLE, title: {display: true, text: "Unités"}}}}});
  graphe("g-rupture", {type: "bar", data: {labels: it.comparaison.map((x) => x.groupe), datasets: [{data: it.comparaison.map((x) => x.moyenne), backgroundColor: C.bleu}]},
    options: {plugins: {legend: {display: false}, tooltip: {callbacks: {label: (c) => [`Taux de test : ${fmtNb(c.raw, 1)} %`, `District-mois : ${it.comparaison[c.dataIndex].n}`]}}},
      scales: {x: {grid: {display: false}}, y: {beginAtZero: true, grid: GRILLE, title: {display: true, text: "Taux de test %"}}}},
    plugins: [etiquettes((v) => fmtNb(v, 1))]});
  tableau("t-ruptures", ["Mois", "District", "Jours rupture TDR", "Jours rupture ACT", "Stock TDR début", "Stock ACT début"],
    it.detail.map((r) => [META.mois[r.m], META.districts[r.d], r.rt, r.ra, fmtNb(r.st), fmtNb(r.sa)]));
}

// ---------------------------------------------------------------- événements
function radios(id, nomGroupe, valeurs, libelle, courant, rappel) {
  $(id).innerHTML = valeurs.map((v) => `<label><input type="radio" name="${nomGroupe}" value="${v}"${v === courant ? " checked" : ""}>${libelle(v)}</label>`).join("");
  $(id).addEventListener("change", (e) => { rappel(e.target.value); afficher(); });
}
radios("r-lag", "lag", [0, 1, 2], (v) => `Pluie M-${v}`, lag, (v) => (lag = +v));
radios("r-produit", "produit", ["TDR", "ACT"], (v) => v, produit, (v) => (produit = v));
for (const id of ["f-m0", "f-m1"]) $(id).addEventListener("change", maj);
for (const id of ["f-d", "f-t", "f-s"]) $(id).addEventListener("change", maj);
$("raz").addEventListener("click", () => { raz(); maj(); });
const PAGES = ["vue", "districts", "graves", "pluviometrie", "intrants"];
for (const b of document.querySelectorAll("nav button")) b.addEventListener("click", () => {
  page = b.dataset.page; history.replaceState(null, "", page === "vue" ? location.pathname : "#" + page); afficher();
});
const ancre = location.hash.slice(1);
if (PAGES.includes(ancre)) page = ancre;
raz(); maj();
</script>
</body>
</html>
"""


def page(D: dict, META: dict) -> str:
    return (HTML.replace("__DATA__", json.dumps(D, separators=(",", ":")))
            .replace("__META__", json.dumps(META, ensure_ascii=False, separators=(",", ":")))
            .replace("__CALC__", CALC.strip())
            .replace("__DEPOT__", DEPOT).replace("__APPLI__", APPLI))


if __name__ == "__main__":
    D, META = donnees()
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    SORTIE.write_text(page(D, META), encoding="utf-8")
    print(f"Page générée : {SORTIE.relative_to(RACINE).as_posix()} ({SORTIE.stat().st_size / 1024:.0f} Ko)")
