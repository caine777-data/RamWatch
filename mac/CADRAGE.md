# RamWatch pour Mac : cadrage

Rédigé le 2026-11-16, à valider par Cédric avant toute ligne de code. Complète le cahier des charges (§ 2, 4, 5), qui reste la référence pour les règles communes.

## 1. Promesse

Sur Mac, RamWatch est un **veilleur qui prévient et ferme**, pas un outil qui récupère de la mémoire : macOS ne laisse ni vider la mémoire d'une autre appli, ni baisser sa priorité mémoire. Ce qu'il apporte, comme sous Windows : savoir qui pèse, protéger ce qui compte (jeu, appli au premier plan, son, document non enregistré), et fermer proprement l'appli la plus sacrifiable avant que macOS ne s'étouffe.

## 2. Ce qui change par rapport à Windows

| Sujet | Windows | Mac |
|---|---|---|
| Indicateur principal | mémoire engagée, limite fixe | **pression mémoire** (normale, élevée, critique), comme le Moniteur d'activité, plus le swap utilisé |
| Lecture | `GlobalMemoryStatusEx` | `sysctl kern.memorystatus_vm_pressure_level` (1, 2, 4) et `kern.memorystatus_level` (part libre) ; `vm.swapusage` |
| Mémoire d'une appli | mémoire privée | « empreinte » (`phys_footprint`, la colonne Mémoire du Moniteur d'activité), par `proc_pid_rusage` |
| Regrouper les processus | par nom d'exe | par appli : tout ce qui vit dans `Nom.app/Contents` (Safari et ses processus web, Chrome et ses assistants) |
| Dégonfler | oui | **non** (bouton absent) |
| Priorité mémoire | un cran plus bas | **non** |
| Fermer | `WM_CLOSE` à toutes les fenêtres | « Quitter » (`NSRunningApplication.terminate`, comme Cmd+Q : l'appli peut demander d'enregistrer) ; Forcer = `forceTerminate` |
| Document non enregistré | `*` dans le titre | l'appli refuse de quitter et affiche sa feuille d'enregistrement : RamWatch n'insiste pas |
| Jeu en cours | plein écran D3D, dossiers de jeux | appli au premier plan en plein écran, ou sous `steamapps` |
| Mode efficacité | EcoQoS | mode « arrière-plan » de macOS (`setpriority` `PRIO_DARWIN_BG`), mêmes règles |
| Pilotes ComfyUI, Ollama | oui | identiques (HTTP local) |
| Icône | près de l'horloge, pastille chiffrée | barre des menus : petit anneau de la couleur du niveau, sans chiffre (la barre est trop étroite pour un pourcentage lisible) |
| Démarrage avec la session | clé `Run` | LaunchAgent dans `~/Library/LaunchAgents` |
| Fichiers | `%APPDATA%\RamWatch` | `~/Library/Application Support/RamWatch`, **mêmes formats** (reglages.json, journal.txt, historique.csv) |
| Livraison | installeur Inno Setup | `RamWatch-macOS.dmg`, non signé : clic droit puis Ouvrir au premier lancement |

Seuils Mac (cahier § 5.1) : pression élevée deux relevés de suite → avis ; critique deux relevés de suite → fermeture de l'appli la plus sacrifiable après préavis de 10 s. Score de sacrifice, listes « jamais » et « sacrifiable », apprentissage : identiques.

## 3. Un obstacle dans le choix du cahier

