# AGENTS.md : RamWatch

Fiche de reprise pour tout agent (Claude, Gemini, Antigravity) qui reprend le projet.
La référence fonctionnelle est `CAHIER_DES_CHARGES.md` : la lire avant de coder.

## Rôles
- Claude (Opus) : architecte, conception, relecture. Toute décision de visuel ou d'ergonomie est soumise à Cédric avant d'être appliquée.
- Exécutants (Sonnet, Gemini) : tâches vérifiables décrites ici, sans changer les choix du cahier des charges.

## Structure
```
RamWatch/
  CAHIER_DES_CHARGES.md   spécification validée le 2026-11-07
  AGENTS.md               cette fiche
  outils/mesure-ram.ps1   mesure sur une journée + rapport (PowerShell 5.1)
  outils/releves/         relevés CSV du 6 au 7/11/2026
  windows/                appli C# (à créer)
  mac/                    appli Python (PyObjC), voir mac/LISEZMOI.md et mac/CADRAGE.md
```

## Dépôt
- GitHub privé `caine777-data/RamWatch` (branche `main`), créé le 2026-11-07.
- Workflow `.github/workflows/windows.yml` : il construit l'exe et l'installeur à chaque envoi et les dépose dans les artefacts. Un tag `vX.Y.Z`, qui doit être égal à `VERSION` dans `Programme.cs`, publie la release avec l'installeur.
- Premier run (commit 5de2b1e) réussi. Avertissement sans conséquence : `checkout@v4` et `upload-artifact@v4` tournent sous Node 20, qui est déprécié. Il faudra passer à leurs versions suivantes quand elles seront confirmées.
- Workflow `.github/workflows/mac.yml` (runner `macos-latest`, puce Apple) : tests pytest, `RamWatch.app` et `RamWatch-macOS.dmg`, captures du panneau, le tout dans les artefacts. Il tourne sur `main` et les branches `mac-*` quand `mac/` change. Un tag `mac-vX.Y.Z`, égal à `VERSION` de `mac/ramwatch/__init__.py`, publie une préversion avec le .dmg. Ne jamais poser un tag `v*` pour le Mac : il lancerait la release Windows.
- Exclus du dépôt : `windows/build/` et `outils/releves/` (applis du poste de Cédric).

## Règles techniques
- Windows : C# 5 seulement (`csc.exe` de .NET Framework 4, `%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe`). Pas de `$"..."`, de `?.` ni de `=>` sur les membres. Les fichiers `.cs` en UTF-8 avec BOM. Appeler `SetProcessDPIAware` au démarrage.
- Les scripts `.ps1` livrés visent Windows PowerShell 5.1 et sont en UTF-8 avec BOM.
- Mac : Python 3.12, toujours `python -m pip install`. PyObjC seul pour l'interface (pas de pystray ni CustomTkinter, cadrage § 7). Les règles et fichiers (`horloge`, `seuils`, `format`, `niveaux`, `groupes`, `detecteurs`, `fermetures`, `journal`, `historique`, `reglages`, `demarrage`) n'importent ni AppKit ni ctypes : ils se testent sous Windows. Dans une sous-classe de `NSObject` ou `NSView`, toute méthode Python qui n'est pas un sélecteur Objective-C porte `@objc.python_method`, sinon PyObjC refuse la classe. Constantes d'AppKit plutôt que des nombres (`NSTextAlignmentCenter` vaut 1 sur puce Apple, 2 sur Intel).
- Commentaires en français, qui expliquent le pourquoi.
- Le mode automatique ne tue jamais un processus de force et ne touche jamais une appli protégée (cahier § 5.2).
- Numéro de version dans une constante, affiché dans « À propos ». Correctif : dernier chiffre. Fonctionnalité : chiffre du milieu.
- Rien de public (dépôt public, Store) sans le feu vert de Cédric.

## Windows : compiler et lancer
- `windows\construire.cmd` produit `windows\build\RamWatch.exe` (aucune dépendance).
- `RamWatch.exe --panneau` ouvre le panneau dès le lancement (sert aux captures de vérification).
- Sources :
  - `Programme.cs` : point d'entrée, icône, minuterie, menu ;
  - `Memoire.cs` : relevés, niveaux et cause ;
  - `Seuils.cs` : tous les seuils ;
  - `Actions.cs` : Dégonfler, Fermer, Forcer, priorité mémoire ;
  - `Arbitre.cs` : mode automatique ;
  - `Protections.cs` et `Audio.cs` : jeu, son, document non enregistré ;
  - `Avis.cs` : question et préavis ;
  - `ModeJeu.cs` : fermer avant de jouer, relancer après ;
  - `DetecteurFuites.cs` : croissance sur 2 h ;
  - `Pilotes.cs`, `PiloteComfyUI.cs`, `PiloteOllama.cs`, `PiloteDemons.cs` : applis pilotées (§ 5.7) ;
  - `Historique.cs`, `Conseils.cs`, `PageBilan.cs` : bilan honnête (§ 5.8) ;
  - `Anticipation.cs` : grosses tâches, profils, taille habituelle (§ 5.9) ;
  - `Panneau.cs`, `FenetreVolante.cs` (base commune du dessin), `Reglages.cs`, `Journal.cs`, `Format.cs`, `IconeAnneau.cs` (pastille), `Theme.cs`, `Natif.cs`.
- Données : `%APPDATA%\RamWatch\reglages.json` et `journal.txt`.

## Tests
- `windows\tester.cmd` compile `src\*.cs` + `tests\*.cs` en `build\RamWatch.Tests.exe` (même csc, `/main:RamWatch.Tests.Lanceur`) et le lance. Code de sortie 0 si tout passe. La CI le lance avant de construire.
- Lanceur maison (`tests\Cadre.cs`), pas de framework : toute classe `*Tests` du namespace `RamWatch.Tests`, chaque méthode publique statique sans paramètre est un test.
- Le temps est simulé : le code lit l'heure par `Horloge.Maintenant()` (jamais `DateTime.Now` dans ce qui est testé), les tests l'avancent avec `HorlogeTest.Avancer…`. Le premier plan et les appels Windows du mode efficacité sont des délégués passés au constructeur (`DetecteurEmballes`, `ModeEfficacite`).
- Les tests écrivent dans un dossier temporaire (`RAMWATCH_DOSSIER`, lu par `Reglages.Dossier`), vérifié avant le premier test : jamais dans le vrai journal. Groupes fictifs : `Fictif.Groupe(nom, mo, coeurs, inactifMin)`, pids à partir de 900000.
- Pour vérifier qu'un nouveau test sait échouer : fausser la règle visée, relancer, rétablir.
- Vérification sans clic : charger l'exe par réflexion depuis PowerShell 5.1 lancé en `-STA` (types internes, `BindingFlags NonPublic`). On peut fabriquer un `EtatMemoire` simulé (champs publics) et appeler `Arbitre.Evaluer` deux fois. Pour capturer un panneau non affiché, appeler `OnPaint` sur un `Bitmap`. Un avis affiché se capture avec `PrintWindow`. L'appli de test ne doit pas être au premier plan, sinon elle est protégée. Utiliser la Table des caractères (`charmap`), jamais le Bloc-notes, qui s'ouvre en onglet dans la fenêtre de l'utilisateur.

