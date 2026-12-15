# RamWatch : cahier des charges

Version visée pour le premier prototype : 0.1.0
Éditeur : Studio Icare & Dédale
Validé avec Cédric le 2026-11-07.

## 1. But

Surveiller la mémoire, prévenir avant la saturation et, en mode automatique, libérer de la mémoire en fermant ce qui compte le moins, sans jamais toucher un jeu en cours ni un travail non enregistré.

RamWatch ne prétend pas gérer la mémoire mieux que le système. Windows et macOS savent déjà compresser, paginer et récupérer le cache. Le vrai problème, ce sont les pics d'usage : un jeu ou un modèle d'IA qui prend 17 à 19 Go alors qu'une appli inactive en garde déjà 10. RamWatch arbitre entre les applis, ce que le système ne fait pas.

### Constat de départ (mesure du 6 au 7/11/2026, PC de 32 Go)
- Au repos, commit entre 57 et 60 % : situation saine.
- Deux pics : TheGreatCircle à 19 Go (commit 91 %), puis python, probablement ComfyUI avec Flux, à 17 Go (commit 98 %, 8 300 pages/s lues sur le disque).
- Claude occupe 10 Go en permanence, sans fuite (+240 Mo en 10 h).
- Outil de mesure : `outils/mesure-ram.ps1` (voir § 9).

## 2. Deux applis, une seule identité

| | Windows | Mac |
|---|---|---|
| Langage | C# 5, WinForms, compilé avec le `csc.exe` de .NET Framework 4 (présent sur tout Windows, aucun SDK requis) | Python, psutil, pystray, CustomTkinter |
| Dossier | `windows/` | `mac/` |
| Indicateur principal | commit en % de la limite | pression mémoire (normale, élevée, critique) et swap |
| Livraison | `RamWatch-Windows-Setup.exe` (Inno Setup) | `RamWatch-macOS.dmg` (PyInstaller) |
| Démarrage automatique | clé `HKCU\...\Run` (pas de droits administrateur) | LaunchAgent dans `~/Library/LaunchAgents` |

Les deux applis partagent le dépôt (GitHub privé `caine777-data`), l'icône, les textes, les seuils et ce cahier des charges. Builds par GitHub Actions, sur le modèle de PodAdmin.

Pourquoi C# sous Windows : environ 15 Mo de mémoire, contre 50 à 80 Mo pour Python. Pour un outil qui surveille la mémoire, la sobriété fait partie du produit.

## 3. Interface

### Au repos : icône près de l'horloge
- Une pastille pleine, de la couleur du niveau d'alerte, avec le pourcentage de mémoire engagée (commit) en blanc. Le chiffre ne montre que le commit, pour garder un seul sens.
- Choix du 2026-11-07 (variante B, planche `maquettes/icone-16px.png`) : à 100 % d'affichage, Windows réduit l'icône à 16 px. L'anneau d'origine ne laissait que 7 px aux chiffres, illisibles.
- La couleur prend le pire des deux signaux (décision du 2026-11-07) :
  - commit : vert sous 70 %, orange de 70 à 85 %, rouge au-delà ;
  - RAM disponible : orange sous 15 %, rouge sous 10 %.
  Un PC qui rame faute de RAM ne doit pas afficher un anneau vert.
- Infobulle : « Mémoire engagée 60 %, 12 Go disponibles ».
- Windows : `NotifyIcon` dont l'icône est redessinée à chaque relevé. Mac : icône de la barre de menus.

### Au clic : panneau compact (refonte 0.5.0, validée le 2026-11-07)
- En-tête : jauge en anneau animée (pourcentage de mémoire engagée), cause courte (« Tout va bien », « Le PC ralentit », « Risque de plantage »), et deux pastilles : RAM libre, RAM installée.
- Trois plus grosses applis : vraie icône de l'exe, nom, barre de taille, mémoire et inactivité. À droite, deux boutons-icônes avec infobulle : Dégonfler (deux flèches vers le centre) et Fermer (croix).
- Chaque clic a un retour immédiat sur la ligne :
  - Dégonfler : sablier, puis badge vert « −X Go de RAM rendus » pendant 3 s ;
  - Fermer : compte à rebours de 10 s, puis badge « Fermé », et la ligne s'efface ;
  - appli qui résiste : bouton « Forcer ».
- Pied : interrupteur du mode automatique, journal intégré (7 dernières actions, plus « Ouvrir le journal complet »), réglages.
- Les actions longues tournent en arrière-plan : le panneau ne fige jamais.

Version d'origine (0.1.0 à 0.4.1), remplacée :
- Mémoire engagée en grand, avec sa barre de couleur.
- Si l'anneau n'est pas vert, une ligne donne la cause : « RAM presque pleine : le PC ralentit » ou « Mémoire engagée élevée : risque de plantage ».
- Disponible, et la part de cache récupérable.
- Les trois plus gros processus, regroupés par nom, avec leur mémoire privée et leur temps d'inactivité.
- Boutons par processus : **Dégonfler** (Windows seulement) et **Fermer**.
- Accès à l'historique de la journée, au journal des actions, aux réglages et à « À propos » (même modèle que PodAdmin).
- Thème clair et sombre selon le système.