Le cahier prévoit pystray (icône) et CustomTkinter (fenêtres). Sur macOS, **les deux exigent le fil principal** et ont chacun leur boucle : pystray y lance la boucle Cocoa, Tk la sienne. Les faire cohabiter tient du bricolage (fenêtres qui ne s'ouvrent pas, plantages au réveil). D'où la décision 1 ci-dessous.

## 4. Découpage proposé (versions Mac à part : 0.1, 0.2…)

1. **0.1, le squelette** : icône dans la barre des menus, relevé toutes les 5 s, menu avec pression, swap et les trois plus grosses applis, journal, réglages, démarrage avec la session. Tests des règles (pytest) et CI macOS qui fabrique le .dmg.
2. **0.2, le panneau** : clic sur l'icône, panneau compact de la charte (anneau, cause, trois applis, Fermer puis Forcer), listes « jamais » et « sacrifiable ».
3. **0.3, le mode automatique** : protections, score, préavis, fermeture ; pilotes ComfyUI et Ollama ; mode jeu ; mode efficacité.
4. **0.4, la grande fenêtre** : Accueil avec le hibou, Applis, Bilan, Journal, Réglages, thème clair et sombre.

Chaque étape : tests verts sur la CI macOS, .dmg téléchargeable, puis essai sur un vrai Mac.

## 5. Ce qui se réutilise

- La charte (couleurs, hibou, textes), les règles et seuils, les formats de fichiers : on porte, on ne réinvente pas.
- Les 28 tests Windows décrivent les règles : ils deviennent les premiers tests pytest (emballés, fuites, seuils, historique).
- Le code C# ne se réutilise pas tel quel.

## 6. Risques

- **Pas de Mac pour essayer** : la CI vérifie la compilation et les règles, pas l'écran ni les vraies fermetures.
- **Notifications** : une appli non signée peut se voir refuser les notifications du système. Repli : petite fenêtre d'avis maison, comme sous Windows.
- **Puces Intel et Apple** : la CI GitHub fabrique pour Apple (M1 et suivants) ; une version Intel demande un second build.
- **Gatekeeper** : sans compte Apple Developer (99 $ par an), le premier lancement passe par clic droit puis Ouvrir, et macOS peut marquer le .dmg téléchargé comme « endommagé » (à contourner par `xattr -cr`, à expliquer dans le LISEZMOI).

## 7. Décisions de Cédric (2026-11-16)

1. **Interface : PyObjC seul.** Icône, panneau et fenêtres dans la boucle Cocoa ; pystray et CustomTkinter, prévus au cahier § 2, sont abandonnés pour le Mac. Dépendances : `pyobjc-framework-Cocoa`, `psutil` ; le reste en `ctypes` (`libproc`, `sysctl`).
2. **Mac d'essai : oui, puce Apple.** Le build de la CI (runner `macos-latest`, arm64) suffit ; pas de build Intel pour l'instant.
3. **Départ : 0.1 puis 0.2 d'affilée**, puis essai de Cédric sur son Mac avant la 0.3.

## 8. Réalisation (2026-11-17)

0.1 et 0.2 sont écrites (`mac/ramwatch/`, version `0.2.0`). Pas encore essayées sur un Mac : la CI macOS doit d'abord tourner.

- **Lecture** (`systeme.py`) : sysctl et `proc_pid_rusage` par ctypes, liste des processus par psutil. Regroupement par appli d'après le processus **responsable** que désigne macOS (`responsibility_get_pid_responsible_for_pid`, fonction privée mais exportée, avec repli sur le chemin) : les processus web de Safari, rangés dans `/System`, comptent ainsi pour Safari. Chemins mis en cache par processus.
- **Jauge** : pourcentage de pression = 100 − part libre (`kern.memorystatus_level`), comme le graphique du Moniteur d'activité. Couleur : le pire de la pression de macOS (1, 2, 4) et de la part libre sous les seuils « RAM » (15 et 10 %).
- **Historique** : mêmes colonnes que Windows ; la mémoire engagée devient la pression, la limite devient la RAM installée, les octets engagés deviennent le swap utilisé (en-tête de `historique.py`).
- **Panneau** : dessiné à la main d'après `Panneau.cs` (340 pt de large), thème clair ou sombre selon `Theme` des réglages. Pastilles « mémoire libre » et « swap utilisé » à la place de « RAM libre » et « installée ».
- **Listes** : clic droit sur une ligne du panneau, et sous-menus du menu de l'icône. `reglages.json` garde intacts les champs propres à Windows.
- **Ouverture à la connexion** : activée une fois, au premier lancement depuis Applications (jamais depuis le .dmg monté) ; case dans le menu.
- **Fuites et emballements** : détecteurs portés et testés ; en 0.2 ils écrivent seulement au journal (une fois par jour et par appli), l'avis viendra avec la 0.3.
- **Tests** : 47 en Python (règles portées des tests C#, regroupement, réglages, LaunchAgent, fermetures), plus 8 propres à macOS (vrai relevé, rendu du panneau et de l'icône en PNG, déposés dans les artefacts de la CI).

À valider par Cédric à l'essai (choix faits en l'absence de maquette Mac) : textes des causes (« Le Mac ralentit », « Pression critique »), pastilles libre et swap, listes par clic droit, ouverture à la connexion activée d'office.

**Tags** : `mac-vX.Y.Z` (ex. `mac-v0.2.0`), séparés des `v*` de Windows ; ils publient une préversion GitHub avec le .dmg. Une branche `mac-*` lance aussi la CI Mac, sans release.

## 9. Réalisation de la 0.3 (2026-11-20)

Mode automatique écrit sur la branche `mac-0.3`, version `0.3.0`, CI macOS verte.

- **Déclencheurs** : pression « élevée » de macOS (ou part libre sous le seuil rouge, 10 %) tenue deux relevés, ou + 10 points de pression en 30 s au-dessus de l'orange : fermeture de l'appli la plus sacrifiable. Pression « critique » tenue deux relevés : à défaut d'appli autorisée, le lanceur le plus inactif, avec préavis.
- **Candidates** : inactives depuis 15 min, au moins 500 Mo, applis qui savent « Quitter » (ou lanceurs), ni système ni RamWatch. Score : Go × minutes × 3 pour un lanceur.
- **Protections** : jeu (dossier `steamapps/common`, Epic, GOG, ou catégorie « games » du .app), premier plan, plein écran (fenêtre de la taille de l'écran, par Quartz), son (CoreAudio, macOS 14.2 et plus), liste « jamais », lanceurs pendant une partie. Pas de protection « document non enregistré » : « Quitter » laisse l'appli demander d'enregistrer, et une appli qui refuse n'est plus proposée jusqu'au redémarrage de RamWatch.
- **Avis** : fenêtres maison en haut à droite, sous la barre des menus (là où macOS montre ses notifications), sans prendre le focus. Mêmes textes que Windows, « mémoire engagée » remplacée par « pression mémoire ».
- **Aussi portés** : mode jeu (« Fermer avant de jouer » dans le menu), mode efficacité (arrière-plan de macOS pendant Jeu et Création), pilotes ComfyUI, Ollama et démons Java, anticipation (`apprentissage.json`, même format que Windows), apprentissage (proposition après trois fermetures à la main), Redémarrer depuis le menu.
- **Interrupteur** du mode automatique au pied du panneau et dans le menu (désactivé par défaut, comme Windows).

À valider à l'essai : la place des avis (haut à droite plutôt qu'en bas à droite comme Windows), le pied du panneau (dernière action, puis l'interrupteur).

## 10. Réalisation de la 0.4 (2026-11-20)

Grande fenêtre écrite sur la branche `mac-0.3`, version `0.4.0`, CI macOS verte, captures des sept pages dans les deux thèmes.

- **Fenêtre** 1000 × 660, menu latéral de 190 points : Accueil, Applis, Processeur, Bilan, Conseils, Journal, puis Réglages et À propos en bas. Ouverte par « Ouvrir RamWatch » dans le menu de l'icône, créée au premier usage seulement.
- **Accueil** : le hibou de la maquette Windows, œil gauche = mémoire libre, œil droit = pression mémoire (la jauge du panneau) ; une phrase explique la pression. Ce qui pèse, gains durables du jour (pas de gain temporaire : pas de dégonflage), dernières actions.
- **Applis** : tableau triable, actions Fermer, Redémarrer, Forcer, listes « jamais » et « sacrifiable », sans « Dégonfler ».
- **Processeur** : courbe des 10 dernières minutes, ce qui calcule, mode efficacité, applis emballées.
- **Bilan** : pression mémoire sur 24 heures, seuils à 100 moins les seuils « RAM » (85 et 90 %), pics nommés.
- **Conseils** : seulement ce qui se vérifie sur le Mac (`conseils.py`).
- **Journal** et **Réglages** (ouverture à la connexion, mode automatique, mode efficacité, thème, seuils, listes).

Écarts propres au Mac, à valider : icônes SF Symbols dans le menu, barre de titre transparente, « À propos » standard de macOS, avis en haut à droite.

## 11. Réalisation de la 0.5 (2026-11-21)

Piste choisie par Cédric pour se démarquer : RamWatch raconte ce qui s'est passé. Même travail sous Windows (0.10.0), même branche `recits`.

- **Bilan, « Ce qui s'est passé »** : trois derniers ralentissements des 24 h, le plus récent d'abord. Sur Mac, le niveau d'une mesure passée se lit sur la part libre (le niveau de pression de macOS n'est pas gardé dans l'historique). La courbe passe à 300 points et la page défile.
- **Conseils, « Assez de mémoire ? »** : `resume.csv` tenu au démarrage (avant la purge de l'historique) et à minuit. « Au prochain Mac, visez 32 Go » : la mémoire d'un Mac ne s'ajoute pas. Compte dans la pastille du menu seulement s'il recommande plus de mémoire.

## 12. Réalisation de la 0.6 (2026-11-22)

« Mettre de côté » et « Reprendre » (cahier § 5.11), même travail sous Windows (0.11.0), branche `de-cote`.

- `decote.py` (MiseDeCote) porte la fermeture et la relance ; `modejeu.py` ne fait plus que détecter le début et la fin d'une partie.
- Le compte du menu lit le contexte (son, premier plan, applis qui savent quitter) à l'ouverture du menu seulement.
- Fenêtres et documents : rouverts par la Reprise de macOS, sauf si le réglage « Fermer les fenêtres à la fermeture d'une app » est coché. Valeur à vérifier sur le Mac de Cédric.

## 13. Réalisation de la 0.9 (2026-12-15)
Pages « Démarrage » et « Disque », portées de Windows 0.14 et 0.15 (cahier § 5.14 et § 5.15, paragraphes « Mac 0.9.0 »). Maquettes `maquettes/mac-demarrage.html` et `mac-disque.html` validées par Cédric avec quatre adaptations : éléments d'ouverture montrés par ce qui naît dans la minute de la session, « Montrer dans le Finder » au lieu de « Désinstaller… », un seul disque et « Recommandations de macOS », parcours du dossier personnel seulement après la première ouverture de la page Disque.
- Moteurs purs : `suivi_demarrage`, `entrees_demarrage`, `applis_dormantes`, `veilleur_disque`, `menage_disque`. Toutes les commandes (launchctl, mdls, osascript, pip, npm, xcode-select, open) passent par un exécuteur injectable : les tests n'en lancent aucune.
- Fichiers : `demarrage.json` (mêmes champs que Windows, dates ISO) et `disque.csv` (identifiant « / » au lieu d'une lettre).
- Fils : le veilleur du disque tourne sur son fil, en arrière-plan de macOS (`setpriority(PRIO_DARWIN_THREAD, 0, PRIO_DARWIN_BG)`) ; les pages lisent en fond par `pages.EnFond`, seulement quand elles sont à l'écran.
- python3 et npm cherchés dans Homebrew, `/usr/local/bin`, python.org, pyenv, nvm ; `/usr/bin/python3` seulement si `xcode-select -p` réussit (sinon macOS ouvrirait l'installation des outils).
- Pas vérifié : tout ce qui touche le vrai Mac (rendu, launchctl, Spotlight, Finder, autorisations de macOS). Captures `fenetre-09-*.png` à la CI.

