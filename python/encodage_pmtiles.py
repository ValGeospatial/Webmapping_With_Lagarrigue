import gzip
import json
import math
import struct
from io import BytesIO

from shapely.geometry import GeometryCollection, MultiPolygon, Polygon, box

LARGEUR = 20037508.342789244
EXTENT = 4096


def entier_variable(nombre):
    """Entier non signé au format varint (utilisé par Protobuf et PMTiles)."""
    resultat = bytearray()
    while nombre >= 128:
        resultat.append((nombre & 127) | 128)
        nombre >>= 7
    resultat.append(nombre)
    return bytes(resultat)


def champ_entier(numero, valeur):
    return entier_variable(numero * 8) + entier_variable(valeur)


def champ_texte(numero, contenu):
    if isinstance(contenu, str):
        contenu = contenu.encode('utf-8')
    return entier_variable(numero * 8 + 2) + entier_variable(len(contenu)) + contenu


def zigzag(nombre):
    return (nombre << 1) ^ (nombre >> 63)


def sous_polygones(geom):
    if isinstance(geom, Polygon):
        if not geom.is_empty:
            yield geom
    elif isinstance(geom, (MultiPolygon, GeometryCollection)):
        for partie in geom.geoms:
            yield from sous_polygones(partie)


def aire_signee(points):
    return sum(x * points[(i + 1) % len(points)][1] -
               points[(i + 1) % len(points)][0] * y
               for i, (x, y) in enumerate(points))


def encode_geometrie(geom, xmin, ymax, taille):
    """Projette un polygone EPSG:3857 en coordonnées de la tuile MVT."""
    commandes = []
    curseur_x = curseur_y = 0
    for polygone in sous_polygones(geom):
        # Extérieur puis trous. L'extérieur doit être horaire à l'écran.
        for numero, anneau in enumerate([polygone.exterior, *polygone.interiors]):
            points = []
            for x, y in anneau.coords[:-1]:
                point = (round((x - xmin) / taille * EXTENT),
                         round((ymax - y) / taille * EXTENT))
                if not points or point != points[-1]:
                    points.append(point)
            if len(points) > 1 and points[0] == points[-1]:
                points.pop()
            if len(set(points)) < 3 or aire_signee(points) == 0:
                continue
            exterior = numero == 0
            if (aire_signee(points) > 0) != exterior:
                points.reverse()
            commandes.append(9)  # MoveTo, 1 sommet
            dx, dy = points[0][0] - curseur_x, points[0][1] - curseur_y
            commandes.extend((zigzag(dx), zigzag(dy)))
            curseur_x, curseur_y = points[0]
            commandes.append(((len(points) - 1) << 3) | 2)  # LineTo
            for x, y in points[1:]:
                commandes.extend((zigzag(x - curseur_x), zigzag(y - curseur_y)))
                curseur_x, curseur_y = x, y
            commandes.append(15)  # ClosePath
    return b''.join(entier_variable(v) for v in commandes)


def encode_couche(nom, objets, xmin, ymax, taille):
    """Un objet = (géométrie Shapely, dictionnaire d'attributs)."""
    cles, valeurs = [], []
    id_cle, id_valeur = {}, {}
    features = []
    for geom, proprietes in objets:
        geom_bytes = encode_geometrie(geom, xmin, ymax, taille)
        if not geom_bytes:
            continue
        tags = []
        for cle, valeur in proprietes.items():
            if valeur is None:
                continue
            if cle not in id_cle:
                id_cle[cle] = len(cles)
                cles.append(cle)
            identifiant = (type(valeur).__name__, valeur)
            if identifiant not in id_valeur:
                id_valeur[identifiant] = len(valeurs)
                if isinstance(valeur, str):
                    valeurs.append(champ_texte(1, valeur))
                elif isinstance(valeur, float):
                    valeurs.append(entier_variable(3 * 8 + 1) + struct.pack('<d', valeur))
                else:  # entiers >= 0
                    valeurs.append(champ_entier(5, int(valeur)))
            tags.extend((id_cle[cle], id_valeur[identifiant]))
        feature = (champ_texte(2, b''.join(entier_variable(i) for i in tags)) +
                   champ_entier(3, 3) + champ_texte(4, geom_bytes))
        features.append(champ_texte(2, feature))
    if not features:
        return b''
    return (champ_texte(1, nom) + b''.join(features) +
            b''.join(champ_texte(3, k) for k in cles) +
            b''.join(champ_texte(4, v) for v in valeurs) +
            champ_entier(5, EXTENT) + champ_entier(15, 2))


