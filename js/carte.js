// 1. Bibliothèque et chemins des fichiers du projet.
import * as maplibregl from 'https://unpkg.com/maplibre-gl@6.2.0/dist/maplibre-gl.mjs';

const fichierPMTiles = 'tuiles/parc_pyrenees.pmtiles';
const dossierDonnees = 'donnees/resultats/';
const verts = ['#e5f5e0', '#a1d99b', '#41ab5d', '#006d2c'];
const format = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 2 });

// 2. Fiche d'une commune : mêmes champs pour le polygone et le cercle.
function afficherFiche(commune) {
  const statuts = {
    adhesion: "Aire d'adhésion uniquement",
    coeur: 'Cœur uniquement',
    mixte: "Cœur et aire d'adhésion"
  };
  document.getElementById('nom').textContent = commune.nom;
  document.getElementById('statut').textContent = statuts[commune.statut];
  document.getElementById('habitants').textContent = format.format(commune.population);
  document.getElementById('pourcentage').textContent = format.format(commune.part_coeur) + ' %';
  document.getElementById('fiche').hidden = false;
}
document.getElementById('fermer').addEventListener('click', () => {
  document.getElementById('fiche').hidden = true;
});

// Le rayon est proportionnel à la racine carrée des habitants :
// la SURFACE du cercle est donc proportionnelle à la population.
function rayon(population) {
  return Math.sqrt(population / Math.PI) * 0.5;
}

// 3. Légendes : les seuils proviennent du calcul Python, pas de chiffres inventés.
function afficherLegendes(seuils) {
  const tranches = [
    ['#e5e7e6', '0 %'],
    [verts[0], '> 0 à < ' + format.format(seuils[0]) + ' %'],
    [verts[1], format.format(seuils[0]) + ' à < ' + format.format(seuils[1]) + ' %'],
    [verts[2], format.format(seuils[1]) + ' à < ' + format.format(seuils[2]) + ' %'],
    [verts[3], '≥ ' + format.format(seuils[2]) + ' %']
  ];
  document.getElementById('legende-taux').innerHTML = tranches.map(([couleur, texte]) =>
    `<div class="ligne"><span class="couleur" style="background:${couleur}"></span>${texte}</div>`
  ).join('') + '<small>4 quantiles calculés sur les taux positifs.</small>';

  document.getElementById('legende-population').innerHTML = [100, 1000, 5000].map(pop => {
    const taille = 2 * rayon(pop);
    return `<div class="ligne"><span class="cercle" style="width:${taille}px;height:${taille}px"></span>${format.format(pop)} habitants</div>`;
  }).join('');
}

// 4. Chargement des données et création de la carte.
async function demarrer() {
  // Données statistiques calculées dans python/construire.py.
  const communes = await fetch(dossierDonnees + 'communes_index.json').then(r => r.json());
  const { seuils } = await fetch(dossierDonnees + 'quantiles.json').then(r => r.json());
  afficherLegendes(seuils);

  // Transforme les 69 points intérieurs aux communes en couche de cercles.
  const points = {
    type: 'FeatureCollection',
    features: communes.map(c => ({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [c.lon, c.lat] },
      properties: { ...c, rayon: rayon(c.population) }
    }))
  };

  // L'archive PMTiles est petite : chargement en une fois, puis lecture des tuiles.
  // Cela fonctionne sur GitHub Pages sans dépendre des réponses HTTP 206.
  const reponse = await fetch(fichierPMTiles);
  if (!reponse.ok) throw new Error('Fichier PMTiles introuvable.');
  if (!window.pmtiles) throw new Error('Bibliothèque PMTiles non chargée (connexion Internet).');
  const fichier = new File([await reponse.blob()], 'parc_pyrenees.pmtiles');
  const archive = new window.pmtiles.PMTiles(new window.pmtiles.FileSource(fichier));
  const protocole = new window.pmtiles.Protocol();
  protocole.add(archive);
  maplibregl.addProtocol('pmtiles', protocole.tile);

  // Une couche polygonale PMTiles : seulement des APLATS, aucun trait de limite.
  // Les 55 communes à taux nul sont grises, les 14 autres en 4 quantiles verts.
  const couleurs = ['step', ['get', 'part_coeur'], '#e5e7e6',
    0.000001, verts[0], seuils[0], verts[1], seuils[1], verts[2], seuils[2], verts[3]];

  const carte = new maplibregl.Map({
    container: 'carte',
    center: [-0.16, 42.95], zoom: 8,
    style: {
      version: 8,
      sources: {
        'ign': {
          type: 'raster', tileSize: 256,
          tiles: ['https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2&STYLE=normal&FORMAT=image/png&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}'],
          attribution: '© IGN · Plan IGN'
        },
        'communes': { type: 'vector', url: 'pmtiles://parc_pyrenees.pmtiles',
          attribution: '© IGN ADMIN EXPRESS 2026 · INSEE 2022 · DREAL 2024' },
        'points': { type: 'geojson', data: points }
      },
      layers: [
        { id: 'fond-couleur', type: 'background', paint: { 'background-color': '#eef1ea' } },
        { id: 'fond', type: 'raster', source: 'ign', paint: { 'raster-opacity': 0.55 } },
        { id: 'taux', type: 'fill', source: 'communes', 'source-layer': 'communes',
          paint: { 'fill-color': couleurs, 'fill-opacity': 0.83, 'fill-antialias': false } },
        { id: 'population', type: 'circle', source: 'points',
          paint: { 'circle-radius': ['get', 'rayon'], 'circle-color': '#376a9b',
            'circle-opacity': 0.78, 'circle-stroke-color': '#ffffff', 'circle-stroke-width': 1 } }
      ]
    }
  });

  // 5. Commandes SIG : visibilité des couches et clic sur les entités.
  carte.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');
  carte.fitBounds([[-0.8, 42.61], [0.41, 43.24]], { padding: 22, duration: 0 });
  document.querySelectorAll('input[data-couche]').forEach(caseACocher => {
    caseACocher.addEventListener('change', () => {
      carte.setLayoutProperty(caseACocher.dataset.couche, 'visibility',
        caseACocher.checked ? 'visible' : 'none');
    });
  });
  carte.on('click', 'taux', e => afficherFiche(e.features[0].properties));
  carte.on('click', 'population', e => afficherFiche(e.features[0].properties));
  carte.on('mouseenter', 'taux', () => carte.getCanvas().style.cursor = 'pointer');
  carte.on('mouseleave', 'taux', () => carte.getCanvas().style.cursor = '');
  carte.on('load', () => { document.getElementById('message').hidden = true; });
}

// 6. Message lisible en cas d'erreur.
demarrer().catch(erreur => {
  document.getElementById('message').textContent = 'Erreur : ' + erreur.message;
  console.error(erreur);
});
