# RamWatch : disque et démarrage (cadrage)

Rédigé le 2026-12-14, à valider par Cédric avant toute ligne de code. Deux pistes nouvelles, hors mémoire vive, qui gardent la ligne de RamWatch : **dire la vérité, mesurer avant d'agir, ne rien faire sans accord**.

## 1. Principe commun : un ménage honnête

- RamWatch ne propose que ce qui se mesure (des Go, des secondes, des Mo de mémoire), et affiche le gain **avant** d'agir puis le gain **constaté** après.
- Il passe par les outils officiels (Paramètres de Windows, commande de nettoyage de l'outil concerné), jamais par le registre ni par des fichiers système qu'il supprimerait lui-même.
- Il le dit dans l'appli, une fois, dans les Conseils : « RamWatch ne nettoie pas le registre : aucun gain mesurable, et des risques. »
- Rien d'automatique : ces deux pistes ne font que des propositions. Le mode automatique reste réservé à la mémoire.

Écartés (et pourquoi, pour ne pas y revenir) : nettoyage du registre (aucun gain, risque de casse), défragmentation (inutile sur SSD), vidage du Prefetch (ralentit les lancements), caches des navigateurs (pages plus lentes, reconnexions), désactivation de services Windows (mises à jour, impression, réseau).

## 2. Piste A : le veilleur du disque

### Ce que voit l'utilisateur
- **Pastille ou ligne d'alerte** quand un disque passe sous **10 % libre ou 20 Go** (le plus contraignant des deux) : « Le disque C: sera plein dans environ 9 jours à ce rythme. »
- **Page « Disque »** dans la grande fenêtre :
  - jauge par disque (libre, utilisé), courbe sur 30 jours ;
  - « Ce qui a grossi cette semaine » : les 5 dossiers dont la taille a le plus augmenté, avec + x Go ;
  - « Ce qui peut partir sans risque » : catégories connues, chacune avec son poids, son explication en une phrase et un bouton.

### Catégories connues (première liste)
| Catégorie | Où | Action proposée |
|---|---|---|
| Corbeille | toutes les corbeilles | Vider (après confirmation) |
| Fichiers temporaires | `%TEMP%`, fichiers de plus de 7 jours | Supprimer ceux qui ne sont pas verrouillés |
| Anciennes mises à jour de Windows, fichiers d'installation | magasin de composants | Ouvrir « Nettoyage recommandé » des Paramètres (droits d'administrateur gérés par Windows) |
| Cache pip | `%LocalAppData%\pip\cache` | `python -m pip cache purge` |
| Cache npm | `%LocalAppData%\npm-cache` | `npm cache clean --force` |
| Modèles ComfyUI | dossier `models` de ComfyUI | **Ouvrir le dossier** seulement (un modèle n'est pas un cache) |
| Docker | disque virtuel de Docker Desktop | Expliquer, ouvrir Docker (le compactage demande Docker lui-même) |
| Téléchargements | dossier Téléchargements, fichiers de plus de 90 jours | **Ouvrir le dossier** trié par taille, rien de supprimé |

Règle : RamWatch ne supprime lui-même que la corbeille et les temporaires anciens. Tout le reste passe par l'outil concerné ou par l'utilisateur.

### Comment le mesurer sans ralentir le PC
- Espace libre de chaque disque : à chaque relevé (coût nul).
- Taille des dossiers : un parcours par jour, en mode efficacité (EcoQoS, priorité basse), limité aux dossiers suivis et à deux niveaux de profondeur sous le profil, interrompu si le PC est occupé (jeu, processeur > 50 %). Résultat dans `disque.csv` (date, dossier, octets), même esprit que `historique.csv`.
- « Plein dans N jours » : pente sur 14 jours, affichée seulement si elle est stable.

### Mac
Même page et mêmes règles. Catégories : corbeille, caches pip et npm, `~/Library/Caches` (ouvrir seulement), Téléchargements, instantanés Time Machine locaux (expliquer). Mesure identique (Python, `os.scandir`, priorité basse).

## 3. Piste B : démarrage et applis dormantes

### Ce que voit l'utilisateur
- **Page « Démarrage »** dans la grande fenêtre :
  - « Votre dernier démarrage » : temps entre l'ouverture de session et le moment où le PC devient calme (mesuré par RamWatch lui-même, voir plus bas), avec la courbe des 10 derniers démarrages ;
  - « Ce qui démarre avec Windows » : chaque appli, sa mémoire mesurée, son processeur pendant les 2 premières minutes, et un interrupteur « au démarrage » ;
  - « Applis installées que vous n'ouvrez plus » : jamais ouvertes depuis 90 jours, avec leur poids sur le disque et un bouton « Désinstaller… ».
- Après un changement : au démarrage suivant, « Démarrage plus rapide de 14 s, 600 Mo de mémoire gagnés depuis que Razer ne démarre plus. »

### Mesures
- **Temps de démarrage** : RamWatch démarre avec la session. Il note l'heure d'ouverture de session (Windows la fournit) et le premier instant où le processeur reste sous 15 % et le disque sous 20 % pendant 10 s. Sans droits d'administrateur, sans journal système. Honnête : c'est « le temps jusqu'à un PC utilisable », pas le démarrage complet du BIOS.
- **Coût d'une appli au démarrage** : mémoire privée et processeur des processus lancés par cette entrée, relevés pendant les 2 premières minutes.
- **Dernière ouverture d'une appli** : compteur d'usage que Windows tient pour l'Explorateur (UserAssist, lecture seule du registre de l'utilisateur), recoupé avec les relevés de RamWatch lui-même (`historique.csv`). Une appli vue par RamWatch dans les 90 derniers jours n'est jamais « dormante ».