## Mac : tester et construire
- `cd mac`, `python -m pip install -r requirements-dev.txt`, `python -m pytest` (sous Windows : 47 tests, 8 sautés car propres à macOS). Lint : `python -m ruff check --isolated --line-length 130 --select E,F,W,B,UP ramwatch tests lancer.py`.
- Sur Mac : `python -m ramwatch` lance l'appli, `--verifier` fait un relevé et quitte, `--panneau` ouvre le panneau au lancement ; `bash construire.sh` produit `dist/RamWatch-macOS.dmg`.
- Les tests écrivent dans un dossier temporaire (`RAMWATCH_DOSSIER`, `RAMWATCH_AGENTS`), vérifié par `tests/conftest.py`. `RAMWATCH_CAPTURES` reçoit les PNG du panneau et de l'icône.

## État
- 2026-11-21 : Windows 0.10.0 et Mac 0.5.0, branche `recits` (worktree `Downloads\RamWatch-recits`), piste choisie par Cédric pour se démarquer : RamWatch raconte ses ralentissements.
  - Page Bilan, carte « Ce qui s'est passé » : chaque passage à l'orange ou au rouge d'au moins 2 min (alertes à moins de 10 min fusionnées) raconté en 2-3 phrases tirées de l'historique et du journal (quand, jusqu'où, appli la plus lourde et sa croissance, ce que RamWatch ou l'utilisateur a fait, ou pourquoi rien). `Recits.cs` / `recits.py`.
  - Page Conseils, carte « Assez de mémoire ? » : `resume.csv` (une ligne par jour terminé, 90 jours), avis après 7 jours sur 30 jours au plus. Ne compte que le rouge (choix de Cédric). Besoin = centile 95 de la mémoire demandée (Windows : engagée ; Mac : RAM occupée + swap), + 20 %, arrondi aux tailles du commerce. Remplace l'ancien conseil « Ajouter de la RAM / Prévoir plus de mémoire ». `Resume.cs` / `resume.py`.
  - Windows porté par un sous-agent Sonnet, relu : 50 tests verts, CI Windows verte (2959b8c) ; Mac : 145 tests, CI macOS verte avec captures `fenetre-bilan-bas-*.png`. Windows lit la RAM installée en direct (la colonne « limite » de son historique est la limite de mémoire engagée).
