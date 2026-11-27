# Carte des communes du Parc national des Pyrénées

Carte statique **MapLibre + PMTiles**, adaptée aux écrans de téléphone. Le code d'affichage est séparé en HTML, CSS et JavaScript ; les scripts Python sont dans le même dossier.

```text
parc_pyrenees_simplifie/
├── index.html                         # Structure de la page
├── css/style.css                      # Apparence
├── js/carte.js                        # Carte et couches
├── python/
│   ├── construire.py                  # Calculs SIG, quantiles, création des tuiles
│   ├── encodage_pmtiles.py            # Détails techniques du format PMTiles
│   └── serveur.py                     # Serveur pour les essais locaux
├── donnees/
│   ├── 902-1-tp-communes.zip          # Données originales, inchangées
│   └── resultats/
│       ├── communes_index.json        # Points intérieurs aux communes pour les cercles
│       ├── quantiles.json             # Bornes et effectifs des 4 classes
│       ├── indicateurs_communes.csv    # Résultats par commune
│       └── controles.json             # Chiffres des vérifications
├── tuiles/parc_pyrenees.pmtiles       # Tuiles polygonales, sans couches de limites
├── requirements.txt
└── README.md
```

**Lancement, depuis la racine du projet :**

```bash
python -m pip install -r requirements.txt
python python/construire.py
python python/serveur.py 5000
```

Ouvrir `http://localhost:5000/`. Ne pas ouvrir `index.html` en `file://` : les requêtes `fetch()` doivent passer par un serveur HTTP. Pour GitHub Pages, déposer l'ensemble des fichiers dans un dépôt public et activer **Settings → Pages → Deploy from a branch → main → /(root)**. La carte se trouvera à `https://UTILISATEUR.github.io/DEPOT/`. Aucune publication GitHub n'est effectuée ici.

## 1. Choix

**Solution : S3 (MapLibre GL JS) + S4 (PMTiles, publication).** Folium (S2) exporte du HTML facilement, mais MapLibre convient mieux à une gestion indépendante des couches et à une archive vectorielle PMTiles. Le site est statique et peut être publié sur GitHub Pages.

**Sélection des communes.** On part des 1 014 communes du ZIP (départements 64 et 65). On calcule les intersections entre les **géométries précises** et les périmètres du Parc. On retient une commune si la surface d'intersection avec le cœur **ou** l'aire d'adhésion dépasse strictement **0,001 km² (1 000 m²)**. Le seuil évite des faux positifs dus aux très petites intersections entre limites imparfaitement superposées. Les données restent jointes par **code INSEE**.

**Pourcentage en cœur** = 100 × (surface de la commune dans le cœur) / (surface totale de la commune). Surfaces calculées en **EPSG:2154** avec le tracé précis ; tracé communal simplifié uniquement pour les tuiles. L'appartenance au cœur, à l'aire d'adhésion ou aux deux apparaît dans la **fiche au clic**.

**Carte minimale, sans tracé de limites PMTiles :**

- **Couche « Part communale en cœur » :** aplats de couleur du polygone communal, **aucune couche `line`, aucun contour ajouté**, ni périmètres cœur/adhésion dessinés. Les communes à **0 %** sont **grises**. Les **14 taux positifs** sont répartis en **4 classes de quantiles** (25 %, 50 %, 75 %), du vert clair au vert foncé. Ce choix est indispensable : des quantiles calculés directement sur les 69 valeurs seraient écrasés par les **55 zéros**.
- **Couche « Population municipale » :** un cercle au **point intérieur** de chaque commune (et non à la mairie). La **surface du cercle** est proportionnelle à la population grâce à `rayon = 0,5 × √(population/π)`. Les points viennent de `communes_index.json`, calculé par le même script Python. Ils peuvent être masqués indépendamment.
- **Fond IGN :** affichage facultatif, avec case à cocher. Les **trois couches** sont superposées dans cet ordre : fond, aplats communaux, cercles.

