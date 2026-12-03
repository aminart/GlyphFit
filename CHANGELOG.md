# Historique des versions

## [Non publié]

## [0.1.0] — 2026-12-03

Première version.

### Ajouté
- Ajout d'un caractère dessiné dans Figma (fichier SVG ou copier-coller) à une copie de chaque graisse d'une police .ttf ou .otf.
- Contrôle de cohérence avec les caractères de référence : alignements, épaisseur des traits, densité, largeur, approches, contreformes à 16 px, intégrité du reste de la police.
- Corrections proposées et curseurs : hauteur, position, marges, épaisseur des traits, largeur, ouverture des blancs, inclinaison (réglée d'office pour l'italique).
- Report des réglages sur toutes les graisses, épaisseur adaptée à chacune ; annuler et rétablir.
- Mode « En haut (exposant) » préparé d'après les exposants de la police.
- Avis de l'IA (modèle avec vision) et SVG corrigé à comparer, depuis le fichier .env ou le modèle de Studio Dock.
- Livraison : polices, version web .woff2, planches, page de test à faire valider et fiche de saisie du caractère.
- Sauvegarde automatique du travail sur le poste et reprise au lancement suivant.
- Contrat Studio Dock : port 8130, `--port`, `--no-browser`, `--version`, `/health`.