- 2026-11-20 : version Mac 0.4.0 (grande fenêtre : Accueil avec le hibou, Applis, Processeur, Bilan, Conseils, Journal, Réglages), même branche `mac-0.3`, même worktree. CI macOS verte, captures `fenetre-<page>-<thème>.png` dans l'artefact. Modules : `hibou.py`, `pages.py` (classe Page et ses aides de dessin), `fenetre.py`, `page_*.py`, `conseils.py` (pages Applis, Processeur, Bilan, Conseils, Journal, Réglages écrites par des sous-agents Sonnet, relues). Détail : `mac/CADRAGE.md` § 10.
- 2026-11-20 : version Mac 0.3.0 (mode automatique), branche `mac-0.3` (travail dans le worktree `Downloads\RamWatch-mac-0.2`, le dossier `Downloads\RamWatch` reste sur `main`). CI macOS verte (run 44708602748, commit 5b438f6) : 118 tests, `--verifier` sur l'appli construite, captures des avis et du panneau. Détail : `mac/CADRAGE.md` § 9.
  - Nouveaux modules : `arbitre.py` (porté d'Arbitre.cs sans dégonflage ni priorité mémoire), `protections.py` (logique pure) et `sondes.py` (Quartz pour les fenêtres et le plein écran, CoreAudio par ctypes pour le son), `avis.py` (fenêtres maison en haut à droite), `modejeu.py`, `efficacite.py` (`setpriority` `PRIO_DARWIN_BG`), `pilotes.py` et `anticipation.py` (portés par deux sous-agents Sonnet, relus et retestés).
  - Correctif trouvé en relisant : un programme lancé depuis le Terminal avait le Terminal pour « responsable » ; seuls les processus rangés dans le système (processus web de Safari) prennent désormais le chemin de leur responsable (`groupes.chemin_de_reference`).
  - Pas vérifié : l'effet réel de l'arrière-plan (`getpriority` relit 0 sur la CI, même après `taskpolicy -b` de macOS ; RamWatch fait exactement comme `taskpolicy`), le son par CoreAudio sur un Mac qui joue de la musique, un plein écran réel, une vraie fermeture automatique, les pilotes contre un vrai ComfyUI ou Ollama sur Mac. C'est l'essai de Cédric.
  - Nouvelle dépendance : `pyobjc-framework-Quartz`.
- 2026-11-17 : version Mac 0.2.0 écrite (étapes 0.1 et 0.2 du cadrage), pas encore passée par la CI macOS ni essayée sur un Mac. Détail et choix à faire valider : `mac/CADRAGE.md` § 8.
  - 47 tests verts sous Windows, ruff propre. Contrôlé en faussant trois règles (3 échecs). Un vrai défaut trouvé par les tests : le contrôle d'une fermeture, limité à un par seconde, sautait l'échéance des 10 s.
  - CI macOS verte sur la branche `mac-0.2` (run 44089577377, commit dc1fab6) : 55 tests passés dont les 8 propres à macOS, `RamWatch.app --verifier` lit le vrai Mac, `RamWatch-macOS.dmg` (10 Mo) et captures du panneau (sombre, clair, fermetures) en artefacts. Le premier run a été refusé par GitHub (`macos-14` plus servi) : runner passé à `macos-latest`. Les captures ont montré le bouton Forcer qui chevauchait la ligne d'état, corrigé.
  - Pas vérifié : les clics réels, le menu, le LaunchAgent à la connexion, l'ouverture du .dmg non signé. C'est l'essai de Cédric sur son Mac. Branche non fusionnée dans `main`, aucun tag.
- 2026-11-07 : mesure faite, conception validée.
- 2026-11-07 : prototype Windows 0.1.0 (étape 1 du cahier) compilé et testé. Icône anneau dynamique, panneau sombre et clair, trois plus gros processus avec leur inactivité, Dégonfler (testé sur Edge : 1,6 Go rendus), Fermer avec forçage après 10 s (testé sur la Table des caractères). RamWatch occupe 30 Mo privés.

- 2026-11-07 : version 0.2.0 (étape 2 du cahier) testée.
  - Fait : couleur selon le pire des deux signaux et ligne de cause, mode automatique (priorité mémoire, dégonflage sur RAM basse, fermeture sur commit haut), protections (premier plan, plein écran, dossiers de jeux, son, titre non enregistré, liste « jamais », lanceurs pendant une partie), question à la première fois, préavis de 10 s, journal, interrupteur dans le panneau et dans le menu.
  - Testé avec un commit simulé à 90 % : question puis fermeture, préavis puis fermeture, journal correct.
- 2026-11-07 : version 0.2.1.
  - En automatique, un lanceur sans fenêtre est forcé après le préavis (décision de Cédric), testé sur un faux lanceur.
  - Un plein écran quelconque suspend les avis, mais seul un jeu reconnu protège les lanceurs (Claude en plein écran déclenchait à tort la protection).
- 2026-11-07 : version 0.3.0 (étape 3 du cahier) testée.
  - Icône en pastille pleine (variante B choisie par Cédric : l'anneau était illisible à 16 px).
  - Mode jeu (`ModeJeu.cs`, sous-menu « Fermer avant de jouer ») : testé avec un faux jeu Steam, fermeture puis relance.
  - Fuites (`DetecteurFuites.cs` et avis Redémarrer ou Ignorer dans `Arbitre`) : testé avec 25 paliers simulés.
  - Anticipation (+10 points en 30 s) : testée de 62 à 73 %.
  - Apprentissage (proposition après 3 fermetures à la main, dans `Panneau`) : écrit mais pas testé, car le test écrirait dans les vrais réglages.
  - `Arbitre.Surveiller` est l'entrée appelée à chaque relevé. `Evaluer` reste accessible pour les tests.
- 2026-11-07 : version 0.4.0 (étape 4, sauf l'icône d'appli).
  - Fait : fenêtre Réglages (`FenetreReglages.cs`), seuils réglables (`ValeursSeuils` dans `reglages.json`, lus par `Seuils`), « À propos » (`FenetreAPropos.cs`, logo du studio embarqué depuis `assets/`), lancement au démarrage et épinglage de l'icône (`Demarrage.cs`, vérifié : `IsPromoted=1`).
  - Installeur : `installeur/RamWatch.iss`, construit par `construire-installeur.cmd` (qui appelle `.ps1`). Il se compile (`build/RamWatch-Windows-Setup.exe`, 2 Mo), mais n'a pas été exécuté : Cédric veut la construction officielle dans GitHub Actions (étape 6). Inno Setup 6.7.3 est installé pour l'utilisateur (`%LOCALAPPDATA%\Programs\Inno Setup 6`).
  - Pièges : cet environnement interdit de lancer un `.cmd` du dossier courant sans son chemin complet (`NoDefaultCurrentDirectoryInExePath`). Un `&` dans un `Label` WinForms disparaît sans `UseMnemonic = false`. Arrêter RamWatch (`Kill` puis `WaitForExit`) avant de compiler, sinon l'exe est verrouillé.
  - Logo PNG du studio rendu depuis `IcareEtDedale\logo\logo-horizontal-*.svg` par Edge sans fenêtre (`--headless=new --screenshot`).
- 2026-11-07 : version 0.4.1. L'étape 4 est terminée.
  - Icône d'appli : le hibou veilleur, choisi par Cédric. Il a d'abord quatre broches pour pattes ; Cédric l'a repris (« le hibou a 4 pattes ? »), il a maintenant deux pattes à trois serres.
  - Fichiers : `assets/ramwatch.svg` et `ramwatch-petit.svg` (16 à 24 px), `assets/generer-icone.ps1` qui fabrique `ramwatch.ico` et `ramwatch-256.png`.
  - Branchée dans l'exe (`/win32icon`), les fenêtres Réglages et À propos, et l'installeur.
- 2026-11-07 : version 0.5.0.
  - Retour de Cédric : les boutons ne réagissaient pas, ou pas tout de suite. Il a aussi demandé un design « plus sexy, agréable ».
  - Panneau réécrit d'après une maquette validée. Les boutons-icônes et les infobulles viennent de `FenetreVolante`, les icônes de Segoe Fluent Icons (`Glyphes`). Chaque ligne a un état (`EtatLigne`), l'animation tourne à 30 images/s, le dégonflage se fait dans un `ThreadPool` puis revient par `BeginInvoke`.
  - Gros piège trouvé : `Process.Refresh()` et `GetProcessById` reparcourent tout le système à chaque appel. Dégonfler Edge (27 processus) prenait 14 à 20 s ; il prend 0,9 s avec un seul `GetProcessesByName` par action (`Actions.cs`).
  - Bouton principal désormais vert (accent RamWatch), dans le panneau comme dans les avis.
- 2026-11-07 : version 0.5.1, fenêtre Réglages harmonisée à la demande de Cédric.
  - Contrôles maison dans `Controles.cs` : `Interrupteur` (avec description), `PasAPas` (« − valeur + », clic maintenu, molette, flèches), `Puce` (✕ pour retirer, « + Ajouter » au contour vert) et `Carte` (section à coins arrondis). Tous prennent le focus et se pilotent au clavier.
  - Fenêtre ajustée à la hauteur de son contenu (90 % de l'écran au plus), barre de défilement sombre (`SetWindowTheme` « DarkMode_Explorer »).
  - Liens de l'« À propos » en vert.
  - Le thème clair n'a pas été capturé : seul le sombre est actif sur le poste.
- 2026-11-07 : version 0.5.2, correctif d'un plantage à l'ouverture des Réglages en mode sombre (diagnostic transmis par Cédric).
  - Cause : `CreateGraphics()` dans le constructeur crée la fenêtre tout de suite, donc `OnHandleCreated` s'exécute avant que `_contenu` existe.
  - Correctif : la barre de défilement sombre est réglée dans le constructeur, juste après `Controls.Add(_contenu)`. Vérifié : la fenêtre s'ouvre en mode sombre.
  - Règle : dans une fenêtre qui appelle `CreateGraphics()` dans son constructeur, `OnHandleCreated` ne doit lire aucun champ créé plus loin.
  - Pourquoi les tests ne l'avaient pas vu : ils capturaient la fenêtre par réflexion, sans les exceptions de premier niveau. Le test `ouvrir-reglages.ps1` affiche désormais l'erreur interne.
  - Astuce de test PowerShell : une fonction qui renvoie une `List<>` la déplie, donc écrire `,$r`. Pour passer une liste à `Invoke`, écrire `(,$liste)`.

- 2026-11-07 : versions 0.5.3 et 0.5.4, deux retours de Cédric.
  - Le mode automatique posait des questions en rafale sur des petits services. Correctif : taille minimale, fenêtre requise, composants Windows exclus, pause de 5 min entre deux questions, priorité notée une fois par appli (cahier § 5.2 bis).
  - Fermer laissait la plupart des applis ouvertes. Correctif : `WM_CLOSE` à toutes les fenêtres visibles (plus seulement `MainWindowHandle`), cadres des applis du Store, et fermeture complète d'une appli restée vivante sans fenêtre au bout de 3 s (`Actions.DELAI_AVANT_CACHEE_S`).
  - Testé sur la Table des caractères, la Calculatrice et une appli qui se cache : 0 processus restant dans les trois cas.
  - Ses listes « jamais » contiennent maintenant plusieurs services qui ne seraient plus proposés de toute façon (NVIDIA, Nahimic, OneDrive…). Ce sont ses choix, on les laisse.

- 2026-11-12 : version 0.5.5, étude de l'appli sur le PC de Cédric (31,5 Go de RAM, commit toujours au-dessus de 70 %, 580 processus, 13 000 threads). Pistes A puis B choisies par Cédric.
  - A, légèreté : RamWatch occupait 16 % d'un cœur ; il en occupe 0,5 % (35 Mo privés).
    - Relevé : `NtQuerySystemInformation` classe 53 (processus de la session seulement) en 13 ms, contre 170 ms pour `Process.GetProcesses` comme pour la classe 5. Vérifié identique à `Get-Process` (0 écart sur 90 groupes).
    - Cause principale : `NomPremierPlan` passait par `GetProcessById(...).ProcessName`, qui relit tous les processus du système (170 ms), deux fois par relevé. Remplacé par `QueryFullProcessImageName`. Libellés lus par `FileVersionInfo` sur le chemin de l'exe, et seulement à partir de 50 Mo.
    - `Protections.Analyser` (son, fenêtres) n'est appelé que si une action est envisagée ; `Protections.JeuEnCours` (peu coûteux) le remplace à chaque relevé. Priorités abaissées toutes les 30 s au plus. Si toutes les cibles sont protégées, nouvel essai dans 30 s.
    - Règle : aucun `Process.GetProcessById`, `ProcessName`, `MainModule` ni `GetProcesses` dans la boucle de 5 s.
  - B, mode automatique :
    - une appli qui rend moins de 50 Mo au dégonflage n'est plus redégonflée avant 2 h (le journal montrait « 0,0 Go rendus » toutes les 30 min) ;
    - la hausse rapide doit tenir deux relevés, et le journal la note au plus une fois toutes les 10 min ;
    - une appli qui résiste à la fermeture : forcée si c'est un lanceur, sinon plus proposée jusqu'au redémarrage de RamWatch ;
    - priorité mémoire : vérifié que le retour au premier plan la rétablit (`RetablirPrioritesActives` à chaque relevé), rien à changer.
  - Testé : Fermer sur la Table des caractères, la Calculatrice et une appli qui se cache (0 processus restant). Scripts dans le dossier temporaire de session (`test-fermer.ps1`, `appli-cachee.ps1`), à recréer s'ils ont disparu.
  - Piste C proposée, pas faite : journal regroupé (« Dégonflé 7 applis : 1,2 Go »), aperçu à montrer à Cédric avant.

- 2026-11-12 : version 0.5.6 (pas encore publiée), piste C demandée par Cédric.
  - Une ligne de journal par passe de dégonflage (`Arbitre.JournaliserDegonflage`), par lot de priorités et par lancement de jeu (« Avant jeu »), avec `Format.Enumeration` (« A, B, C et 3 autres »). L'essentiel en tête de ligne : le panneau coupe la fin.
  - Testé par réflexion sur une copie sauvegardée du journal (restauré à l'octet près). Piège : ne jamais tronquer le vrai journal pour retirer une ligne de test, RamWatch ou Cédric peuvent y avoir écrit entre-temps.
- 2026-11-12 : version 0.6.0 (pas encore publiée), pilote ComfyUI choisi par Cédric (cahier § 5.7).
  - `PiloteComfyUI.cs` : interroge `GET /queue` toutes les 15 s (60 s s'il est absent) sur le pool de threads, `POST /free` au repos. `Arbitre` : `SuivreComfyUI`, `ComfyUIALiberer`, `LibererComfyUI`, `ProtegerComfyUI` ; le groupe `python` n'est plus dégonflé quand ComfyUI répond.
  - Testé contre un faux ComfyUI (`faux_comfyui.py` du dossier temporaire de session, lancé avec le Python embarqué de ComfyUI sur le port 18188) : présence, occupation, une seule demande `/free`, protection pendant une génération, ligne « Libéré ComfyUI : 23,0 Go rendus ». Pas encore vérifié sur le vrai ComfyUI : il était fermé.
  - Pièges : un serveur TCP écrit en PowerShell 5.1 ne se met jamais à écouter sur ce poste (antivirus probable), d'où le serveur Python. Le port 8188 est resté réservé (« Bound ») par le ComfyUI fermé de force. Après un rechargement des modèles, l'interrogation peut ne pas avoir encore vu la génération : le rechargement compte comme une activité, sinon on relibère aussitôt.
  - CPU de RamWatch mesuré à 0,4 % d'un cœur avec le pilote.
- 2026-11-16 : version 0.9.2 (pas encore publiée), cache de polices demandé par Cédric (piste laissée par l'audit 0.9.1).
  - `Polices.cs` : `Polices.Normale(taille)`, `Grasse(taille)`, `Icones(taille)` créent chaque couple famille + taille une seule fois et le gardent jusqu'à la sortie. Règle : une police du cache ne se libère jamais (pas de `using`, pas de `Dispose`). Il ne reste de `new Font` que dans `IconeAnneau` (taille en pixels selon l'icône) et le menu de l'icône (une fois).
  - `Glyphes.NomPolice()` parcourait toutes les polices installées à chaque appel (chaque rubrique du menu, chaque seconde) : choisie une fois au démarrage.
  - Remplacement dans les dix fichiers de pages fait par un sous-agent Sonnet, diff relu en entier ; `FenetreVolante` prend ses polices dans le cache (son `Dispose` de polices est retiré).
  - Vérifié : compilation, 28 tests, sept pages capturées sans changement de rendu.
  - Gain processeur NON démontré : fenêtre ouverte, 2,6 % d'un cœur sur 4 min contre 1,7 % la veille, mais les deux relevés n'ont pas été faits dans les mêmes conditions (charge du PC, mémoire à 92 % donc hibou plus animé). Pour trancher : relevés A/B ancien et nouvel exe, l'un après l'autre, sur la même page. Mémoire et GDI inchangés (38 Mo, 46 objets).
- 2026-11-14 : version 0.9.1 (publiée le 2026-11-15 : release v0.9.1, commit b8136e6), tests automatiques : 28 tests (emballés, fuites, mode efficacité, seuils, format, état tendu, historique), lancés par la CI. `Horloge.cs` ajouté ; `Historique` et `Journal` lisent l'heure par lui. Contrôlé en faussant trois règles (3 échecs attendus) ; vrai journal intact. Pas encore couverts : les décisions de l'`Arbitre` (fermeture, dégonflage, priorités), l'`Anticipation`, les pilotes.
  - Même version : panneau, avis et À propos passent au bleu nuit de la charte (`Theme.Courante` renvoie les couleurs de `Charte`, ne lit plus le mode clair ou sombre de Windows), polices `Charte.POLICE`, bouton principal texte Nuit 950 et survol Vert clair, pastille de profil Nuit 700. Libellé du panneau réduit à « Mode automatique » (« activé » passait sous les boutons-icônes).
  - Thème clair (validé par Cédric sur maquette) : palette et règles dans `CHARTE_GRAPHIQUE.md` § 9, choix `Reglages.Theme` (Automatique, Clair, Sombre) dans Réglages > Général, suivi de Windows par `SystemEvents.UserPreferenceChanged` (désabonné à la sortie), `FenetrePrincipale.AppliquerTheme`. Vérifié par captures réelles : accueil, panneau, Réglages en clair ; sombre inchangé. Pas vérifié : la bascule de Windows pendant que RamWatch tourne.
  - Audit « RamWatch ne doit pas être ce qu'il chasse » (demande de Cédric), mesuré par un script de session (relevé toutes les 20 s : mémoire privée, handles, threads, objets GDI et USER, processeur). Aucune fuite sur 10 min fenêtre ouverte : 38 Mo privés, 49 GDI, environ 450 handles, stables. Processeur : icône seule 0,26 % d'un cœur, grande fenêtre ouverte 1,7 % (redessin complet chaque seconde), réduite 0,28 %.
  - Correctifs : `Journal.DernieresLignes` garde les 300 dernières lignes et ne relit le fichier que si sa taille ou sa date change (l'Accueil relisait 30 jours de journal chaque seconde) ; grande fenêtre réduite traitée comme cachée (`FenetrePrincipale.EstAffichee` : minuteur arrêté, plus de relevé des processus à chaque tour) ; polices des avis libérées (`FenetreVolante.Dispose`) ; objets `Process` rendus dans `ModeJeu.RelancerApresJeu`. Piste non faite : un cache de polices (68 `new Font` par dessin) baisserait le coût de la fenêtre ouverte.
  - Accueil : sous « Mémoire engagée », la phrase « Ce que les applis ont réservé. À 100 %, Windows refuse et une appli peut planter. » (option 1 choisie par Cédric, qui ne comprenait pas le terme ; le terme de Windows est gardé). Lignes de la carte resserrées pour la faire tenir, vérifié par capture à 100 %.
  - Mise à l'échelle : tout est dessiné en points × échelle (`S()`), le logo du menu est en 128 px. Seul vrai risque trouvé : un portable 1920 × 1080 à 150 % n'offre que 1280 × 672 points ; la grande fenêtre est désormais bornée à la zone utile de l'écran et la carte « Dernières actions » n'affiche que les lignes qui tiennent. Pas vérifié en vrai : le poste de Cédric est en 2560 × 1440 à 100 %, et changer l'échelle est un réglage système qu'il fait lui-même.
- 2026-11-14 : version 0.9.0, affinage du design (critique par la skill `design-critique`, piste A choisie par Cédric : « le hibou de l'écran »).
  - Nouveau logo : la géométrie de `DessinHibou` en SVG (`ramwatch.svg`, `ramwatch-petit.svg`, `ramwatch-sans-fond.svg`), régénéré par `generer-icone.ps1` (qui attend désormais que l'image d'Edge soit écrite : le processus lancé rend la main avant). `ramwatch-menu.png` embarqué par `construire.cmd`, chargé par `FenetrePrincipale.ChargerLogo`.
  - Finitions : police Segoe UI Variable Text vérifiée à l'exécution (`Charte.Choisir`), sous-titres placés d'après la largeur du titre (`TitrePage` renvoie la position suivante), « 0,0 Go dégonflés » en Texte second (le Texte discret à 9,5 pt violait la charte), colonne « Inactivité », « Ce qui calcule » montre les huit premières applis, clavier (Tab, Entrée, Espace, Ctrl+Tab, flèches) avec anneau de focus Vert clair.
  - Vérifié : planche du logo de 16 à 128 px, vraie fenêtre capturée (logo du menu et de la barre de titre), rendu des sept pages, trois Tab sur Applis. Pas vérifié : le clavier dans la vraie fenêtre (testé hors écran).
- 2026-11-14 : version 0.9.0, étape 3 sur 3 (pas encore publiée). Bilan, Conseils, Journal et Réglages deviennent des pages de la grande fenêtre ; seul À propos garde sa fenêtre.
  - Nouveaux fichiers : `PageBilan.cs` (trois chiffres, gain durable en or, courbe 24 h avec processeur pointillé, étiquettes de pics qui ne se chevauchent plus), `PageConseils.cs` (pastille or du nombre de conseils sur la rubrique), `PageJournal.cs` (par jour, couleurs : vert clair ce qui a rendu de la mémoire, ambre ce qui demande un regard, bouton « Ouvrir le fichier »), `PageReglages.cs` (Général avec le mode efficacité, seuils « − valeur + », listes en puces, menu « + Ajouter » sombre).
  - Retirés : `FenetreBilan.cs`, `FenetreReglages.cs`, et les contrôles maison de `Controles.cs` (seul `Dessin` reste). Le menu de l'icône, le panneau (Bilan, Réglages, « Ouvrir le journal complet ») mènent à la page voulue (`FenetrePrincipale.Montrer`).
  - `PageDessinee` : défilement à la molette (`DebutDefilement` / `FinDefilement`, ascenseur fin), zones cliquables coupées à la partie visible, `HibouVide` (écrans vides : Conseils, Journal), `Hote` pour ancrer les menus. Le texte passe par `TextFormatFlags.PreserveGraphicsClipping`, sans quoi TextRenderer ignore la découpe et déborde sur le titre en défilant.
  - Avis : logo du hibou à gauche du titre (charte § 6).
  - Vérifié : rendu des quatre pages sur les vraies données et les vrais réglages (`capture-093.ps1`, Windows PowerShell 5.1), défilement de Réglages, avis rendu hors écran. Pas vérifié : les clics réels (seuils, puces, menu « + Ajouter »), faute de pouvoir cliquer sans prendre la souris de Cédric.
  - Recul à noter : l'ancienne fenêtre Réglages se pilotait au clavier (Tab, Espace) ; les pages dessinées ne le font pas encore.
- 2026-11-14 : version 0.9.0, étape 2 sur 3 (pas encore publiée). Pages Applis et Processeur, processus emballés et mode efficacité (cahier § 5.10).
  - Nouveaux fichiers : `Composants.cs` (`IPage`, `PageDessinee` : zones cliquables enregistrées pendant le dessin, bouton, interrupteur, pastille de la charte), `PageApplis.cs` (liste triable mémoire / processeur / inactivité, molette, actions Dégonfler, Fermer puis Forcer, Redémarrer, listes « jamais » et « sacrifiable »), `PageProcesseur.cs` (courbe 10 min, ce qui calcule, mode efficacité, emballés), `Processeur.cs` (`MesureProcesseur`, `DetecteurEmballes`), `Efficacite.cs` (`ModeEfficacite`, `efficacite.txt`).
  - Ailleurs : `GroupeProcessus.Coeurs` (temps processeur par processus entre deux relevés), `Avis.Emballe`, `Actions.Ralentir` / `RendreVitesse` (EcoQoS par `SetProcessInformation` classe 4, `SetPriorityClass`), `Reglages.ModeEfficacite` (vrai par défaut), colonne processeur dans `historique.csv` (-1 = non mesuré), trait pointillé « Processeur » dans le Bilan. Grande fenêtre ouverte : processus relevés à chaque tour.
  - Vérifié : rendu des deux pages sur données réelles (Windows PowerShell 5.1, `capture-092c.ps1` : clic de tri, choix d'une rangée, molette) ; vraie fenêtre lancée par l'exe ; EcoQoS posé, retiré au réveil, reposé, rendu en fin de profil, `efficacite.txt` écrit puis effacé, journal juste (`test-092.ps1`, cobaye PowerShell, journal restauré) ; détecteur d'emballement dans les deux sens.
  - Pas vérifié : la baisse de priorité (le cobaye hérite d'une limite de priorité de l'environnement de test, priorité figée à « supérieure à la normale ») ; un vrai avis d'emballement ; le mode efficacité pendant une vraie partie. Les clics simulés par messages ne passent pas (WinForms vérifie la position réelle du curseur) : tests de clics hors écran.
  - Pièges : pwsh 7 ne charge pas `Arbitre` (`JavaScriptSerializer`) ; tester sous Windows PowerShell 5.1 dans un `Start-Job` avec délai. Un nouvel exe peut rester figé une minute au premier lancement (8 threads, processeur immobile) : Kaspersky l'analyse, le relancer.
- 2026-11-14 : version 0.9.0, étape 1 sur 3 (pas encore publiée). Charte « Veilleur de nuit » choisie par Cédric parmi trois directions et rédigée dans `CHARTE_GRAPHIQUE.md` (palette aux contrastes mesurés, typographie, hibou et ses cinq états).
  - Nouveaux fichiers : `Charte.cs` (couleurs), `FenetrePrincipale.cs` (menu latéral, pages), `PageAccueil.cs`, `DessinHibou.cs` (silhouette, yeux-jauges, paupières, éclat). « Ouvrir RamWatch » en tête du menu de l'icône et bouton du panneau (glyphe E8A7). `Arbitre.Profil` public. Processeur total par `GetSystemTimes`. Option `--fenetre` pour les captures.
  - Vérifié : capture réelle par `PrintWindow` (1000 x 660), données réelles. Yeux écartés après la première capture (ils se lisaient comme des lunettes). Applis et Processeur affichent « en préparation » ; Bilan, Conseils, Journal, Réglages et À propos ouvrent encore leurs fenêtres actuelles.
  - Étape 2 : pages Applis et Processeur (processus emballés, mode efficacité pendant Jeu et Création, les deux pistes validées par Cédric). Étape 3 : Bilan, Conseils, Journal, Réglages en pages.
  - Piège : depuis la 0.9.0, Kaspersky a suspendu RamWatch au démarrage (2 threads, exe verrouillé) jusqu'à ce que Cédric l'autorise. Signe à reconnaître : processus à 2 threads sans fenêtre.
- 2026-11-13 : version 0.8.1, retour de Cédric « RamWatch fait ramer le PC, latence ».
  - Mesuré : RamWatch coûte 0,1 % d'un cœur au calme, 0,2 % mémoire tendue (simulée en réservant 9,4 Go de mémoire engagée sans la toucher, `AllocHGlobal`), sans effet sur la pagination. Cause : ses actions.
  - Correctifs : priorité mémoire abaissée seulement si la RAM libre est sous le seuil orange (plus sur la mémoire engagée), pour les applis inactives depuis le délai d'inactivité, d'un seul cran (`MEMORY_PRIORITY_BELOW_NORMAL`) ; dégonflage réservé aux applis inactives depuis 1 h, trois par passe (sauf préparation d'une grosse tâche) ; dégonflage anticipé du profil Création retiré ; `priorites.txt` (identifiant et date de création) rétablit au démarrage les priorités laissées par un RamWatch arrêté de force.
  - Testé (`test-081.ps1`) : fichier des priorités traité puis effacé, 30 min d'inactivité non dégonflée et 70 min oui, priorités ignorées à 80 % d'engagé avec 50 % de RAM libre et traitées à 12 %, passe limitée à 3 applis sur 5.
  - L'arrêt de RamWatch à 08:27, juste après le démarrage du PC, n'était pas un plantage : Cédric l'avait quitté (confirmé le 2026-11-13).
  - Publiée : release v0.8.1 (commit fb4e36d).
- 2026-11-13 : version 0.8.0, pistes 2 et 3 validées par Cédric (« Oui, les deux », cahier § 5.8 et 5.9).
  - Nouveaux fichiers : `Historique.cs` (mesures par minute et gains durables ou temporaires), `Conseils.cs`, `FenetreBilan.cs` (dessin à la main ; ouverte par le menu et par un bouton du panneau, glyphe E9D2), `Anticipation.cs` (grosses tâches, taille habituelle, `apprentissage.json`). `Avis.Inhabituel`. Dans `Arbitre` : `ChoisirProfil`, `Preparer`, `ProtegerGrossesTaches`, `MontrerRedemarrage` commun aux fuites et aux tailles inhabituelles ; `Degonfler` accepte une RAM libre visée. La détection de jeu tourne désormais à chaque relevé frais (peu coûteuse).
  - Testé (`test-08.ps1` du dossier temporaire de session, fichiers redirigés par réflexion, journal sauvegardé puis restauré) : Bilan rendu en image sur un historique synthétique de 24 h (2 pics nommés, trou coupé, gains durables et temporaires séparés) ; grosse tâche reconnue au 3e lancement et préparée au 4e ; taille inhabituelle signalée à 3,5 Go pour 1 Go d'habitude, pas à 2,5 Go ; apprentissage enregistré. Sur le vrai PC, un seul conseil : nettoyeur de mémoire en cours (LiveTuner3 d'Ashampoo).
  - Pas testé : la préparation réelle par l'Arbitre (dégonflage de vraies applis), le changement de profil en conditions réelles. Le thème clair du Bilan n'a pas été capturé.
  - L'aperçu du Bilan ne va pas dans le dépôt : il contient le nom de logiciels installés sur le PC de Cédric.
- 2026-11-12 : version 0.7.0 (pas encore publiée). Cédric a choisi les trois pistes pour démarquer RamWatch : 1 pilotes d'applis, 2 bilan honnête, 3 anticipation. Piste 1 faite.
  - `Pilotes.cs` : `IPilote`, `ClientLocal` (HTTP local, proxy coupé), `GestionPilotes` (règle commune, gain mesuré). `PiloteComfyUI` réécrit sur ce cadre (exige aussi un processeur calme), `PiloteOllama`, `PiloteDemons` (ligne de commande par `NtQueryInformationProcess` classe 60, processeur par `GetProcessTimes`, mémoire par `GetProcessMemoryInfo`, arrêt par `TerminateProcess`).
  - Vérifié : compilation, RamWatch démarre (29 Mo) ; reconnaissance des démons sur de faux `java.exe` (3 démons Gradle reconnus, 3 faux Minecraft écartés, rien de libérable avant 15 min de repos).
  - Pas vérifié : l'arrêt réel d'un démon (refusé par le classificateur de sécurité de Claude Code, à faire avec l'accord de Cédric), Ollama et ComfyUI de bout en bout sous 0.7.0 (le test a bloqué, voir ci-dessous). La logique ComfyUI est celle testée en 0.6.0, déplacée dans `GestionPilotes`.
  - Piège majeur du poste : Kaspersky retient les nouveaux programmes inconnus au démarrage (1 thread, 0 processeur, impossibles à arrêter) : copies de PowerShell renommées, `TestPilotes.exe` compilé pour le test, et par moments PowerShell 5.1 lui-même, même sur un script d'une ligne. Python : `HTTPServer` appelle `getfqdn` et peut rester « Bound » sans écouter ; le faux serveur saute cet appel. Programme de test C# : `TestPilotes.cs` dans le dossier temporaire de session.
  - Pistes 2 et 3 : conception à faire valider par Cédric avant d'écrire du code.
  - Mesures du soir pour les pistes suivantes : ComfyUI (python) occupe 25 Go au repos, file vide, lancé avec `--disable-dynamic-vram` ; son API locale a une route `POST /free`. Le fichier d'échange est géré par Windows : la limite de commit est passée de 52,5 à 75,3 Go dans la journée. Standby 1,1 Go seulement : vider la liste d'attente ne servirait à rien. Applis au démarrage : environ 1,2 Go en tout (Razer, Microsoft Lists, OneDrive).

- 2026-11-22 : branche `de-cote`, Windows 0.11.0 et Mac 0.6.0 : « Mettre de côté / Reprendre » (cahier § 5.11, plan validé par Cédric). Piste « onglet du navigateur » abandonnée par Cédric (extension trop lourde) : ne pas la reproposer.
- 2026-11-22 : branche `diagnostic` (partie de `de-cote`), Windows 0.12.0 et Mac 0.7.0 : « ce n'est pas la mémoire » (cahier § 5.12, plan validé par Cédric après une étude des concurrents). Windows : `Diagnostic.cs` (logique), `SondesSysteme.cs` (compteurs PDH lus en anglais par `PdhAddEnglishCounter`, vérifiés sur le PC de Cédric : disques, « % Performance Limit », mémoire de la RTX 5070 Ti appli par appli). Le compteur d'entrées-sorties par processus de PDH voit aussi les services système (svchost, Kaspersky) que `GetProcessIoCounters` refuse sans droits d'administrateur. Pas vérifié : un vrai disque saturé (le SSD n'a pas dépassé 72 % à l'essai), un vrai bridage, un vrai débordement de la carte.
- 2026-11-22 : branche `animations`, Windows 0.13.0 et Mac 0.8.0 : clignement, remplissage des jauges, sursaut au rouge (cahier § 5.13). `AnimationHibou.cs` / `animation_hibou.py`, logique pure testée ; vérifié sur une capture Windows en plein clignement.
- 2026-11-22 : Windows 0.13.1, correctif : dans le pied du panneau, la zone de l'interrupteur (190 points) recouvrait le bouton « Ouvrir RamWatch », dont le clic basculait le mode automatique. La zone s'arrête désormais avant le premier bouton (`Panneau.cs`). Le Mac n'est pas touché (interrupteur sur une autre ligne). Clic réel non revérifié (fenêtre Kaspersky sur l'exe de test).

## Points ouverts
- Le mode automatique n'a jamais tourné sur une vraie saturation : à observer pendant une session de jeu ou de ComfyUI.
- Au démarrage de RamWatch, toutes les applis comptent comme actives : aucune action automatique pendant les 15 premières minutes.
- La charge de la carte graphique n'est pas lue pour reconnaître un jeu : un jeu installé hors des dossiers connus n'est reconnu qu'au premier plan. Depuis la 0.12.0, les compteurs anglais (`SondesSysteme.cs`) le permettraient.
- Les applis à onglets (Bloc-notes de Windows 11) : Fermer ferme l'onglet ou la fenêtre active, pas toute l'appli.

## Prochaine étape
**2026-12-14 : nouvelles pistes hors mémoire**, cadrées dans `CADRAGE_DISQUE_DEMARRAGE.md` (décisions de Cédric au § 7) : d'abord « Démarrage et applis dormantes » (Windows 0.14.0, Mac 0.9.0), puis « Veilleur du disque ». Ménage honnête : jamais de registre, rien d'automatique, gain affiché avant et après.
- **Windows 0.14.0 écrite** sur la branche `demarrage` (cahier § 5.14, maquette `maquettes/demarrage.html` validée) : `EntreesDemarrage.cs`, `SuiviDemarrage.cs`, `AppliDormantes.cs`, `PageDemarrage.cs`, 20 tests (`TestsDemarrage.cs`, 91 en tout). Option `--fenetre=Démarrage` pour les captures. Vérifié sur le PC de Cédric : vraies entrées et noms du Store, bascule réelle sur une entrée factice créée puis supprimée (octet 03 puis 02). **Pas vérifié** : une vraie mesure au démarrage de Windows (demande un redémarrage avec la 0.14 installée), le bilan « gagné depuis ». Ne jamais committer de capture réelle de la page (noms des logiciels installés).
- Applis dormantes : la règle a été durcie à l'essai (VLC ouvert par fichier et jeux lancés par Steam paraissaient inutilisés) : rien avant 90 jours d'observation par RamWatch (`TemoinDepuis` dans `demarrage.json`).
- **Veilleur du disque (Windows 0.15.0) commencé** sur la même branche, non commité : moteur `VeilleurDisque.cs` (espace par heure, parcours du profil par jour en mode arrière-plan, `disque.csv`, « plein dans N jours » par régression sur 14 jours, R² ≥ 0,7), `MenageDisque.cs` (RamWatch ne supprime que corbeille et temporaires de plus de 7 jours ; pip et npm par leur outil ; Windows par les Paramètres ; téléchargements : ouvrir le dossier), 10 tests (`TestsDisque.cs`), branché dans `Programme.Relever`. Mesuré sur le PC de Cédric : parcours du profil 275 Go en 2 min (priorité normale), catégories en 37 s. **Fait le 2026-12-15** : maquette `maquettes/disque.html` validée, `PageDisque.cs` (3 cartes, confirmation sur la ligne avant Vider/Supprimer, mesure des catégories en arrière-plan seulement quand la page est vue), pastille ambre sur l'Accueil sous le seuil, cahier § 5.15, VERSION 0.15.0, option `--fenetre=Disque`. Vérifié sur le PC de Cédric : page réelle, confirmation puis Annuler (rien vidé). **Pas vérifié** : un vrai vidage, la pastille d'alerte (aucun disque sous le seuil), la courbe et « a grossi » (demandent plusieurs jours de relevés). Rien commité.
- **Mac 0.9.0 (Démarrage + Disque) écrite le 2026-12-15** sur la même branche, non commitée (approche validée par Cédric, maquettes `maquettes/mac-demarrage.html` et `mac-disque.html` validées le même jour ; détail : `mac/CADRAGE.md` § 13).
  - Moteurs (logique pure, testés sous Windows) : `suivi_demarrage.py`, `entrees_demarrage.py`, `applis_dormantes.py`, `veilleur_disque.py`, `menage_disque.py` (portés de Windows par un sous-agent Sonnet, relus et retestés). Pages : `page_demarrage.py`, `page_disque.py` ; `pages.EnFond` fait les lectures lentes (launchctl, mdls, tailles) sur un fil, jamais au dessin. Veilleur du disque sur son propre fil, en arrière-plan de macOS (`appli.boucle_disque`).
  - Adaptations Mac validées : interrupteur seulement pour `~/Library/LaunchAgents` (`launchctl disable|enable gui/<uid>/<label>`, le .plist n'est jamais touché) ; éléments d'ouverture illisibles de l'extérieur, donc RamWatch montre les applis nées dans la minute qui suit la session et renvoie aux Réglages ; « Montrer dans le Finder » au lieu de « Désinstaller… » ; un seul disque (« / ») ; « Recommandations de macOS » ouvre les Réglages de stockage ; le parcours du dossier personnel n'a lieu qu'après la première ouverture de la page Disque (`Reglages.page_disque_vue`), pour que macOS demande l'accès à Bureau, Documents, Téléchargements quand on regarde la page ; Containers, Mail, Messages, Safari, Corbeille jamais parcourus.
  - Corbeille illisible sans « Accès complet au disque » : taille « à voir », gain mesuré par la place libre du disque avant et après le vidage par le Finder.
  - Vérifié : 244 tests verts sous Windows (21 sautés, propres à macOS), ruff propre, nouvelles règles faussées une à une (échec attendu). **NON vérifié** : rien n'a tourné sur un Mac (rendu des pages, `launchctl`, `mdls`, Finder, fil du veilleur). Le test `test_les_pages_demarrage_et_disque_se_dessinent` produira les captures `fenetre-09-*.png` à la CI macOS, qui ne se lance que sur `main` ou une branche `mac-*`.
  - « Plein dans N jours » limité à 90 jours sous Windows comme sous Mac (`VeilleurDisque.JOURS_PLEIN_MAX`, cahier § 5.15), corrigé le 2026-12-15 à la demande de Cédric. `.impeccable/` reste hors du dépôt (choix de Cédric).
- Reste : commit et publication sur feu vert de Cédric (Windows 0.15.0, Mac 0.9.0 : CI macOS par une branche `mac-*` ou `main`, tag `mac-v0.9.0`), puis l'essai sur le Mac.

Bilan du 2026-11-22. Ordre conseillé à Cédric : A, puis C, puis B (choix à confirmer par lui).
- **Essais de Cédric** : Windows 0.11.0 et Mac 0.6.0 (récits + « Mettre de côté »). Builds : `Downloads\RamWatch-decote\windows\build\RamWatch.exe`, .dmg dans les artefacts du dernier run Mac de `de-cote`.
- **Publié le 2026-11-22** (feu vert de Cédric) : `main` = 898748d ; releases Windows v0.10.0, v0.11.0, v0.12.0 (Latest) et Mac mac-v0.5.0, mac-v0.6.0, mac-v0.7.0 (préversions). Piège : GitHub ne déclenche aucun workflow quand plus de trois tags sont poussés d'un coup ; les releases ont été lancées par `gh workflow run <fichier> --ref <tag>`, de la plus ancienne à la plus récente.
- **A. Consolider** : observer le mode automatique sur une vraie saturation (une partie, une session ComfyUI), corriger ce qui en sort. Sur Mac, vérifier le réglage « Fermer les fenêtres à la fermeture d'une app » pour la reprise des documents.
- **C. Finitions** : signature et notarisation du .dmg. (L'épinglage de l'icône Windows et le vrai « À propos » existent déjà : `Demarrage.cs`, `FenetreAPropos.cs`.)
- **B. Étape 7, gratuit + Pro** (cahier § 11) : licence dans l'appli (Gratuit, Essai 14 jours, Pro, clé Lemon Squeezy), puis MSIX pour le Microsoft Store. Prix à fixer (proposé 5 à 7 €, achat unique). Aucune vente avant la micro-entreprise et l'accord de la DRH.
- **« Ce n'est pas la mémoire »** (branche `diagnostic`) : essai de Cédric, en particulier pendant une partie et une génération ComfyUI, ajustement des seuils, puis fusion et tags `v0.12.0`, `mac-v0.7.0` sur son feu vert. Étude des concurrents (2026-11-22) : les nettoyeurs vident la RAM à l'aveugle, les tableaux de bord n'expliquent rien, personne ne dit « ce n'est pas la mémoire » ni ne suit la carte graphique appli par appli.