### Actions
- **Désactiver au démarrage** : comme le Gestionnaire des tâches (marque « désactivé » de Windows, réversible, même interrupteur visible dans les Paramètres). Entrées de l'utilisateur seulement ; les entrées installées pour tous les utilisateurs demandent les droits d'administrateur et sont seulement signalées.
- **Désinstaller** : ouvre la page de l'appli dans « Applications installées » des Paramètres. RamWatch ne lance jamais un désinstalleur lui-même.
- Jamais proposé : pilotes, antivirus (Kaspersky), composants de Windows, ni RamWatch.

### Mac
- Ouverture à la connexion : `~/Library/LaunchAgents` lisible ; les « Éléments d'ouverture » des Réglages ne le sont pas de l'extérieur, donc **bouton qui ouvre Réglages > Général > Ouverture** plutôt qu'un interrupteur.
- Applis dormantes : date de dernière ouverture tenue par Spotlight (`kMDItemLastUsedDate`), fiable ; « Désinstaller » = « Placer dans la corbeille » après confirmation, ou ouvrir le Finder.
- Temps de démarrage : même mesure que Windows.

## 4. Gratuit ou Pro (cahier § 11)
Proposé : **voir** est gratuit (jauges, alertes, ce qui grossit, ce qui démarre, applis dormantes), **agir en un clic** est Pro (vider les caches, interrupteurs du démarrage, bilan « gagné depuis »). Comme pour la mémoire : l'information gratuite donne confiance, l'action fait gagner du temps.

## 5. Découpage proposé
1. **B d'abord** (Windows 0.14.0, Mac 0.9.0) : plus court, gain visible au démarrage suivant, s'appuie sur des mesures déjà en place.
2. **A ensuite** (Windows 0.15.0, Mac 0.10.0) : demande le parcours quotidien et son nouveau fichier.

Chaque étape : tests des règles (catégories, seuils, pente, entrées protégées), CI verte des deux côtés, essai de Cédric, puis fusion et tags sur son feu vert.

## 6. Risques
- **Kaspersky** : lire UserAssist ou toucher aux entrées de démarrage peut déclencher ses fenêtres (déjà vu sur l'exe de test). À essayer tôt sur le PC de Cédric.
- **Parcours du disque** : un dossier énorme (modèles ComfyUI, `node_modules` par milliers) peut durer ; parcours interruptible, borné en temps, repris le lendemain.
- **Dormantes à tort** : une appli lancée hors de l'Explorateur (tâche planifiée, autre lanceur) peut paraître inutilisée ; d'où le recoupement avec les relevés de RamWatch et le seul bouton « Désinstaller… » qui ouvre les Paramètres.

## 7. Décisions de Cédric (2026-12-14)
1. **Ordre : B puis A.** Démarrage et applis dormantes d'abord (Windows 0.14.0, Mac 0.9.0), veilleur du disque ensuite.
2. **Deux pages** « Démarrage » et « Disque » dans le menu latéral de la grande fenêtre.
3. **Seuil du disque : 10 % libre ou 20 Go**, le plus contraignant des deux.
4. **Voir gratuit, agir Pro.**

Maquette de la page « Démarrage » validée par Cédric le 2026-12-14 (`maquettes/demarrage.html`) ; code Windows 0.14.0 écrit, cahier § 5.14. Écart avec la maquette : « aucune ouverture relevée » au lieu de « jamais depuis l'installation », et aucune appli dormante proposée avant 90 jours d'observation par RamWatch.
