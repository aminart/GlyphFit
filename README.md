# GlyphFit

Ajouter un caractère à une police existante, et vérifier qu'il s'y intègre. App de la suite Studio Dock.

GlyphFit prend un dessin fait dans Figma, l'ajoute à une **copie** de chaque graisse de la police (.ttf ou .otf),
mesure en direct s'il s'accorde avec les autres caractères, propose les réglages qui corrigent les écarts, et livre
les polices avec une page de test à faire valider. Les polices sont traitées sur le poste : elles ne sont jamais
envoyées nulle part, IA comprise.

## Utilisation

1. **Dessinez dans Figma.** Tapez quelques lettres de la police en taille 1000 et dessinez entre elles.
2. **Chargez les polices et le dessin.** Fichiers .ttf / .otf de chaque graisse, puis le SVG : fichier, ou forme
   copiée dans Figma (clic droit › Copier/Coller en tant que › Copier en SVG) et collée avec Ctrl + V.
3. **Indiquez l'intention** : avec quoi le caractère doit s'accorder (capitales, minuscules, chiffres, exposant…)
   et son code Unicode (U+E000 et suivants pour un symbole propre à l'entreprise).
4. **Ajustez** : contrôle de cohérence (alignements, épaisseur des traits, densité, largeur, approches,
   contreformes à 16 px, intégrité du reste de la police), corrections proposées, curseurs, report des réglages
   sur toutes les graisses, inclinaison automatique pour l'italique, annuler / rétablir (Ctrl + Z).
5. **Livrez** (onglet Livraison) : numéro de version, puis une archive avec les polices, la version web (.woff2)
   en option, les planches de contrôle, `page-de-test.html` (polices intégrées, à ouvrir sur n'importe quel poste)
   et une fiche pour taper le caractère (raccourci AutoHotkey, Alt + X…).

Le travail est enregistré automatiquement dans le navigateur et proposé à la reprise au lancement suivant.

Les seuils du contrôle sont indicatifs : un symbole peut différer volontairement des lettres. Le style, les
courbes et le crénage restent à valider à l'œil.

## IA (facultative)

L'avis de l'IA (modèle avec vision) commente la planche et peut proposer un SVG corrigé, à comparer avant de
l'adopter. Ordre suivi, comme dans les autres apps de la suite :

1. le fichier `.env` de GlyphFit (onglet Réglages de l'IA : adresse, clé, certificat .crt, modèle ; ou un modèle Ollama) ;
2. sinon le modèle attribué à GlyphFit dans **Studio Dock › Réglages › Modèles d'IA**.

Envoyés au clic seulement : la planche (image), les mesures, les réglages, l'intention et, pour un SVG corrigé,
le code du SVG. Jamais le fichier de police. Le `.env` est en clair : ne le partagez pas.

## Studio Dock

| | |
|---|---|
| Identifiant | `glyphfit` |
| Port réservé | **8130** |
| Exe | `GlyphFit-X.Y.Z.exe` (release GitHub) |
| Contrat | `--port N` (code 2 si pris par une autre app), `--no-browser`, `--version`, `GET /health` |

Fiche du catalogue : [`catalogue-glyphfit.json`](catalogue-glyphfit.json). Icône : [`icone/`](icone).

## Développement

```
python -m pip install -r requirements-dev.txt
python app.py                 # http://127.0.0.1:8130/
python -m pytest
```

Windows : `lancer.bat`. Exe : `build_exe.bat` (PyInstaller, `GlyphFit.spec`).

| Fichier | Rôle |
|---|---|
| `app.py` | Serveur local, API, contrat Studio Dock |
| `index.html` | Interface (design system Night Navy, sans dépendance) |
| `ajouter_glyphe.py` | Ajout du caractère à une police |
| `controle_glyphe.py`, `coherence.py` | Planche, mesures, contrôle de cohérence |
| `ia.py` | Connexion à l'IA (.env ou Studio Dock), lecture du SVG proposé |
| `studiodock_ia.py` | Copie du contrat IA de Studio Dock : ne pas modifier ici |

## Versions

Le numéro vit dans `VERSION`. Chaque changement visible ajoute une ligne au `CHANGELOG.md` sous « Non publié ».
Pour publier : `python scripts/bump_version.py patch|minor|major`, puis une PR. **À sa fusion, la release se publie
toute seule** (tag, notes du CHANGELOG, `GlyphFit-X.Y.Z.exe` et zip joints).

## Limites

Polices variables et CFF de type CID non gérées ; pas de crénage pour le nouveau caractère ; signature numérique
supprimée si la police en avait une.