Maquettes validées : icône A et panneau C. La mini-jauge posée sur la barre des tâches (B) a été écartée parce qu'elle est trop fragile.

## 4. Les boutons

| Bouton | Effet | Limite |
|---|---|---|
| Dégonfler | `EmptyWorkingSet` : vide la mémoire de travail du processus | gain temporaire, l'appli se recharge quand on y revient. Absent sur Mac |
| Fermer | fermeture propre (`CloseMainWindow` / `WM_CLOSE`, sur Mac l'ordre « Quitter ») : l'appli peut demander d'enregistrer | si elle ne répond pas au bout de 10 s, proposer « Forcer la fermeture » |

Fermer (depuis la 0.5.4, retour de Cédric : « la plupart des applis ne se ferment pas ») :
- La demande de fermeture va à **toutes** les fenêtres visibles de l'appli, et plus seulement à sa fenêtre « principale ». Elle va aussi au cadre `ApplicationFrameWindow` des applis du Microsoft Store (Paramètres, Calculatrice), que RamWatch ne trouvait pas.
- Une appli encore vivante 3 s après la demande, mais **sans plus aucune fenêtre visible**, s'est cachée près de l'horloge (Telegram, Discord, Razer…). Elle n'affiche pas « Enregistrer ? », donc elle est fermée complètement. Une appli qui affiche une fenêtre n'est jamais forcée.

Le forçage se fait à la main. En mode automatique, il est réservé aux lanceurs et assistants qui n'ont pas de fenêtre (Steam ou Razer réduits près de l'horloge), après la question ou le préavis habituels : ils ne contiennent pas de document, donc on ne risque pas de perdre un travail (décision du 2026-11-07).

## 5. Mode automatique

### 5.1 Deux problèmes, deux déclencheurs
Les deux chiffres ne mesurent pas la même chose (constat du prototype, 2026-11-07) :
- **RAM disponible basse** : le PC rame, parce que Windows lit et écrit sur le disque. Dégonfler aide : les pages des applis inactives partent sur le disque et la place revient à l'appli active.
- **Commit élevé** : risque de plantage (« mémoire insuffisante »). Dégonfler n'y change rien, puisque les pages passent de la RAM au fichier d'échange sans quitter le total. Seule la fermeture fait baisser le commit.

| Signal (deux relevés de suite) | Action | Plateforme |
|---|---|---|
| RAM disponible < 15 % | baisser d'un cran la priorité mémoire des applis inactives depuis au moins 15 min (`SetProcessInformation`, `MEMORY_PRIORITY_BELOW_NORMAL`) | Windows |
| RAM disponible < 10 % | dégonfler les applis inactives depuis au moins 1 h, trois au plus par passe, de la plus grosse à la plus petite, jusqu'à repasser au-dessus de 15 % | Windows |

Correctif 0.8.1 (Cédric, 2026-11-13 : « j'ai l'impression que RamWatch fait ramer le PC »). Mesuré : RamWatch lui-même coûte 0,1 à 0,2 % d'un cœur. La latence venait de ses actions : priorité « basse » posée dès 70 % de mémoire engagée sur des applis inactives depuis 1 min (la priorité ne joue que sur la RAM physique, elle était inutile avec 57 % de RAM libre), et dégonflage d'applis rouvertes peu après, qui relisaient tout sur le disque. Les processus abaissés sont notés dans `priorites.txt` : un RamWatch arrêté de force les rétablit au démarrage suivant.
| commit ≥ 85 % | fermer proprement l'appli la plus sacrifiable (§ 5.3), après préavis (§ 5.4), puis remesurer | les deux |
| commit ≥ 95 % sans réponse | fermer le lanceur ou l'assistant le plus inactif (Steam, Epic, Razer, programme de mise à jour) | les deux |

Si les deux problèmes se produisent en même temps, on dégonfle d'abord (c'est immédiat), puis on ferme.
Les deux relevés consécutifs servent à ignorer les pics d'une seconde. Le relevé se fait toutes les 5 s.

Sur Mac, les deux premiers crans n'existent pas : macOS ne permet ni de baisser la priorité mémoire d'une autre appli ni de vider sa mémoire. Le seuil devient « pression élevée » (≈ 85 %) puis « pression critique » (≈ 95 %).

### 5.2 Protections absolues (jamais fermé, jamais dégonflé)
- **Jeu en cours**, si l'un de ces indices est présent :
  - `SHQueryUserNotificationState` renvoie `QUNS_RUNNING_D3D_FULL_SCREEN` ou `QUNS_BUSY` pour l'appli au premier plan ;
  - l'exe se trouve dans un dossier de jeux : `steamapps\common`, Epic Games, GOG Galaxy, `XboxGames` ou `WindowsApps` avec un `MicrosoftGame.config` ;
  - forte utilisation de la carte graphique par ce processus (compteurs « GPU Engine ») ;
  - sur Mac : l'appli est au premier plan en plein écran, ou elle se trouve sous `steamapps`.