def position_tuile(z, x, y):
    taille = 2 * LARGEUR / (2 ** z)
    xmin = -LARGEUR + x * taille
    ymax = LARGEUR - y * taille
    return xmin, ymax, taille


def numero_tuile(z, x, y):
    """Ordre Hilbert PMTiles (z, x, y -> tileID)."""
    n = 1 << z
    d = 0
    pas = n >> 1
    while pas:
        rx, ry = int(bool(x & pas)), int(bool(y & pas))
        d += pas * pas * ((3 * rx) ^ ry)
        if ry == 0:
            if rx == 1:
                x, y = n - 1 - x, n - 1 - y
            x, y = y, x
        pas >>= 1
    return (4 ** z - 1) // 3 + d


def repertoire(entrees):
    """Répertoire PMTiles : deltas d'ID, tailles, positions."""
    sortie = BytesIO()
    sortie.write(entier_variable(len(entrees)))
    ancien = 0
    for identifiant, decalage, longueur in entrees:
        sortie.write(entier_variable(identifiant - ancien))
        ancien = identifiant
    for _ in entrees:
        sortie.write(entier_variable(1))  # une seule tuile par entrée
    for _, _, longueur in entrees:
        sortie.write(entier_variable(longueur))
    precedent_fin = None
    for _, decalage, longueur in entrees:
        valeur = 0 if precedent_fin == decalage else decalage + 1
        sortie.write(entier_variable(valeur))
        precedent_fin = decalage + longueur
    return gzip.compress(sortie.getvalue(), mtime=0)


def ecrire_pmtiles(chemin, tuiles, bornes, zoom_min, zoom_max, champs):
    """Archive PMTiles v3 contenant les tuiles gzip MVT indexées."""
    tuiles = sorted(tuiles.items(), key=lambda item: numero_tuile(*item[0]))
    entrees, blocs, position = [], [], 0
    for (z, x, y), donnees in tuiles:
        contenu = gzip.compress(donnees, mtime=0)
        entrees.append((numero_tuile(z, x, y), position, len(contenu)))
        blocs.append(contenu)
        position += len(contenu)
    rep = repertoire(entrees)
    if 127 + len(rep) > 16384:
        raise ValueError('Répertoire PMTiles trop gros : diminuer zoom_max.')
    description = {
        'name': 'Communes du Parc national des Pyrénées — aplats sans contours',
        'type': 'overlay', 'version': '1.0.0',
        'attribution': 'IGN ADMIN EXPRESS 2026 ; INSEE (2022) ; DREAL Nouvelle-Aquitaine (2024)',
        'vector_layers': [
            {'id': 'communes', 'fields': champs, 'minzoom': zoom_min, 'maxzoom': zoom_max},
        ],
    }
    meta = gzip.compress(json.dumps(description, ensure_ascii=False).encode(), mtime=0)
    root_offset = 127
    meta_offset = root_offset + len(rep)
    donnees_offset = meta_offset + len(meta)
    minx, miny, maxx, maxy = bornes
    pos = lambda longitude, latitude: struct.pack('<ii', round(longitude * 1e7), round(latitude * 1e7))
    header = (b'PMTiles' + bytes([3]) + struct.pack(
        '<11Q', root_offset, len(rep), meta_offset, len(meta),
        donnees_offset, 0, donnees_offset, position,
        len(entrees), len(entrees), len(entrees)) +
        bytes([1, 2, 2, 1, zoom_min, zoom_max]) +
        pos(minx, miny) + pos(maxx, maxy) +
        bytes([8]) + pos((minx + maxx) / 2, (miny + maxy) / 2))
    assert len(header) == 127, len(header)
    with open(chemin, 'wb') as fichier:
        fichier.write(header + rep + meta)
        for bloc in blocs:
            fichier.write(bloc)
    return len(tuiles), position, len(rep)