**Fiche tactile :** nom, situation (cœur / aire d'adhésion / les deux), habitants municipaux et part du territoire en cœur. Un panneau unique contient les cases à cocher et les deux légendes. Les bornes des quantiles sont **calculées en Python puis lues dans le JSON** ; elles ne sont pas codées en dur dans le JS.

*Remarque sur le support de cours :* le lien S3/S4 communiqué n'a pas pu être lu depuis cet environnement. La structure suit donc les consignes du TP fournies dans `LISEZMOI.txt`, ainsi que les exemples officiels MapLibre / PMTiles cités plus bas, sans prétendre reproduire mot à mot les codes de la page distante.

**Sources et documentation (APA) :**

- Institut national de l'information géographique et forestière. (2026). *ADMIN EXPRESS COG et ADMIN EXPRESS COG CARTO PE, extraits des départements 64 et 65* [Données géographiques]. https://geoservices.ign.fr/adminexpress
- Institut national de la statistique et des études économiques. (2022). *Population municipale, attribut repris dans ADMIN EXPRESS* [Données statistiques fournies dans le ZIP]. https://www.insee.fr/fr/information/2008354
- Direction régionale de l'environnement, de l'aménagement et du logement Nouvelle-Aquitaine. (2024). *Périmètres du cœur et de l'aire d'adhésion du Parc national des Pyrénées, SIGENA, validation du 15 septembre 2024* [Données géographiques fournies dans le ZIP].
- MapLibre. (s. d.). *PMTiles source and protocol*. https://maplibre.org/maplibre-gl-js/docs/examples/pmtiles-source-and-protocol/
- Protomaps. (s. d.). *PMTiles for MapLibre GL*. https://docs.protomaps.com/pmtiles/maplibre

## 2. Contrôles

Les chiffres ci-dessous proviennent de l'exécution de `python python/construire.py` et figurent dans `donnees/resultats/controles.json`.

| Vérification | Résultat |
|---|---:|
| Communes sources / retenues | **1 014 / 69** |
| Communes dans le cœur / aire d'adhésion | **14 / 65** |
| Communes dans les deux périmètres | **10** |
| Cœur uniquement / aire d'adhésion uniquement | **4 / 55** |
| Population municipale cumulée (communes entières, 2022) | **31 164** |
| Taux nul / taux positif | **55 / 14 communes** |
| Quantiles des taux positifs (Q1 / Q2 / Q3) | **14,885 / 30,16 / 45,265 %** |
| Effectif des 4 classes (taux positifs) | **4 / 3 / 3 / 4** |
| Populations manquantes / codes INSEE doublés | **0 / 0** |
| Géométries retenues invalides | **0** |
| Pourcentages hors de [0, 100] | **0** |
| Plus fort taux de territoire en cœur | **60,78 %** |
| Micro-intersections d'adhésion écartées (avant sélection) | **42**, ensemble **0,004258 km²** |
| Surface du cœur source / intersection avec les communes retenues | **458,064 / 457,302 km²** |
| Nombre de tuiles PMTiles (zooms 6 à 12) | **132** |
| Taille de l'archive produite | **113 230 octets** |

**Contrôles techniques :** le script a été relancé et la reproductibilité du PMTiles a été vérifiée. La structure de l'archive et les tuiles MVT ont été inspectées. Le JavaScript passe le contrôle syntaxique `node --check`. Le bon fonctionnement du fond IGN et de MapLibre dans un navigateur *connecté à Internet*, ainsi que l'ergonomie sur un téléphone réel, nécessitent encore un essai manuel après publication.

## 3. Limites

- **Population entière, pas population située dans le Parc.** Les cercles sont placés au point intérieur de la commune, sans localisation réelle des habitants. La surface du cercle est proportionnelle à l'effectif, mais les superpositions et les tailles à l'écran peuvent gêner la lecture.
- **Aplat communal ≠ emprise exacte du Parc :** on colore la **commune entière**, même si seulement une fraction est en cœur ou en aire d'adhésion. Pour alléger la carte, les contours du Parc sont absents : **on ne peut pas lire la limite exacte du cœur** sur la carte. La fiche distingue les situations.
- **Données de millésimes différents :** périmètres 2024, population 2022, communes 2026. Le nombre de communes obtenu géométriquement n'est pas un décompte juridique des communes signataires de la charte.
- **Seuil arbitré :** > 1 000 m² écarte des micro-intersections possibles. Les limites source ne se superposent pas parfaitement. Par exemple, **0,762079 km² du cœur** reste hors de l'union des communes de départ.
- **Quantiles partiels :** les quatre classes vertes portent sur les **14 communes avec un taux positif**, pas sur les 69 communes. Les classes peuvent avoir des intervalles de largeur très différente ; le dégradé ne traduit pas une progression linéaire du taux.
- **Besoin d'Internet :** les bibliothèques JavaScript sont servies par CDN et le fond IGN est distant. L'archive locale PMTiles (~111 Kio) est lue en entier, ce qui reste raisonnable pour ce TP.

## 4. Journal de bord

1. Reprise du projet initial généré à partir du ZIP du TP.
2. Repérage de HTML/CSS/JavaScript auparavant regroupés dans `index.html`.
3. Déplacement des styles dans `css/style.css`.
4. Déplacement du comportement interactif dans `js/carte.js`.
5. Regroupement de `construire.py`, `encodage_pmtiles.py` et `serveur.py` dans `python/`.
6. Adaptation des chemins relatifs : données originales, résultats et tuiles.
7. Suppression de l'encodage des périmètres `coeur` et `adhesion` dans le PMTiles : seuls les polygones de `communes` restent.
8. Suppression de toutes les couches de traits de la carte ; les communes sont rendues en aplats.
9. Repérage des 55 taux nuls : calcul des quantiles sur les 14 taux strictement positifs.
10. Ajout d'une couche de cercles proportionnels, à partir des points intérieurs des communes.
11. Ajout des cases à cocher pour la gestion des couches, sans moteur d'interface supplémentaire.
12. Exécution du script et vérification syntaxique du JavaScript ; test navigateur connecté encore à effectuer.
