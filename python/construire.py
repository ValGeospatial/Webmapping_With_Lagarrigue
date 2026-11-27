import json
import math
import tempfile
import zipfile
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

from encodage_pmtiles import LARGEUR, encode_couche, ecrire_pmtiles, position_tuile

RACINE = Path(__file__).resolve().parent.parent
ZIP = RACINE / 'donnees' / '902-1-tp-communes.zip'
SORTIE = RACINE / 'donnees' / 'resultats'
DOSSIER_TUILES = RACINE / 'tuiles'
# Paramètres : seuil de sélection et niveaux de zoom des tuiles.
# 1 000 m² = 0,001 km² : évite de compter des artefacts géométriques.
SEUIL_KM2 = 0.001
ZOOM_MIN = 6
ZOOM_MAX = 12


# ÉTAPE 1 — Ouvrir le ZIP et lire les couches du TP.
def lire_donnees():
    """Lit les 4 couches fournies sans téléchargement extérieur."""
    if not ZIP.exists():
        raise FileNotFoundError(f'ZIP absent : {ZIP}')
    with tempfile.TemporaryDirectory() as dossier:
        with zipfile.ZipFile(ZIP) as archive:
            archive.extractall(dossier)
        base = Path(dossier) / '902-1-tp-communes' / 'donnees'
        gpkg = base / 'communes_64_65.gpkg'
        communes = gpd.read_file(gpkg, layer='communes')
        precis = gpd.read_file(gpkg, layer='communes_precis')
        coeur = gpd.read_file(base / 'pnp_coeur.geojson')
        adhesion = gpd.read_file(base / 'pnp_aire_adhesion.geojson')
    return communes, precis, coeur, adhesion


# ÉTAPE 2 — Calculs SIG : intersections, superficies et population.
def calculer_table(communes, precis, coeur, adhesion):
    """Utilise le tracé précis, en mètres (Lambert-93), pour les surfaces."""
    assert communes.crs.to_epsg() == 2154
    assert precis.crs.to_epsg() == 2154
    assert len(communes) == len(precis) == 1014
    assert communes.code_insee.is_unique and precis.code_insee.is_unique
    assert communes.geometry.is_valid.all() and precis.geometry.is_valid.all()

    # Les 2 périmètres source sont en WGS84 : on reprojette, sans 'set_crs'.
    coeur_2154 = coeur.to_crs(2154).geometry.union_all()
    adhesion_2154 = adhesion.to_crs(2154).geometry.union_all()
    assert coeur_2154.is_valid and adhesion_2154.is_valid

    precis = precis[['code_insee', 'geometry']].copy()
    precis['surface_calc_km2'] = precis.geometry.area / 1_000_000
    precis['coeur_km2'] = precis.geometry.intersection(coeur_2154).area / 1_000_000
    precis['adhesion_km2'] = precis.geometry.intersection(adhesion_2154).area / 1_000_000
    # Compter les intersections microscopiques AVANT le filtre de 1 000 m².
    nb_contact_coeur = int((precis.coeur_km2 > 0).sum())
    nb_contact_adhesion = int((precis.adhesion_km2 > 0).sum())
    micro_adhesion = precis.loc[precis.adhesion_km2.between(0, SEUIL_KM2, inclusive='right')
                                 & (precis.adhesion_km2 > 0)]
    # Le périmètre source ne coïncide pas parfaitement avec les limites communales.
    # Le calcul de cette différence permet de documenter le manque de couverture.
    hors_communes_coeur = coeur_2154.difference(precis.geometry.union_all()).area / 1_000_000

    # Jointure fiable par code INSEE, jamais par nom (homonymes possibles).
    table = communes.merge(precis.drop(columns='geometry'), on='code_insee', validate='one_to_one')
    table['dans_coeur'] = table.coeur_km2 > SEUIL_KM2
    table['dans_adhesion'] = table.adhesion_km2 > SEUIL_KM2
    table = table.loc[table.dans_coeur | table.dans_adhesion].copy()
    table['statut'] = 'adhesion'
    table.loc[table.dans_coeur, 'statut'] = 'coeur'
    table.loc[table.dans_coeur & table.dans_adhesion, 'statut'] = 'mixte'
    # Numérateur et dénominateur sur le MÊME tracé précis.
    table['part_coeur'] = (100 * table.coeur_km2 / table.surface_calc_km2).round(2)
    table['part_adhesion'] = (100 * table.adhesion_km2 / table.surface_calc_km2).round(2)
    table = table.sort_values('code_insee').reset_index(drop=True)

    controle = {
        'communes_sources': len(communes),
        'communes_retenues': len(table),
        'communes_avec_contact_coeur_avant_seuil': nb_contact_coeur,
        'communes_avec_contact_adhesion_avant_seuil': nb_contact_adhesion,
        'petites_intersections_adhesion_exclues': len(micro_adhesion),
        'surface_petites_intersections_adhesion_km2': round(float(micro_adhesion.adhesion_km2.sum()), 6),
        'surface_coeur_hors_limites_communes_km2': round(float(hors_communes_coeur), 6),
        'communes_par_departement': {k: int(v) for k, v in table.departement.value_counts().items()},
        'communes_coeur': int(table.dans_coeur.sum()),
        'communes_adhesion': int(table.dans_adhesion.sum()),
        'communes_mixtes': int((table.statut == 'mixte').sum()),
        'communes_coeur_seul': int((table.statut == 'coeur').sum()),
        'communes_adhesion_seule': int((table.statut == 'adhesion').sum()),
        'habitants_communes_retenues': int(table.population.sum()),
        'population_date': sorted(table.date_population.unique().tolist()),
        'surface_coeur_source_km2': round(coeur_2154.area / 1_000_000, 3),
        'surface_adhesion_source_km2': round(adhesion_2154.area / 1_000_000, 3),
        'somme_intersections_coeur_km2': round(table.coeur_km2.sum(), 3),
        'somme_intersections_adhesion_km2': round(table.adhesion_km2.sum(), 3),
        'max_écart_surface_source_km2': round(float((table.surface_calc_km2 - table.surface_km2).abs().max()), 5),
        'seuil_selection_km2': SEUIL_KM2,
        'n_geo_valides': int(table.geometry.is_valid.sum()),
        'populations_manquantes': int(table.population.isna().sum()),
        'codes_dupliques': int(table.code_insee.duplicated().sum()),
        'parts_hors_0_100': int((~table.part_coeur.between(0, 100)).sum()),
        'max_part_coeur_pct': float(table.part_coeur.max()),
        'communes_sous_10pct_mais_coeur': int((table.dans_coeur & (table.part_coeur < 10)).sum()),
    }
    assert controle['n_geo_valides'] == len(table)
    assert controle['populations_manquantes'] == 0
    assert controle['codes_dupliques'] == 0
    assert controle['parts_hors_0_100'] == 0
    return table, controle


