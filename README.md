# Surveillance épidémiologique du paludisme

Application en ligne : https://surveillance-paludisme-kgzvndua6ydwth8dxec4uc.streamlit.app/

Version web légère (s'ouvre en une ou deux secondes, mêmes pages et mêmes chiffres) :
https://ismaelkodjo.github.io/surveillance-paludisme/web/

Version sans serveur (Streamlit exécuté dans le navigateur avec stlite, premier chargement d'une à deux
minutes) : https://ismaelkodjo.github.io/surveillance-paludisme/

Tableau de bord interactif (Python, Streamlit, Plotly) construit à partir d'un export KoboToolbox de
consultations pour fièvre : nettoyage des données, indicateurs de surveillance, seuil épidémique
hebdomadaire, analyse du lien pluie-cas et suivi des intrants.

Les données sont entièrement fictives : les 22 000 consultations, les 6 districts (Bandiala, Dabaro,
Mokéla, Niafara, Sikoura, Tioronso) et les 36 structures ont été inventés pour ce portfolio.

![Vue d'ensemble](docs/captures/01_vue_ensemble.png)

## Contexte

Dans un district sanitaire, les consultations pour fièvre sont saisies sur tablette (KoboCollect) puis
exportées. L'export brut contient les défauts habituels de la collecte terrain : soumissions envoyées deux
fois, noms de districts tapés de plusieurs façons, âges et températures impossibles, champs vides.
Le projet reproduit la chaîne complète, du fichier brut jusqu'au tableau de bord utilisé par une équipe
cadre de district.

## Questions

1. Quand la transmission est-elle la plus forte, et quels districts sont les plus touchés ?
2. Qui sont les cas confirmés et les cas graves ?
3. La pluie annonce-t-elle les cas, et avec quel délai ?
4. Dormir sous moustiquaire imprégnée (MILDA) est-il associé à moins de paludisme ? La campagne MILDA
   de juin 2024 et la chimioprévention saisonnière (CPS) ont-elles un effet visible ?
5. Les ruptures de TDR et d'ACT pèsent-elles sur la prise en charge ?

## Données

| Fichier | Contenu |
|---|---|
| `data/raw/projet3_paludisme_brut_kobo.csv` | Export Kobo brut, séparateur `;`, UTF-8 BOM, 22 220 lignes avec anomalies |
| `data/raw/projet3_paludisme.xlsx` | Classeur de référence : consultations, données mensuelles par district (population, pluie, stocks, MILDA, CPS), structures, dictionnaire |
| `data/raw/coordonnees_districts.csv` | Coordonnées approximatives (fictives) des chefs-lieux, pour la carte |
| `data/clean/` | Sorties du nettoyage, lues par l'application |

## Méthode

Chaîne de traitement : `data/raw/`, puis `src/nettoyage.py`, puis `data/clean/`, enfin
`src/indicateurs.py` utilisé par le notebook et par `app.py`.

### Nettoyage

Script `src/nettoyage.py`, rapport complet dans [`data/clean/rapport_qualite.md`](data/clean/rapport_qualite.md).

| Anomalie | Règle | Lignes |
|---|---|---:|
| Doublons de soumission | même `_uuid` : on garde la première | 220 |
| Districts mal saisis (25 graphies) | espaces, casse et accents normalisés, rapprochement avec la liste officielle | 488 |
| Âge < 0 ou > 110 ans (-2, 150, 210) | mis à manquant, tranche d'âge saisie conservée | 27 |
| Température hors 34-43 °C | erreur de virgule corrigée si plausible (385 lu 38,5 ; 3,8 lu 38) | 22 |
| Température aberrante non corrigeable (48 °C) | mise à manquant | 5 |
| Sexe manquant | déduit si femme enceinte (8), sinon « Non renseigné » (333) | 341 |
| MILDA manquant | « Non renseigné » | 344 |

### Indicateurs

Fonctions de `src/indicateurs.py`, testées avec pytest.

| Indicateur | Définition |
|---|---|
| Incidence pour 1 000 hab. | cas confirmés / population moyenne de la période x 1 000 |
| Taux de positivité | tests positifs / cas testés |
| Taux de test | cas testés (TDR ou goutte épaisse) / cas suspects |
| % cas graves | paludisme grave / cas confirmés |
| Létalité | décès / cas de paludisme grave |
| % moins de 5 ans, % femmes enceintes, taux d'hospitalisation | parmi les cas confirmés |
| Jours de rupture TDR / ACT | somme des jours de rupture district x mois |
| Seuil épidémique | moyenne + 2 écarts-types des semaines *w*-2 à *w*+2 des années précédentes |

Le seuil utilise une fenêtre de 5 semaines autour de la semaine courante : avec seulement deux années
de référence, un écart-type calculé sur une seule valeur par année serait instable. Il n'y a donc pas de
seuil en 2023.

### Analyse exploratoire

Le notebook [`notebooks/01_analyse_exploratoire.ipynb`](notebooks/01_analyse_exploratoire.ipynb)
(saisonnalité, profil des cas, corrélation pluie-cas avec décalage de 0 à 2 mois, odds ratio MILDA,
campagne de juin 2024, CPS).

### Tableau de bord

`app.py` comporte 5 pages avec filtres latéraux communs (période, district, tranche
d'âge, sexe), téléchargement des données filtrées en CSV et mise en cache des données
(`st.cache_data`).

| Page | Contenu |
|---|---|
| Vue d'ensemble | 10 indicateurs clés, courbe hebdomadaire par semaine épidémiologique ISO, seuil épidémique et tableau des alertes |
| Districts | incidence et positivité par district, carte à bulles, tableau comparatif |
| Cas graves et létalité | évolution mensuelle, signes de gravité, létalité par âge et par district |
| Pluviométrie | pluie et cas sur double axe, corrélation avec décalage, nuage de points par district |
| Intrants | carte de chaleur des ruptures TDR / ACT, stocks, taux de test selon la rupture |

| | |
|---|---|
| ![Districts](docs/captures/02_districts.png) | ![Cas graves](docs/captures/03_cas_graves.png) |
| ![Pluviométrie](docs/captures/04_pluviometrie.png) | ![Intrants](docs/captures/05_intrants.png) |

### Version web légère

L'application Streamlit a besoin d'un serveur Python ; la version stlite charge Python, pandas, Plotly
et 9 Mo de données dans le navigateur, ce qui prend une à deux minutes. Le script
`scripts/page_web.py` produit donc aussi `web/index.html`, une page autonome d'environ 140 Ko
(35 Ko compressée) qui reprend les 5 pages et les mêmes filtres avec Chart.js.

- La page ne contient pas les consultations : seulement des effectifs agrégés par mois, district,
  tranche d'âge et sexe (et par semaine épidémiologique pour le seuil), calculés avec
  `src/indicateurs.py`. Les indicateurs sont recalculés dans le navigateur à partir de ces effectifs.
- Le filtre de période se fait au mois (au jour près dans l'application Streamlit). Le téléchargement
  CSV des consultations filtrées n'existe que dans l'application.
- `scripts/verification_page_web.py` exécute `app.py` (streamlit.testing) et le code JavaScript de la
  page (Node.js) avec 4 combinaisons de filtres, puis compare les indicateurs, les tableaux et les séries
  des graphiques : 3 881 valeurs, aucun écart.

## Cinq constats

Chiffres recalculés sur les données nettoyées (2023-2025, 6 districts).

1. Une transmission très saisonnière. 63 % des cas confirmés surviennent d'août à octobre. La
   positivité passe de 27 % en mars à 67 % en septembre : hors saison, la plupart des fièvres ne sont pas
   du paludisme, d'où l'importance de tester avant de traiter.
2. La pluie annonce les cas avec un mois d'avance. La corrélation entre la pluie et l'incidence
   mensuelle par district est de r = 0,58 le même mois, 0,88 avec un mois de décalage et 0,82 avec deux
   mois. Le pic de cas (septembre) suit le pic des pluies (août).
3. Les enfants de moins de 5 ans portent l'essentiel de la gravité. Ils représentent 42 % des cas
   confirmés mais 60 % des cas graves et 75 % des décès (63 sur 84). La létalité des cas graves est de
   9,6 % chez eux contre 4,2 % chez les 15 ans et plus (7,7 % au total).
4. Dormir sous MILDA est associé à une positivité plus faible. 43 % des consultants fébriles qui ont
   dormi sous MILDA sont positifs, contre 64 % de ceux qui n'en ont pas utilisé (OR = 0,45 ; IC 95 % 0,42
   à 0,47), avec le même écart d'environ 20 points dans chaque tranche d'âge.
5. La baisse après la campagne MILDA de juin 2024 s'explique surtout par la pluie. Les cas de la
   saison juillet-décembre baissent de 6 % en 2024 et de 12 % en 2025 par rapport à 2023, mais les saisons
   ont aussi été moins pluvieuses : rapporté à la pluie du mois précédent, le nombre de cas ne diminue pas
   (54, puis 55 et 57 cas pour 100 mm). L'usage déclaré de la MILDA reste stable autour de 62 %.

Autres observations : l'incidence varie du simple au double entre Dabaro (4,3 pour 1 000 sur la période)
et Mokéla (8,6) ; les mois de rupture de TDR n'ont pas de taux de test plus bas (97,2 % contre 97,0 %) ;
la part des moins de 5 ans parmi les cas ne baisse pas pendant les mois de CPS.

## Limites

- Données fictives : elles sont générées avec des tendances réalistes, mais les constats ne décrivent
  aucune situation réelle.
- Les consultations ne couvrent qu'une partie de la population : l'incidence calculée est une incidence
  « vue en structure », bien inférieure à l'incidence réelle.
- Corrélation pluie-cas et association MILDA-positivité : analyses descriptives, non ajustées
  (milieu, saison, district) et sujettes au biais de sélection (seuls les malades qui consultent sont vus).
- Trois saisons seulement et pas de zone témoin : impossible d'attribuer un effet à la campagne MILDA
  ou à la CPS.
- Quand un filtre d'âge (autre que 0-4 ans) ou de sexe est actif, l'incidence reste rapportée à la
  population totale, faute de dénominateur détaillé.
- Les coordonnées des districts sont inventées ; la carte n'a pas de limites administratives.

## Lancer le projet en local

```bash
git clone https://github.com/Ismaelkodjo/surveillance-paludisme.git
cd surveillance-paludisme
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements-dev.txt

python -m src.nettoyage      # régénère data/clean/ et le rapport qualité
pytest                       # 50 tests (Node.js nécessaire pour le contrôle de la page web)
streamlit run app.py         # http://localhost:8501

python scripts/page_web.py               # régénère web/index.html
python scripts/verification_page_web.py  # compare la page web à l'application (2 à 3 min)
```

## Déployer sur Streamlit Community Cloud

1. Pousser le dépôt sur GitHub (public).
2. Sur [share.streamlit.io](https://share.streamlit.io), Create app, choisir le dépôt, la branche
   `main` et le fichier `app.py`.
3. Dans Advanced settings, choisir Python 3.12, puis Deploy. Les dépendances sont lues dans
   `requirements.txt` et les données dans `data/clean/` (versionnées dans le dépôt).

## Structure

| Chemin | Rôle |
|---|---|
| `app.py` | tableau de bord Streamlit (5 pages) |
| `src/nettoyage.py` | passage de l'export Kobo brut aux données propres, rapport qualité |
| `src/indicateurs.py` | indicateurs et seuil épidémique |
| `scripts/page_web.py` | génère la version web légère `web/index.html` (agrégats et Chart.js) |
| `scripts/verification_page_web.py` | compare les chiffres de la page web à ceux de l'application |
| `web/index.html` | version web légère publiée sur GitHub Pages |
| `tests/` | tests pytest : nettoyage, indicateurs, pages de l'application, page web |
| `notebooks/` | analyse exploratoire et script qui génère le notebook |
| `data/raw/` | export Kobo, classeur, coordonnées |
| `data/clean/` | données nettoyées lues par l'application |
| `docs/captures/` | captures d'écran |
| `index.html` | version GitHub Pages : charge `app.py` et les données dans le navigateur avec stlite |

## Compétences mobilisées

- KoboToolbox : lecture d'un export brut (métadonnées `_uuid`, `_submission_time`, champs conditionnels)
- Python / pandas : nettoyage, contrôle qualité, agrégations, jointures, séries hebdomadaires ISO
- Épidémiologie : indicateurs de surveillance, seuil épidémique, odds ratio, corrélation avec décalage
- Plotly : graphiques interactifs, double axe, carte de chaleur, carte à bulles
- JavaScript / Chart.js : version web statique, contrôlée contre l'application
- Streamlit : application multipage, filtres, cache, export CSV, déploiement
- Tests : pytest (fonctions de nettoyage, indicateurs, exécution de chaque page)
- Git / GitHub : versionnement et publication
