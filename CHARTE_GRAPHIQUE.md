# Charte graphique RamWatch : « Veilleur de nuit »

Direction choisie par Cédric le 2026-11-14, parmi trois (veilleur de nuit, natif Windows 11, atelier clair).
Elle s'applique à la grande fenêtre (version 0.9.0), au panneau, aux avis et à À propos (0.9.1), puis à l'installeur.
Toute nouvelle décision visuelle passe par Cédric avant d'être appliquée.

## 1. Idée

RamWatch est un hibou qui veille la nuit sur la mémoire du PC. La fenêtre reprend le fond bleu nuit de son icône,
le vert de son corps pour l'état et les actions, l'or de ses serres pour les gains.
Le hibou n'est pas une décoration : ses deux yeux sont les deux jauges de RamWatch.

Ce qui nous distingue des « optimiseurs » : pas de bouton magique, pas de chiffre gonflé. Le visuel est calme,
précis, et ce qu'il affiche est mesuré.

## 2. Palette

| Nom | Code | Usage |
|---|---|---|
| Nuit 950 | `#0F1524` | menu latéral, texte sur bouton vert |
| Nuit 900 | `#141B2D` | fond de la fenêtre (celui de l'icône) |
| Nuit 800 | `#1C2540` | cartes, rangée sélectionnée du menu |
| Nuit 700 | `#2A3556` | pistes des jauges, bordures, séparateurs |
| Nuit 600 | `#34416A` | survol |
| Texte | `#EDEFF5` | texte principal |
| Texte second | `#9AA3B8` | libellés, détails |
| Texte discret | `#6B7590` | dates, mentions ; seulement en 14 px et plus, jamais sur Nuit 700 |
| Vert veilleur | `#1D9E75` | état normal, jauge, bouton principal, interrupteur |
| Vert clair | `#5DCAA5` | texte vert (valeurs positives, liens) |
| Or | `#E8C468` | gains durables, mise en avant, élément de menu actif |
| Ambre | `#EF9F27` | niveau orange (mémoire tendue), bec du hibou |
| Rouge | `#E24B4A` | niveau rouge, en aplat seulement (jauge, pastille) |
| Rouge clair | `#F09595` | texte d'alerte |

Règles :
- **Un seul bouton vert par vue** (l'action principale). Les autres sont en contour Nuit 700.
- **Bouton vert : texte Nuit 950**, jamais blanc (contraste 3,4, insuffisant).
- **L'or est rare** : gains durables et élément actif du menu. S'il est partout, il ne signale plus rien.
- Les niveaux d'alerte gardent leurs couleurs actuelles (vert, ambre, rouge) : l'icône près de l'horloge et la fenêtre parlent la même langue.

Contrastes mesurés (WCAG, 4,5 requis pour le texte courant) :

| Texte \ fond | 950 | 900 | 800 | 700 |
|---|---|---|---|---|
| Texte | 15,8 | 14,9 | 13,2 | 10,5 |
| Texte second | 7,2 | 6,8 | 6,0 | 4,8 |
| Texte discret | 4,0 | 3,7 | 3,3 | 2,6 |
| Vert veilleur | 5,4 | 5,1 | 4,5 | 3,6 |
| Vert clair | 9,1 | 8,5 | 7,5 | 6,0 |
| Or | 10,9 | 10,2 | 9,0 | 7,2 |
| Ambre | 8,4 | 7,9 | 7,0 | 5,5 |
| Rouge | 4,6 | 4,4 | 3,8 | 3,1 |
| Rouge clair | 8,2 | 7,7 | 6,8 | 5,4 |

## 3. Typographie

Police du système : **Segoe UI Variable Text** (Windows 11), repli **Segoe UI**. Pas de police embarquée : rien à charger, rendu net. GDI ne se rabat pas seul sur une police absente (il prend Microsoft Sans Serif) : `Charte.cs` vérifie qu'elle est installée.
- Ce qui suit un titre de page sur sa ligne (sous-titre, pastille) se place d'après la largeur mesurée du titre, jamais à une distance fixe.
- **Clavier** : Tab et Maj+Tab parcourent les éléments cliquables (anneau de focus Vert clair, 2 px), Entrée ou Espace les activent, Ctrl+Tab change de page, flèches et Page précédente / suivante font défiler.

| Rôle | Style | Taille |
|---|---|---|
| Titre de page | Semibold | 15 pt |
| Titre de carte | Semibold | 10,5 pt |
| Grand chiffre | Semibold, chiffres à chasse fixe | 13 à 20 pt (13 dans les yeux du hibou, 20 pour les gains) |
| Texte courant | Regular | 10 pt |
| Libellé, détail | Regular | 9 pt |

- Les chiffres qui bougent (pourcentages, Go) sont alignés en chasse fixe : ils ne doivent pas faire danser la mise en page.
- Majuscule au premier mot seulement, jamais de titre tout en capitales.
- Unités françaises : « 57 % », « 10,9 Go », espace avant le signe.

## 4. Formes et espaces

- Grille de 4 px. Marges de fenêtre 24 px, espace entre cartes 12 px, intérieur des cartes 14 à 16 px.
- Rayons : 12 px pour les cartes, 8 px pour les boutons et champs, 6 px pour les rangées de menu.
- Pas d'ombre portée, pas de dégradé : des aplats de bleus de plus en plus clairs suffisent à étager.
- Coins arrondis de Windows 11 sur la fenêtre (attribut DWM 33) et barre de titre sombre (attribut 20).

## 5. Icônes

- **Segoe Fluent Icons** (repli Segoe MDL2 Assets), au trait, 16 px dans le menu, 20 px dans les cartes.
- Couleur Texte second au repos, Or pour l'élément actif du menu, Vert pour une action.
- Une icône a toujours un libellé ou une infobulle.

## 6. Le hibou

### Le logo (piste A, choisie le 2026-11-14)
- **Un seul hibou** : le logo reprend la géométrie exacte du grand hibou de l'Accueil (`DessinHibou.cs`) : silhouette Nuit 700, deux yeux-jauges (gauche vert, droite ambre, arcs figés), bec ambre, deux pattes à trois serres or. L'ancien hibou vert (0.2 à 0.8) est retiré.
- Sources : `windows/assets/ramwatch.svg` (32 px et plus, sur tuile Nuit 900), `ramwatch-petit.svg` (16 à 24 px : silhouette Nuit 600, yeux et jauges agrandis, sans pattes), `ramwatch-sans-fond.svg` (menu de la grande fenêtre). `generer-icone.ps1` en tire `ramwatch.ico`, `ramwatch-256.png` et `ramwatch-menu.png`.
- En haut du menu latéral, sans tuile, à 36 px, suivi de « RamWatch » en Semibold.
- L'icône près de l'horloge reste l'anneau de pourcentage : elle montre une mesure, pas la marque.
- Marge libre autour : un quart de sa taille. Jamais déformé, recoloré, ombré, ni posé sur un fond chargé.
- Les deux pattes ont trois serres : ne jamais en dessiner quatre.

### Les yeux-jauges (Accueil)
- L'**œil gauche** montre la RAM libre, l'**œil droit** la mémoire engagée : les deux signaux de RamWatch.
- Chaque œil est un anneau de 10 px d'épaisseur sur piste Nuit 700, coloré selon son niveau (vert, ambre, rouge), avec le pourcentage au centre et son libellé dessous.
- Le bec ambre est posé entre les deux yeux, la silhouette du hibou en Nuit 800 derrière : on reconnaît l'icône.

### Ses états
| État | Quand | Dessin |
|---|---|---|
| Veille | tout va bien | yeux ouverts, pupilles rondes, anneaux verts |
| Attentif | un signal à l'orange | pupilles plus petites, anneau concerné ambre |
| Alerte | un signal au rouge | yeux grands ouverts, anneau concerné rouge |
| Endormi | mode automatique coupé | paupières mi-closes : il regarde, il n'agit pas |
| Content | juste après un gain durable | petit éclat d'or dans l'œil, 3 s |

Les changements d'état se font en fondu (300 ms), jamais en clignotement : RamWatch ne doit pas attirer l'œil sans raison.

### Ailleurs
- **Écrans vides** : le hibou en petit avec une phrase, par exemple « Rien à signaler, le hibou veille ».
- **Avis importants** (fuite, fermeture) : le logo à gauche du titre.
- **Installeur** et **À propos** : le logo en grand.

## 7. Composants

- **Menu latéral** (Nuit 950, 180 px) : logo, puis Accueil, Applis, Processeur, Démarrage, Bilan, Conseils, Journal ; Réglages et À propos en bas. Élément actif : fond Nuit 800, filet Or de 3 px à gauche, texte Texte, icône Or.
- **Carte** : fond Nuit 800, rayon 12 px, titre de carte en haut à gauche.
- **Bouton principal** : fond Vert veilleur, texte Nuit 950. **Bouton secondaire** : contour Nuit 700, texte Texte, survol Nuit 600.
- **Interrupteur** : piste Vert veilleur quand actif, Nuit 700 sinon ; pastille blanche.
- **Pastille de profil** (Jeu, Création, Bureau) : fond Nuit 700, texte Vert clair.
- **Pastille de compteur** (nombre de conseils, sur la rubrique Conseils) : fond Or, texte Nuit 950.
- **Rangée de liste** (Applis) : survol Nuit 700, rangée choisie Nuit 600. Survol du bouton principal : Vert clair.
- **Champ « − valeur + »** (seuils) : contour Nuit 700, rayon 8 px, survol de − ou + en Nuit 600.
- **Puce** (listes des Réglages) : fond Nuit 700, « ✕ » pour retirer ; « + Ajouter » en contour vert, texte Vert clair.
- **Zone qui défile** : molette, ascenseur fin (piste Nuit 700, curseur Nuit 600) à droite.

## 8. Textes affichés

- Vouvoiement, phrases courtes, ce qui s'est passé puis ce qu'on peut faire.
- Jamais « optimiser », « nettoyer », « booster ». On écrit ce qui est fait : « 2,1 Go rendus », « modèles déchargés ».
- Un gain temporaire (dégonflage) est toujours dit temporaire.
- Pas de tiret cadratin, pas de point d'exclamation dans l'interface.

## 9. Thème clair

Validé par Cédric et livré en 0.9.1. Choix dans Réglages > Général : Automatique (suit `AppsUseLightTheme` de Windows, y compris en cours de route), Clair ou Sombre.

Les rôles gardent leur nom, seule la valeur change (`Charte.cs`, propriétés lues à chaque dessin) :

| Rôle | Sombre | Clair |
|---|---|---|
| Nuit 950 (menu) | `#0F1524` | `#EDE6D6` |
| Nuit 900 (fond) | `#141B2D` | `#F6F1E6` |
| Nuit 800 (cartes) | `#1C2540` | `#FFFDF8` |
| Nuit 700 (pistes, filets, survol de rangée) | `#2A3556` | `#E3D9C5` |
| Nuit 600 (survol fort) | `#34416A` | `#D2C6AE` |
| Texte | `#EDEFF5` | `#141B2D` |
| Texte second | `#9AA3B8` | `#4F5A72` |
| Vert clair (texte) | `#5DCAA5` | `#0B6B4E` |
| Or (texte) | Or | `#785808` |
| Ambre (texte) | Ambre | `#8F4E00` |
| Rouge clair (texte) | `#F09595` | `#B42828` |

Règles :
- Les aplats (vert, or, ambre, rouge des jauges, boutons, pastilles) ne changent pas ; leur encre reste Nuit 950 sombre (`Charte.EncreAplat`).
- Un texte coloré passe par sa variante texte (`OrTexte`, `AmbreTexte`, `NiveauTexte`), jamais par l'aplat : l'or et l'ambre purs sont illisibles sur ivoire.
- Les cartes ont un filet Nuit 700 d'un pixel en clair (`Dessin.Carte`), sinon elles se fondent dans le fond.
- Le hibou garde ses couleurs de nuit dans les deux thèmes (`Charte.Sombre`), comme l'icône.
- La barre de titre suit le thème (attribut DWM 20).

Contrastes mesurés en clair : textes colorés de 5,7 à 6,5 sur fond et cartes, texte second 6,1 et 6,8.