def bornes_vers_tuiles(bornes, z):
    """Indices (x, y) des tuiles Web Mercator couvrant l'emprise."""
    xmin, ymin, xmax, ymax = bornes
    nombre = 2 ** z
    largeur = 2 * LARGEUR / nombre
    return (max(0, math.floor((xmin + LARGEUR) / largeur)),
            min(nombre - 1, math.floor((xmax + LARGEUR) / largeur)),
            max(0, math.floor((LARGEUR - ymax) / largeur)),
            min(nombre - 1, math.floor((LARGEUR - ymin) / largeur)))


# ÉTAPE 3 — Transformer les communes en tuiles vectorielles.
def fabriquer_tuiles(table):
    """Génère les tuiles vectorielles MVT incluses dans une archive PMTiles."""
    table = table.to_crs(3857)

    # Calcul simplifié UNIQUEMENT pour la représentation cartographique :
    # les chiffres de surfaces restent ceux du tracé précis EPSG:2154.
    tuiles = {}
    geometries = table.geometry
    index_spatial = geometries.sindex
    for z in range(ZOOM_MIN, ZOOM_MAX + 1):
        largeur = 2 * LARGEUR / (2 ** z)
        tolerance = largeur / 4096  # ~1 unité MVT, dépend du zoom.
        geom_simplifiees = geometries.simplify(tolerance, preserve_topology=True)
        limites = table.total_bounds
        x1, x2, y1, y2 = bornes_vers_tuiles(limites, z)
        nb_zoom = 0
        for x in range(x1, x2 + 1):
            for y in range(y1, y2 + 1):
                xmin, ymax, taille = position_tuile(z, x, y)
                cadre = box(xmin, ymax - taille, xmin + taille, ymax)
                contenu = b''

                # Une seule couche PMTiles : les communes en aplats, sans contours.
                objets = []
                for indice in index_spatial.query(cadre, predicate='intersects'):
                    forme = geom_simplifiees.iloc[indice]
                    if forme.is_empty or not forme.intersects(cadre):
                        continue
                    geom_tuile = forme.intersection(cadre)
                    ligne = table.iloc[indice]
                    objets.append((geom_tuile, {
                        'code_insee': str(ligne.code_insee),
                        'nom': str(ligne.nom),
                        'departement': str(ligne.departement),
                        'statut': str(ligne.statut),
                        'population': int(ligne.population),
                        'date_population': str(ligne.date_population),
                        'surface_km2': round(float(ligne.surface_calc_km2), 3),
                        'coeur_km2': round(float(ligne.coeur_km2), 3),
                        'adhesion_km2': round(float(ligne.adhesion_km2), 3),
                        'part_coeur': float(ligne.part_coeur),
                        'part_adhesion': float(ligne.part_adhesion),
                    }))
                couche = encode_couche('communes', objets, xmin, ymax, taille)
                if couche:
                    contenu += b'\x1a' + _varint_local(len(couche)) + couche
                if contenu:
                    tuiles[(z, x, y)] = contenu
                    nb_zoom += 1
        print(f'Zoom {z} : {nb_zoom} tuiles', flush=True)
    return tuiles