- **Appli au premier plan**, quelle qu'elle soit.
- **Appli qui joue du son** (musique, vidéo, appel Teams ou Discord) : sessions audio actives.
- **Document non enregistré** : une `*` ou un « • » dans le titre de la fenêtre.
- Processus système, services, RamWatch lui-même.
- La liste « jamais » de l'utilisateur.
- Les lanceurs (Steam, Epic, etc.), mais seulement quand un jeu reconnu par son dossier d'installation tourne, car certains jeux s'arrêtent sans leur lanceur. Un simple plein écran (vidéo, navigateur) suspend les avis sans protéger les lanceurs.

### 5.2 bis Candidats (depuis la 0.5.3)
Retour de Cédric : le mode automatique l'assaillait de questions sur des services de 0,1 Go (Entra WAM, NVIDIA, Nahimic, OneDrive…). Une appli n'est donc proposée à la fermeture que si :
- elle occupe au moins **500 Mo** (200 Mo pour dégonfler, 100 Mo pour baisser la priorité) ;
- elle a une **fenêtre visible**, sauf un lanceur, qu'on peut forcer ;
- ce n'est pas un **composant de Windows** (exe dans le dossier Windows).

Après une question refusée, restée sans réponse ou annulée, RamWatch attend **5 minutes** avant d'en poser une autre. La priorité mémoire abaissée n'est notée au journal qu'une fois par appli et par session.

Sur le poste de Cédric (mesure du 2026-11-07), les applis proposables passent de 66 à 2.

### 5.3 Score de sacrifice
Chaque appli non protégée reçoit une note :

    score = mémoire privée (Go) × minutes d'inactivité × bonus de catégorie

Bonus de catégorie : ×3 pour un lanceur ou un assistant connu, ×1 pour une appli ordinaire. La note la plus haute est fermée en premier. On ferme une seule appli à la fois, puis on remesure.

« Inactif » veut dire : pas au premier plan, et processeur sous 1 % sur la période.

### 5.4 Préavis et consentement
1. **Première fois pour une appli** : notification avec trois boutons, « Fermer », « Toujours autoriser pour X » et « Jamais X ». La réponse range l'appli dans la liste « sacrifiable » ou dans la liste « jamais ».
2. **Appli déjà autorisée** : préavis de 10 s, « Fermeture de X dans 10 s », avec un bouton Annuler.
3. **Pendant un jeu**, les notifications sont bloquées par le système. Les applis autorisées sont alors fermées sans préavis, et un résumé s'affiche à la sortie du jeu.
4. **Sans réponse à une première demande** : rien n'est fermé, on reste au dégonflage, sauf au-delà de 95 % (voir § 5.1).

### 5.5 Mode jeu
- Il démarre quand un jeu est reconnu par son dossier d'installation (§ 5.2). Un simple plein écran ne suffit pas.
- Il ferme d'avance les applis de la liste « avant de jouer ». L'utilisateur la coche dans le clic droit sur l'icône, menu « Fermer avant de jouer ». La liste vaut consentement : le mode jeu marche même si le mode automatique est coupé.
- Il ne ferme jamais un lanceur ni une appli protégée (son, document non enregistré), et ne force jamais.
- À la sortie du jeu, il relance les applis qu'il a fermées, sauf celles déjà rouvertes.
- Depuis Windows 0.11.0 et Mac 0.6.0, fermer et rouvrir passent par « Mettre de côté » (§ 5.11) : la liste à rouvrir survit à RamWatch quitté pendant la partie.

### 5.6 Fonctions complémentaires
- **Anticipation** : si le commit monte de plus de 10 points en 30 s, RamWatch passe au cran suivant sans attendre le seuil.
- **Fuite** : un processus qui grossit de plus de 300 Mo sur 2 h, en montant à au moins 70 % des relevés (un relevé toutes les 5 min), donne lieu à un avis « Redémarrer » ou « Ignorer ». Même règle que `mesure-ram.ps1`. Le redémarrage ferme poliment, vérifie au bout de 10 s, puis relance. Une fuite ignorée n'est reproposée que 24 h plus tard. Cette surveillance marche même mode automatique coupé, puisqu'elle ne fait que proposer. Aucun avis en plein écran.
- **Apprentissage** : une appli fermée trois fois à la main depuis le panneau est proposée pour la liste « sacrifiable » (« Autoriser » ou « Non merci »). Un refus est définitif.
- **Journal** : chaque action est notée avec l'heure, l'appli, la mémoire libérée et la raison. Il est consultable dans le panneau et conservé 30 jours. Depuis la 0.5.6, une passe qui touche plusieurs applis tient en une ligne (« Dégonflé 6 applis : 1,1 Go rendus… »).