def _varint_local(n):
    # Pour placer chaque couche MVT dans un objet "Tile" protobuf.
    from encodage_pmtiles import entier_variable
    return entier_variable(n)


# ÉTAPE 4 — Enregistrer les résultats, les quantiles et le PMTiles.
def main():
    SORTIE.mkdir(parents=True, exist_ok=True)
    DOSSIER_TUILES.mkdir(exist_ok=True)
    communes, precis, coeur, adhesion = lire_donnees()
    table, controle = calculer_table(communes, precis, coeur, adhesion)

    # Tableau contrôlable, sans généralisation, arrondi pour la lecture.
    noms = ['code_insee', 'nom', 'departement', 'statut', 'population',
            'date_population', 'surface_calc_km2', 'coeur_km2',
            'adhesion_km2', 'part_coeur', 'part_adhesion']
    table[noms].round(4).to_csv(SORTIE / 'indicateurs_communes.csv', index=False)

    # Petit index pour rechercher directement une commune sur téléphone.
    # Il est fabriqué à partir de la même table que les tuiles PMTiles.
    index = []
    for _, ligne in table.to_crs(4326).iterrows():
        point = ligne.geometry.representative_point()
        index.append({
            'code_insee': str(ligne.code_insee),
            'nom': str(ligne.nom),
            'departement': str(ligne.departement),
            'statut': str(ligne.statut),
            'population': int(ligne.population),
            'date_population': str(ligne.date_population),
            'surface_km2': round(float(ligne.surface_calc_km2), 3),
            'coeur_km2': round(float(ligne.coeur_km2), 3),
            'adhesion_km2': round(float(ligne.adhesion_km2), 3),
            'part_coeur': float(ligne.part_coeur),
            'part_adhesion': float(ligne.part_adhesion),
            'lon': round(float(point.x), 6),
            'lat': round(float(point.y), 6),
        })
    (SORTIE / 'communes_index.json').write_text(
        json.dumps(index, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    # Les 55 zéros forment une catégorie à part : les quantiles portent
    # uniquement sur les 14 communes où la part en cœur est positive.
    taux_positifs = table.loc[table.part_coeur > 0, 'part_coeur']
    seuils = [float(v) for v in taux_positifs.quantile([0.25, 0.5, 0.75])]
    classes = [int((taux_positifs < seuils[0]).sum()),
               int(((taux_positifs >= seuils[0]) & (taux_positifs < seuils[1])).sum()),
               int(((taux_positifs >= seuils[1]) & (taux_positifs < seuils[2])).sum()),
               int((taux_positifs >= seuils[2]).sum())]
    controle['communes_taux_nul'] = int((table.part_coeur == 0).sum())
    controle['communes_taux_positif'] = len(taux_positifs)
    controle['bornes_quantiles_positifs_pct'] = seuils
    controle['effectifs_classes_quantiles'] = classes
    (SORTIE / 'quantiles.json').write_text(
        json.dumps({'seuils': seuils, 'effectifs': classes}, indent=2) + '\n', encoding='utf-8')

    tuiles = fabriquer_tuiles(table)
    bornes = table.to_crs(4326).total_bounds.tolist()
    champs = {'code_insee': 'String', 'nom': 'String', 'departement': 'String',
              'statut': 'String', 'population': 'Number', 'date_population': 'String',
              'part_coeur': 'Number', 'part_adhesion': 'Number',
              'surface_km2': 'Number', 'coeur_km2': 'Number', 'adhesion_km2': 'Number'}
    n, octets, rep = ecrire_pmtiles(DOSSIER_TUILES / 'parc_pyrenees.pmtiles', tuiles,
                                    bornes, ZOOM_MIN, ZOOM_MAX, champs)
    controle.update({'nombre_tuiles': n,
                     'taille_pmtiles_octets': (DOSSIER_TUILES / 'parc_pyrenees.pmtiles').stat().st_size,
                     'racine_pmtiles_octets': rep})
    (SORTIE / 'controles.json').write_text(
        json.dumps(controle, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('\nCONTRÔLES :', json.dumps(controle, ensure_ascii=False, indent=2))
    print('\nFichier généré :', DOSSIER_TUILES / 'parc_pyrenees.pmtiles')


if __name__ == '__main__':
    main()