### 5.7 Applis pilotées (depuis la 0.6.0)
Certaines applis gardent en mémoire des données qu'elles savent rendre sans être fermées. RamWatch passe alors par leur propre API plutôt que de les dégonfler ou de les fermer.
- **ComfyUI** (choix de Cédric du 2026-11-12) : au repos, il garde ses modèles chargés (25 Go mesurés). Quand la mémoire est tendue et qu'aucune génération n'a eu lieu depuis le délai d'inactivité (15 min par défaut), RamWatch appelle `POST /free` (`unload_models` et `free_memory`) sur `127.0.0.1:8188`, ou `8000` pour ComfyUI Desktop. La prochaine génération recharge les modèles en quelques secondes.
- Une seule libération par période de repos : il faut une génération (ou des modèles rechargés) avant la suivante.
- Pendant une génération, ComfyUI est protégé comme un jeu. Il n'est jamais dégonflé, ce qui enverrait ses modèles dans le fichier d'échange.
- Le journal note la mémoire réellement rendue, mesurée 20 s après.
- **Ollama** (0.7.0) : modèles listés par `GET /api/ps` sur le port 11434, déchargés un par un par `POST /api/generate` avec `keep_alive` à 0 (mécanisme documenté par Ollama). Son activité se lit au processeur de ses processus.
- **Démons Gradle et Kotlin** (0.7.0) : reconnus à la classe principale de leur ligne de commande, jamais au seul nom « java ». Un démon au repos depuis le délai d'inactivité est arrêté sans question : il ne contient aucun travail, la compilation suivante en relance un.
- **Écartés** : LM Studio (rien pour le tester sur le poste), WSL (l'arrêter couperait Docker ou une session ouverte ; il relève d'un conseil de réglage, `autoMemoryReclaim`, piste 2), serveurs de langage des éditeurs (ils font partie de l'éditeur).
- Tous les pilotes suivent la même règle (`GestionPilotes`) : mémoire tendue, repos depuis le délai d'inactivité, taille minimale, une libération par période de repos pour les modèles, gain mesuré au journal.

### 5.8 Bilan honnête (depuis la 0.8.0, conception validée par Cédric le 2026-11-13)
- **Historique** (`historique.csv`, 7 jours) : une mesure par minute (mémoire engagée, RAM disponible, plus grosse appli) et chaque gain. Un gain est **durable** s'il ne revient pas seul (fermeture, redémarrage, pilote) ; le dégonflage est **temporaire** et n'est jamais additionné aux gains durables.
- **Fenêtre « Bilan de la journée »** (menu de l'icône, bouton du panneau) : trois chiffres (mémoire rendue durablement, pics au-dessus de 90 %, plus gros consommateur), courbe sur 24 h (mémoire engagée, RAM libre, seuils, gains, les trois plus hauts pics nommés), puis les conseils.
- **Conseils**, seulement s'ils sont vrais sur ce PC : ajouter de la RAM (90 % dépassés au moins 3 jours sur 7), fichier d'échange absent ou plus petit que la RAM, nettoyeur de mémoire en cours (Ashampoo, Mem Reduct, Wise…), appli lancée au démarrage de plus de 300 Mo inutilisée depuis 2 h, WSL sans `autoMemoryReclaim`. RamWatch explique, ne modifie rien.

### 5.9 Anticipation (depuis la 0.8.0, conception validée par Cédric le 2026-11-13)
- **Grosses tâches** : une appli qui atteint 6 Go dans les 10 min suivant son lancement, trois fois, est retenue (un lancement léger lui retire un point). À son lancement suivant, en mode automatique, RamWatch prépare la place : pilotes au repos libérés, puis applis inactives dégonflées jusqu'à la taille qu'elle prend d'habitude.
- **Profils** : « Jeu » (jeu en cours), « Création » (une appli pilotée ou une grosse tâche travaille ; on y reste 5 min après la dernière activité) et « Bureau ». En Création, la grosse tâche est protégée (le dégonflage anticipé dès le seuil orange a été retiré en 0.8.1 : il causait de la latence). Chaque changement de profil est noté au journal.
- **Taille habituelle** : moyenne lissée de chaque appli d'au moins 300 Mo (une mesure toutes les 5 min, demi-vie d'un jour). Après un jour d'observation, une appli au-delà du double plus 1 Go reçoit un avis « occupe plus que d'habitude » (Redémarrer ou Ignorer 24 h).
- Ce qui est appris est gardé dans `apprentissage.json` (enregistré toutes les 30 min et à l'arrêt).

### 5.10 Processeur (depuis la 0.9.0, les deux pistes validées par Cédric le 2026-11-14)
- **Mesure** : le processeur de chaque appli est compté par processus entre deux relevés (en cœurs occupés), et le total par `GetSystemTimes` à chaque relevé. La moyenne de chaque minute entre dans l'historique et sur la courbe du Bilan (trait pointillé).
- **Processus emballés** : une appli qui occupe au moins 0,9 cœur, sans interruption, pendant 10 min, sans être au premier plan, reçoit un avis « fait tourner le processeur » (Redémarrer ou Ignorer 24 h). Jamais un jeu, Windows, une appli pilotée, une grosse tâche connue ni une appli de la liste « jamais ». Surveillé même mode automatique coupé : on ne fait que proposer.
- **Mode efficacité** : en mode automatique, pendant les profils Jeu et Création, les applis inactives depuis 5 min, d'au moins 50 Mo, passent en mode efficacité de Windows (EcoQoS) et, si elles étaient en priorité normale, un cran en dessous. Jamais ce qui est protégé (§ 5.2), ni l'appli au premier plan, ni un lanceur, un jeu ou Windows. Une appli qui se réveille ou passe au premier plan reprend aussitôt sa vitesse ; tout est rendu à la fin du profil, quand le mode automatique est coupé ou quand RamWatch s'arrête. `efficacite.txt` (identifiant, date de création, priorité touchée) rétablit au démarrage ce qu'un RamWatch arrêté de force aurait laissé. Interrupteur « Mode efficacité » sur la page Processeur, actif par défaut.

### 5.11 Mettre de côté et Reprendre (Windows 0.11.0, Mac 0.6.0, validé par Cédric le 2026-11-22)
- **Liste** : celle du mode jeu, renommée « Applis à mettre de côté » (clé `AvantDeJouer` inchangée). Une seule liste, déjà consentie, sert au bouton et au mode jeu.
- **Menu de l'icône** : « Mettre de côté (4 applis) » ferme poliment les applis ouvertes de la liste. Tant que quelque chose est de côté, la ligne devient « Reprendre (4 applis) ». Pas de bouton dans le panneau.
- **Protections** : jamais une appli protégée (son, document non enregistré, premier plan), jamais un lanceur, jamais de force.
- **Mémoire** : `de-cote.json` (origine, puis nom, libellé, chemin, taille et arguments de chaque appli). On peut reprendre après avoir quitté RamWatch ou redémarré.
- **Partie** : le mode jeu met de côté au début et reprend à la fin. Si l'utilisateur avait mis de côté à la main, rien ne revient tant qu'il n'a pas cliqué sur « Reprendre ».
- **Documents** : sur Mac, la Reprise de macOS rouvre fenêtres et documents des applis qui la prévoient. Sous Windows, RamWatch relance avec la ligne de commande d'origine seulement si elle désigne un unique fichier existant (document ouvert par double-clic) ; jamais les options internes d'une appli.
- **Journal et récits** : « De côté » ou « Avant jeu » (une ligne par passe), « Relancé » par appli. Les récits du Bilan disent « vous avez mis de côté 4 applis ».

### 5.12 « Ce n'est pas la mémoire » (Windows 0.12.0, Mac 0.7.0, validé par Cédric le 2026-11-22)
- **Causes** : disque occupé à plus de 90 %, processeur bridé sous 80 % de sa vitesse permise ou saturé à plus de 90 %, carte graphique pleine à plus de 95 % et débordant de plus de 1 Go sur la mémoire ordinaire (Windows seulement : le Mac a une mémoire unifiée). Ordre de priorité : carte, disque, bridage, processeur.
- **Garde-fou** : mémoire en alerte, un disque saturé en est la conséquence (pagination). La cause n'est annoncée et racontée que mémoire au vert ; elle est notée dans l'historique dans tous les cas.
- **Mesure** : Windows, compteurs PDH nommés en anglais (disques, « % Performance Limit », mémoire de la carte par appli) ; bridage dit « chaleur » sur secteur, « économie d'énergie » sur batterie. Mac, temps d'occupation des disques (psutil) et état thermique de macOS (toujours « chaleur »). L'appli en cause : la plus active sur le disque, la plus gourmande en processeur ou en mémoire de carte.
- **Historique** : cinq colonnes en fin de ligne M (disque, vitesse permise, carte, cause, appli). Une minute retient la cause d'au moins la moitié de ses relevés.
- **Affichage** : récits du Bilan (« De 14 h à 14 h 20, la mémoire allait bien : le disque était saturé, surtout par Kaspersky. ») ; Accueil, après 2 min (« Ce n'est pas la mémoire : disque saturé (svchost). »). Aucune notification.
- **Carte graphique avant un jeu** (Windows) : au début d'une partie, ComfyUI et Ollama au repos qui tiennent au moins 500 Mo de la carte déchargent leurs modèles, sans attendre le délai d'inactivité, jamais pendant un calcul. Réglage « Libérer la carte graphique pour jouer », actif par défaut.

### 5.13 Animations du hibou (Windows 0.13.0, Mac 0.8.0, validées par Cédric le 2026-11-22)
- **Clignement** : toutes les 4 à 9 s au hasard, en 0,15 s, double une fois sur cinq. Jamais quand le hibou dort.
- **Remplissage** : à chaque arrivée sur l'Accueil, les deux jauges repartent de zéro et rejoignent leur valeur en ralentissant (environ 0,6 s).
- **Sursaut** : au passage au rouge, un tremblement amorti d'une demi-seconde, une seule fois par passage ; pas à l'ouverture en plein rouge.
- **Accessibilité** : si le système demande de réduire les animations (« Effets d'animation » de Windows, « Réduire les animations » de macOS), aucune de ces animations et les jauges prennent directement leur valeur.

### 5.14 Démarrage et applis dormantes (Windows 0.14.0, cadrage `CADRAGE_DISQUE_DEMARRAGE.md`, maquette validée par Cédric le 2026-12-14)
Page « Démarrage » de la grande fenêtre, entre Processeur et Bilan, marquée « nouveau » pendant la 0.14.
- **Dernier démarrage** : RamWatch, lancé avec la session, mesure le temps entre l'ouverture de session (lancement de l'Explorateur) et le premier moment où processeur < 15 % et disque < 20 % pendant 10 s. Plus de 10 min : « plus de 10 min ». Lancé plus de 3 min après la session : pas de mesure. Les 30 derniers dans `demarrage.json`, barres des 10 derniers.
- **Ce qui démarre** : clés Run de l'utilisateur et de la machine, dossiers Démarrage, tâches des applis du Store. Coût par entrée : mémoire et processeur moyen pendant les 2 premières minutes (sinon mémoire actuelle, processeur « au prochain démarrage »). Interrupteur seulement pour les entrées de l'utilisateur, par l'état « désactivé » de Windows (StartupApproved, comme le Gestionnaire des tâches) : réversible, rien n'est supprimé. Entrées de la machine et du Store : pastille qui ouvre Paramètres > Démarrage. Pilotes, sécurité, composants de Windows et RamWatch : « protégé ».
- **Gagné depuis** : à la coupure, la mémoire de l'entrée est notée ; après au moins un démarrage, la page affiche en or les Mo rendus et les secondes gagnées (moyenne des 10 démarrages d'avant contre ceux d'après, jamais négatif).
- **Applis dormantes** : installées depuis plus de 90 jours, pas ouvertes depuis 90 jours d'après le compteur de l'Explorateur (UserAssist) **et** d'après RamWatch lui-même, qui note chaque jour les dossiers des applis qui tournent. Rien n'est proposé avant 90 jours d'observation par RamWatch : le compteur de Windows ignore les applis ouvertes par un fichier ou par un lanceur. Jeux, bibliothèques, pilotes et éditeurs système exclus. « Désinstaller… » ouvre les Paramètres et dit quoi y chercher.
- **Mac 0.9.0** (maquette `maquettes/mac-demarrage.html` validée par Cédric le 2026-12-15) : ouverture de session = naissance du Finder. Interrupteur seulement pour les agents de l'utilisateur (`~/Library/LaunchAgents`), par `launchctl disable` / `enable` : réversible, le fichier n'est pas touché. macOS ne laisse pas lire ses éléments d'ouverture : RamWatch montre les applis nées dans la minute qui suit la session, et comme pour les agents installés pour tous, la pastille « Réglages » ouvre Réglages Système > Général > Ouverture. Dernière ouverture lue par Spotlight ; « Montrer dans le Finder » sélectionne l'appli, que l'utilisateur glisse lui-même dans la corbeille.


### 5.15 Veilleur du disque (Windows 0.15.0, cadrage `CADRAGE_DISQUE_DEMARRAGE.md`, maquette validée par Cédric le 2026-12-15)
Page « Disque » de la grande fenêtre, entre Démarrage et Bilan, marquée « nouveau » pendant la 0.15.
- **Vos disques** : disques internes seulement. Place occupée en barre, place libre, courbe des 30 derniers jours (relevé chaque heure dans `disque.csv`, courbe affichée après 24 h de relevés). Alerte seulement sous 10 % ou 20 Go libres (le plus petit des deux) : barre et chiffre en ambre. « Plein dans environ N jours à ce rythme » seulement si la baisse est régulière : au moins 24 relevés couvrant 7 des 14 derniers jours, pente négative, R² ≥ 0,7, et N ≤ 90.
- **Ce qui a grossi** : une fois par jour, au moins 10 min après le lancement, RamWatch mesure les dossiers du profil jusqu'à 3 niveaux, en mode arrière-plan de Windows, en pause si le processeur dépasse 50 % ou si un jeu tourne, abandon après 20 min de travail. Les jonctions ne sont pas suivies, les fichiers restés dans le nuage pas comptés. Un parcours inachevé n'est jamais enregistré. La page compare le dernier parcours à celui d'environ 7 jours plus tôt et montre jusqu'à 5 dossiers qui ont pris au moins 500 Mo, le sous-dossier responsable plutôt que son parent. Avant la première comparaison, la page dit quand elle viendra.
- **Ce qui peut partir sans risque** : chaque catégorie avec son moyen de ménage. RamWatch ne supprime lui-même que la corbeille et les fichiers temporaires de plus de 7 jours, après une confirmation sur la ligne même (« Confirmer » / « Annuler »), en laissant les fichiers encore ouverts. Caches de pip et de npm : vidés par pip et npm. Anciennes mises à jour de Windows : Paramètres > Stockage. Téléchargements de plus de 90 jours : ouvrir le dossier, rien n'est touché. Mesure des catégories en arrière-plan, seulement quand la page est regardée, au plus toutes les 10 min. La place récupérée est mesurée avant et après, notée dans le journal et cumulée « ce mois-ci » en or.
- **Accueil** : un disque sous le seuil ajoute une pastille ambre « C: presque plein · 18 Go libres » à côté du profil ; un clic mène à la page Disque.
- **Mac 0.9.0** (maquette `maquettes/mac-disque.html` validée par Cédric le 2026-12-15) : le volume de démarrage seulement, place libre comptée comme le Finder. Le parcours du dossier personnel attend la première ouverture de la page Disque (macOS demande alors l'accès à Bureau, Documents, Téléchargements) et ne passe jamais par les dossiers protégés (conteneurs des autres applis, Mail, Messages, Safari, Corbeille) ; fichiers restés dans iCloud non comptés. Catégories : corbeille (vidée par le Finder après confirmation sur la ligne ; illisible sans accès complet au disque, sa taille est « à voir » et le gain se mesure sur la place libre), caches de pip et de npm (par leurs outils, cherchés hors du PATH du Finder), Recommandations de macOS (Réglages > Stockage), téléchargements de plus de 90 jours (montrés dans le Finder). Pas de catégorie « temporaires ».

## 6. Réglages

- Mode automatique : activé ou désactivé (désactivé à la première installation).
- Seuils (70, 85, 95 %) et durée d'inactivité (15 min).
- Listes : « jamais », « sacrifiable », « avant de jouer ».
- Lancer au démarrage (coché par défaut dans l'installeur).
- Stockage : `%APPDATA%\RamWatch\reglages.json` sous Windows, `~/Library/Application Support/RamWatch/` sous Mac.

### Fenêtre Réglages (maquette validée le 2026-11-07)
- Général : lancement au démarrage (clé `Run` de HKCU), mode automatique.
- Seuils en trois colonnes (orange, rouge, critique) : mémoire engagée, RAM disponible, inactivité, plus « Rétablir les valeurs conseillées ». L'ordre orange, rouge, critique est toujours corrigé automatiquement.
- Listes « jamais », « fermer sans demander » et « avant de jouer » en puces (✕ pour retirer, « + Ajouter » propose les applis ouvertes).
- Chaque changement s'enregistre aussitôt.

### À propos (même structure que PodAdmin)
Logo Icare & Dédale (clair ou sombre), nom, version, description, éditeur, site icareetdedale.fr, courriel icareetdedale.studio@gmail.com, « © 2026 Icare & Dédale, tous droits réservés ».

### Installation
- Installeur Inno Setup, sans droits administrateur, dans `%LOCALAPPDATA%\Programs\RamWatch`.
- Case « Lancer RamWatch à l'ouverture de session » cochée par défaut.
- L'installeur demande de fermer RamWatch avant une mise à jour. Le désinstalleur l'arrête et retire la clé de démarrage, mais garde les réglages et le journal.
- Au premier lancement, RamWatch sort son icône du menu « ^ » (`IsPromoted`), une seule fois par emplacement d'exe.

## 7. Icône

**Le hibou veilleur** (choisi le 2026-11-07) : « Watch », c'est veiller. Corps de barrette verte, deux pattes à serres dorées, un œil en jauge orange, sur fond bleu nuit (couleurs du studio). Une version simplifiée sans pattes ni jauge sert de 16 à 24 px.
- Sources : `windows/assets/ramwatch.svg` et `ramwatch-petit.svg`.
- `generer-icone.ps1` en tire `ramwatch.ico` (16 à 256 px) et `ramwatch-256.png`.
- Le `.icns` du Mac viendra à l'étape 5, à partir des mêmes SVG.
- L'icône de la zone de notification reste la pastille chiffrée (§ 3).

## 8. Ordre de réalisation

1. Prototype Windows : icône dynamique, panneau, boutons Dégonfler et Fermer. Fait (0.1.0).
2. Mode automatique Windows : échelle, protections, score, préavis, journal. Fait (0.2.x).
3. Mode jeu, anticipation, fuite, apprentissage. Fait (0.3.0).
4. Installeur Inno Setup avec démarrage automatique, icône, « À propos ». Fait (0.4.x), puis refonte visuelle (0.5.x).
5. Version Mac en Python.
6. GitHub Actions : Windows fait (release v0.5.2), Mac à ajouter avec l'étape 5.
7. Gratuit + Pro (§ 11) : licence et essai dans l'appli, empaquetage MSIX pour le Microsoft Store, page du site, politique de confidentialité.

Chaque étape est testée par Cédric avant la suivante.

## 9. Outil de mesure

`outils/mesure-ram.ps1` (Windows PowerShell 5.1) :
- mesure : `powershell.exe -ExecutionPolicy Bypass -File outils\mesure-ram.ps1` ;
- rapport : ajouter `-Rapport`.

Relevés dans `outils/releves/`. Il sert de référence pour vérifier que RamWatch lit les mêmes valeurs.

## 10. Références (conception)

- Mem Reduct : nettoyage automatique au-delà de 90 %, sans arbitrage entre les applis.
- Process Lasso : priorités par règles (ProBalance, SmartTrim), puissant mais austère.
- Stats (Mac, libre) : affiche la pression mémoire et les gros processus, sans agir.
- Microsoft Learn : `SHQueryUserNotificationState` / `QUERY_USER_NOTIFICATION_STATE`, `SetProcessInformation` (`ProcessMemoryPriority`, EcoQoS).

## 11. Commercialisation : gratuit + Pro (décidé le 2026-11-07)

### Positionnement
Les outils de « nettoyage de RAM » sont gratuits (Mem Reduct, Stats sur Mac). La valeur de RamWatch est ailleurs : il arbitre entre les applis et protège ce qui compte. La cible : les joueurs et les créateurs qui font tourner de l'IA en local (cas réel de Cédric : un jeu à 19 Go, ComfyUI à 17 Go, 98 % de mémoire engagée).

### Découpage
| Gratuit | Pro (achat unique) |
|---|---|
| Pastille près de l'horloge, panneau, jauge | Mode automatique (dégonfler, fermer avec préavis) |
| Dégonfler et Fermer à la main, Forcer | Mode jeu (fermer avant de jouer, relancer après) |
| Alertes de couleur, cause en clair | Détection des fuites et redémarrage proposé |
| Journal, réglages des seuils | Anticipation et apprentissage |

- Prix proposé : 5 à 7 €, payé une fois. Pas d'abonnement : l'appli tourne en local et ne coûte rien en serveur. Prix exact à fixer par Cédric.
- Essai complet du Pro pendant 14 jours à la première installation, pour que l'utilisateur le voie agir.
- Découpage fixé dès la sortie : retirer plus tard une fonction gratuite provoque des avis négatifs.

#### Fonctions ajoutées depuis (répartition validée par Cédric le 2026-12-14)
Règle : voir est gratuit, agir (seul ou en un clic) est Pro ; ce qui distingue RamWatch des nettoyeurs gratuits reste gratuit, pour que la version gratuite donne envie.

| Fonction | Gratuit | Pro |
|---|---|---|
| Grande fenêtre, hibou, animations, thème clair | tout | |
| Bilan du jour et récits « Ce qui s'est passé » | tout | |
| « Ce n'est pas la mémoire » (disque, bridage, carte graphique) | tout | |
| Conseils, dont « Assez de mémoire ? » | tout | |
| Processeur | courbe, ce qui calcule, applis emballées | mode efficacité |
| Mettre de côté / Reprendre | | tout |
| Applis pilotées (ComfyUI, Ollama, démons Java) | les voir dans la liste | libérer leur mémoire, à la main ou en automatique |
| Démarrage | temps de démarrage, ce qui démarre, applis dormantes, bouton « Désinstaller… » (il ouvre les Paramètres de Windows) | interrupteurs du démarrage, bilan « gagné depuis » |
| Disque | jauges, alerte, ce qui grossit | vider les caches en un clic |
| Historique au-delà de 24 heures (pas encore écrit) | | candidat Pro ; le Bilan du jour reste gratuit |

**En attendant la licence (étape B)** : tout reste disponible pour tous, sans verrou ni mention « Pro » dans l'appli (décision de Cédric, 2026-12-14). Le découpage ci-dessus ne s'appliquera qu'avec la licence.

### Distribution
- **Microsoft Store, canal principal.**
  - Inscription gratuite pour les particuliers (depuis 2025), applis WinForms acceptées.
  - Le Store signe l'appli empaquetée en MSIX : pas d'alerte SmartScreen.
  - Empaquetage MSIX requis : soumettre l'installeur EXE demanderait de le signer soi-même.
  - Paiement : pour une appli hors jeux, le Store autorise son propre système de paiement en gardant 100 %. Avec le paiement Microsoft, une commission d'environ 15 % est annoncée, chiffre à vérifier sur la page officielle.
- **Site icareetdedale.fr** : page RamWatch, lien vers le Store, achat de la clé Pro par Lemon Squeezy.
  - Lemon Squeezy est vendeur en titre : il gère la TVA européenne.
  - Frais d'environ 5 % + 0,50 $.
  - Son API de clés de licence (activation, désactivation) se branche sur l'appli.
- **Téléchargement direct de l'installeur** (release GitHub) : réservé aux tests. Un exe non signé déclenche l'alerte « Windows a protégé votre ordinateur ». La signature Azure n'est pas ouverte aux particuliers en France (vérifié le 2026-11-07), et un certificat classique coûte plusieurs centaines d'euros par an.
- **Mac** : d'abord une version gratuite. Le Mac App Store interdit de fermer d'autres applis, et la distribution directe demande le compte Apple à 99 $ par an.
- **Visibilité gratuite** : winget, AlternativeTo, Reddit (r/Windows11, r/pcgaming, en mettant en avant le mode jeu).

### Préalables avant toute vente
- Micro-entreprise Icare & Dédale créée, et accord de la DRH pour le cumul d'activité. La version gratuite peut sortir avant.
- Politique de confidentialité : RamWatch ne collecte rien et ne se connecte qu'à la vérification de la clé, ce qui est un argument.
- Logiciel fermé : le dépôt reste privé.
- Rien de public (Store, site, réseaux) sans le feu vert de Cédric.

### Travaux techniques à prévoir
1. Licence dans l'appli :
   - état Gratuit, Essai ou Pro ;
   - compte à rebours de l'essai ;
   - saisie de la clé dans Réglages ;
   - vérification par l'API Lemon Squeezy, avec mise en cache locale pour marcher hors ligne ;
   - fonctions Pro grisées avec un lien « Passer à Pro ».
2. Empaquetage MSIX : identité Store, icônes aux tailles demandées, lancement au démarrage par la tâche `StartupTask` du paquet au lieu de la clé `Run`.
3. Page du site et politique de confidentialité, dans le dépôt IcareEtDedale.
4. Workflow GitHub Actions qui produit aussi le paquet MSIX.