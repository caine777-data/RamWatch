// Mode automatique (cahier § 5) : décide quoi faire à chaque relevé.
//
// Deux problèmes distincts, deux réponses :
// - RAM disponible basse (le PC rame) : dégonfler les applis inactives ;
// - mémoire engagée haute (risque de plantage) : fermer l'appli la plus sacrifiable.
// En prévention, dès 70 % de mémoire engagée, la priorité mémoire des applis
// inactives est abaissée, puis rétablie dès qu'elles redeviennent actives.
// Avant tout, les applis pilotées au repos rendent leur mémoire par leur propre mécanisme
// (Pilotes.cs : ComfyUI, Ollama, démons Gradle et Kotlin).
//
// Règles de sûreté : pas de fermeture forcée sauf pour un lanceur sans fenêtre, jamais d'appli protégée
// (Protections), une seule fermeture à la fois avec une nouvelle mesure entre deux,
// consentement de l'utilisateur la première fois pour chaque appli.

using System;
using System.Collections.Generic;
using System.Linq;

namespace RamWatch
{
    internal sealed class Arbitre
    {
        private const int OUBLI_MIN = 30;              // une appli refusée ou sans réponse est laissée tranquille 30 min
        private const int REDEGONFLAGE_MIN = 10;       // inutile de redégonfler une appli juste après
        // Une appli qui rend moins de 50 Mo reprend aussitôt sa mémoire : la redégonfler toutes les
        // 10 min ne faisait que faire travailler le disque (journal du 2026-11-12 : « 0,0 Go rendus »
        // pour les sept mêmes applis toutes les 30 min). On la laisse tranquille 2 h.
        private const long DEGONFLAGE_UTILE_OCTETS = 50L * 1024 * 1024;
        private const int REDEGONFLAGE_INUTILE_MIN = 120;
        // Correctif 0.8.1 (latence signalée par Cédric le 2026-11-13) : on ne dégonfle que ce qui dort
        // depuis une heure, et peu à la fois.
        private const int DEGONFLAGE_INACTIVITE_MIN = 60;
        private const int MAX_DEGONFLAGES_PAR_PASSE = 3;
        private const int PAUSE_APRES_FERMETURE_S = 15; // le temps qu'elle se ferme et qu'on remesure
        // Abaisser les priorités demande de lire les protections (150 ms) : toutes les 30 s suffit,
        // la priorité basse n'est qu'une préférence donnée à Windows.
        private const int REDUCTION_PRIORITES_S = 30;
        // Le commit de certains PC fait des allers-retours de 25 points en une minute :
        // une ligne de journal par épisode noyait le reste. Au plus une toutes les 10 min.
        private const int ANTICIPATION_JOURNAL_MIN = 10;
        private const int NB_NOMS_JOURNAL = 3; // au-delà, « et 4 autres » : une ligne doit rester lisible
        private const string PROFIL_JEU = "Jeu", PROFIL_CREATION = "Création", PROFIL_BUREAU = "Bureau";
        // Une appli de création alterne calcul et pauses : on ne quitte le profil qu'après 5 min de calme,
        // sinon il changerait toutes les minutes et noierait le journal.
        private const int SORTIE_CREATION_MIN = 5;
        private const int VERIFICATION_S = 10;
        private const double BONUS_LANCEUR = 3;
        private const double ACTIVITE_RECENTE_MIN = 1;

        private const int OUBLI_FUITE_H = 24;          // une fuite ignorée n'est reproposée que le lendemain

        private sealed class Verification
        {
            public GroupeProcessus Groupe;
            public DateTime Echeance;
            public bool Relancer;                      // redémarrage après une fuite
        }

        private readonly Reglages _reglages;
        private readonly Action<string> _notifier;
        private readonly DetecteurFuites _detecteur = new DetecteurFuites();
        private readonly Dictionary<string, DateTime> _fuitesIgnorees = new Dictionary<string, DateTime>(StringComparer.OrdinalIgnoreCase);
        private readonly Queue<int> _historiqueCommit = new Queue<int>();
        private readonly Queue<int> _historiqueDisponible = new Queue<int>();
        private bool _anticipationEnCours;
        private int _relevesMontee, _relevesChute;
        private DateTime _prochainJournalAnticipation = DateTime.MinValue;
        private DateTime _prochaineReduction = DateTime.MinValue;
        private DateTime _prochainDegonflage = DateTime.MinValue;
        private readonly Dictionary<string, DateTime> _oubliesJusqua = new Dictionary<string, DateTime>(StringComparer.OrdinalIgnoreCase);
        private readonly Dictionary<string, DateTime> _redegonflagePasAvant = new Dictionary<string, DateTime>(StringComparer.OrdinalIgnoreCase);
        // Applis qui ont refusé de se fermer malgré la demande : on ne les repropose plus
        // jusqu'au prochain démarrage de RamWatch (RazerAppEngine, deux refus le 2026-11-12).
        private readonly HashSet<string> _resistantes = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private readonly GestionPilotes _pilotes = new GestionPilotes(new PiloteComfyUI(), new PiloteOllama(), new PiloteDemons());

        /// <summary>Les pilotes, pour la libération de la carte graphique au début d'une partie (ModeJeu, § 5.12).</summary>
        public GestionPilotes Pilotes { get { return _pilotes; } }
        private readonly Anticipation _anticipation = new Anticipation();
        private readonly DetecteurEmballes _emballes = new DetecteurEmballes();
        private readonly ModeEfficacite _efficacite = new ModeEfficacite();
        // Profil courant (cahier § 5.9) : « Jeu », « Création » ou « Bureau », noté au journal à chaque changement.
        private string _profil = PROFIL_BUREAU;
        private DateTime _derniereCreation = DateTime.MinValue;
        private readonly Dictionary<int, string> _prioriteReduite = new Dictionary<int, string>();
        private readonly List<Verification> _verifications = new List<Verification>();
        private readonly List<string> _fermesPendantJeu = new List<string>();

        private int _relevesCommitRouge, _relevesCommitCritique, _relevesRamBasse, _relevesRamOrange;
        private DateTime _prochaineFermeture = DateTime.MinValue;
        private DateTime _prochaineQuestion = DateTime.MinValue;
        private readonly HashSet<string> _prioriteAnnoncee = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private bool _jeuEnCours;
        private Avis _avis;

        public Arbitre(Reglages reglages, Action<string> notifier)
        {
            _reglages = reglages;
            _notifier = notifier;
            RetablirPrioritesOubliees();
        }

        // --- Priorités abaissées : filet de sécurité ---------------------------
        // Un RamWatch arrêté de force (mise à jour, plantage, compilation) ne rend pas leur priorité
        // normale aux applis. On note donc chaque processus abaissé (identifiant et date de création,
        // car Windows réattribue les identifiants) et le démarrage suivant les rétablit.

        private static readonly string CheminPriorites = System.IO.Path.Combine(Reglages.Dossier, "priorites.txt");

        private static void RetablirPrioritesOubliees()
        {
            if (!System.IO.File.Exists(CheminPriorites)) return;
            try
            {
                foreach (string ligne in System.IO.File.ReadAllLines(CheminPriorites))
                {
                    string[] c = ligne.Split(';');
                    int pid;
                    long creation;
                    if (c.Length == 2 && int.TryParse(c[0], out pid) && long.TryParse(c[1], out creation)
                        && creation != 0 && Actions.LireCreation(pid) == creation)
                        Actions.ChangerPrioriteMemoire(pid, Natif.MEMORY_PRIORITY_NORMAL);
                }
                System.IO.File.Delete(CheminPriorites);
            }
            catch (System.IO.IOException) { } // fichier pris : on réessaiera au prochain démarrage
        }

        private void NoterPriorites()
        {
            try
            {
                if (_prioriteReduite.Count == 0) { System.IO.File.Delete(CheminPriorites); return; }
                System.IO.File.WriteAllLines(CheminPriorites,
                    _prioriteReduite.Keys.Select(pid => pid + ";" + Actions.LireCreation(pid)).ToArray());
            }
            catch (System.IO.IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        /// <summary>Vrai si la mémoire est assez tendue pour que le programme relève
        /// les processus à chaque tour : on ne décide pas sur une liste vieille de 30 s.</summary>
        public static bool EstTendu(EtatMemoire etat)
        {
            return etat.PourcentCommit >= Seuils.CommitOrange || etat.PourcentDisponible < Seuils.RamOrange;
        }

        public bool AttendUnePartie { get { return _fermesPendantJeu.Count > 0; } }

        /// <summary>Profil courant (« Jeu », « Création » ou « Bureau »), affiché dans la grande fenêtre.</summary>
        public string Profil { get { return _profil; } }

        // --- Lectures pour la grande fenêtre (pages Applis et Processeur) ------

        public bool PrioriteAbaissee(string nom) { return _prioriteReduite.ContainsValue(nom); }

        public bool EnEfficacite(string nom) { return _efficacite.Concerne(nom); }

        public List<string> LibellesEnEfficacite { get { return _efficacite.Libelles; } }

        /// <summary>Depuis combien de temps l'appli occupe un cœur entier en arrière-plan (zéro sinon).</summary>
        public TimeSpan DureeEmballe(string nom) { return _emballes.Duree(nom); }

        /// <summary>Redémarrage demandé à la main depuis la page Applis : même déroulé qu'après un avis.</summary>
        public void RedemarrerALaMain(GroupeProcessus g) { Redemarrer(g); }

        /// <summary>Appelé à chaque relevé. Les fuites sont surveillées en permanence (on ne fait
        /// que proposer) ; le reste n'agit que si le mode automatique est actif.
        /// groupesFrais : la liste des processus vient d'être relevée.</summary>
        public void Surveiller(EtatMemoire etat, List<GroupeProcessus> groupes, bool groupesFrais, bool modeAuto)
        {
            // L'apprentissage tourne même mode automatique coupé : il ne fait qu'observer.
            if (groupesFrais) _anticipation.Suivre(groupes);
            if (modeAuto) Evaluer(etat, groupes, groupesFrais);
            else TraiterVerifications();

            if (!groupesFrais) return;
            _detecteur.Enregistrer(groupes);
            _emballes.Enregistrer(groupes);
            ProposerRedemarrage(groupes);
        }

        /// <summary>Décisions du mode automatique (accessible seul pour les tests).</summary>
        public void Evaluer(EtatMemoire etat, List<GroupeProcessus> groupes, bool groupesFrais)
        {
            CompterReleves(etat);
            TraiterVerifications();
            RetablirPrioritesActives(groupes);
            _pilotes.Suivre(groupes, groupesFrais);
            if (!groupesFrais) return;

            bool jeu = Protections.JeuEnCours(groupes);
            if (_jeuEnCours && !jeu) ResumerPartie();
            _jeuEnCours = jeu;
            ChoisirProfil(groupes);
            // Pendant un jeu ou une tâche lourde, les applis endormies passent en mode efficacité.
            _efficacite.Suivre(_reglages.ModeEfficacite && _profil != PROFIL_BUREAU, _profil, groupes, ProtegerTout);
            // Une grosse tâche connue démarre : on prépare la place avant le pic, même mémoire détendue.
            foreach (GroupeProcessus lance in _anticipation.Lancements) Preparer(lance, groupes);

            if (!EstTendu(etat) && !AttendUnePartie) return;

            bool monteeRapide = MonteeRapide(), chuteRapide = ChuteRapide();
            SignalerAnticipation(etat, monteeRapide || chuteRapide);

            // Premier levier : les applis pilotées au repos rendent leur mémoire sans rien fermer
            // ni gêner personne (modèles d'IA déchargés, démons de compilation arrêtés).
            _pilotes.LibererAuRepos(groupes);

            // Ce qu'il y a à faire, décidé sur des critères peu coûteux. Les protections (son,
            // fenêtres, environ 150 ms) ne sont lues que si une action est réellement envisagée :
            // les lire à chaque relevé occupait 16 % d'un cœur sur un PC toujours au-dessus de 70 %.
            // La priorité mémoire ne joue que sur la RAM physique : on ne l'abaisse que si la RAM
            // libre manque vraiment, jamais sur la seule mémoire engagée (correctif 0.8.1 : abaissée
            // à 70 % d'engagé avec 57 % de RAM libre, elle ne servait à rien et causait de la latence).
            bool reduire = _relevesRamOrange >= Seuils.RELEVES_CONFIRMATION && DateTime.Now >= _prochaineReduction;
            bool degonfler = (_relevesRamBasse >= Seuils.RELEVES_CONFIRMATION || chuteRapide)
                && DateTime.Now >= _prochainDegonflage && groupes.Any(EstADegonfler);
            bool fermer = (_relevesCommitRouge >= Seuils.RELEVES_CONFIRMATION || monteeRapide) && FermetureEnvisageable(groupes);
            if (!reduire && !degonfler && !fermer) return;

            ProtegerTout(groupes);
            if (reduire)
            {
                ReduirePriorites(groupes);
                _prochaineReduction = DateTime.Now.AddSeconds(REDUCTION_PRIORITES_S);
            }
            // Les deux problèmes ensemble : on dégonfle d'abord (effet immédiat), puis on ferme.
            if (degonfler) Degonfler(groupes);
            if (fermer) FermerUneAppli(etat, groupes);
        }

        // --- Anticipation ------------------------------------------------------

        // Le commit a pris 10 points en 30 s, dépasse le seuil orange, et ce depuis deux relevés :
        // un pic d'une seule mesure (compilation, ouverture d'un gros fichier) ne compte pas.
        private bool MonteeRapide() { return _relevesMontee >= Seuils.RELEVES_CONFIRMATION; }

        private bool ChuteRapide() { return _relevesChute >= Seuils.RELEVES_CONFIRMATION; }

        private void CompterTendances(EtatMemoire etat)
        {
            bool montee = _historiqueCommit.Count == Seuils.ANTICIPATION_RELEVES
                && etat.PourcentCommit >= Seuils.CommitOrange
                && etat.PourcentCommit - _historiqueCommit.Min() >= Seuils.ANTICIPATION_POINTS;
            bool chute = _historiqueDisponible.Count == Seuils.ANTICIPATION_RELEVES
                && etat.PourcentDisponible < Seuils.RamOrange
                && _historiqueDisponible.Max() - etat.PourcentDisponible >= Seuils.ANTICIPATION_POINTS;
            _relevesMontee = montee ? _relevesMontee + 1 : 0;
            _relevesChute = chute ? _relevesChute + 1 : 0;
        }

        // Une ligne de journal par épisode, et au plus une toutes les 10 min.
        private void SignalerAnticipation(EtatMemoire etat, bool rapide)
        {
            if (rapide && !_anticipationEnCours && DateTime.Now >= _prochainJournalAnticipation)
            {
                Journal.Ecrire("Anticipation", "Mémoire", "hausse rapide : engagée " + etat.PourcentCommit
                    + " %, RAM disponible " + etat.PourcentDisponible + " %");
                _prochainJournalAnticipation = DateTime.Now.AddMinutes(ANTICIPATION_JOURNAL_MIN);
            }
            _anticipationEnCours = rapide;
        }

        // Tout ce qui ne doit pas être touché, dans l'ordre : son, fenêtres et listes, applis
        // pilotées au travail, grosses tâches en cours. Environ 150 ms : seulement avant d'agir.
        private void ProtegerTout(List<GroupeProcessus> groupes)
        {
            Protections.Analyser(groupes, _reglages);
            _pilotes.Proteger(groupes);
            ProtegerGrossesTaches(groupes);
        }

        /// <summary>Mode automatique coupé ou RamWatch qui quitte : on rend tout comme avant.</summary>
        public void Desactiver()
        {
            _efficacite.ToutRetablir("mode automatique coupé ou RamWatch arrêté");
            foreach (int pid in _prioriteReduite.Keys.ToList())
                Actions.ChangerPrioriteMemoire(pid, Natif.MEMORY_PRIORITY_NORMAL);
            _prioriteReduite.Clear();
            NoterPriorites();
            if (_avis != null) { _avis.Abandonner(); _avis = null; }
            _relevesCommitRouge = _relevesCommitCritique = _relevesRamBasse = _relevesRamOrange = 0;
            _relevesMontee = _relevesChute = 0;
            _anticipation.Enregistrer(); // ce qui est appris survit à l'arrêt de RamWatch
        }

        private void CompterReleves(EtatMemoire etat)
        {
            int commit = etat.PourcentCommit;
            _relevesRamOrange = etat.PourcentDisponible < Seuils.RamOrange ? _relevesRamOrange + 1 : 0;
            _relevesCommitRouge = commit >= Seuils.CommitRouge ? _relevesCommitRouge + 1 : 0;
            _relevesCommitCritique = commit >= Seuils.CommitCritique ? _relevesCommitCritique + 1 : 0;
            _relevesRamBasse = etat.PourcentDisponible < Seuils.RamRouge ? _relevesRamBasse + 1 : 0;

            // Fenêtre glissante des 30 dernières secondes, relevé courant compris.
            _historiqueCommit.Enqueue(commit);
            _historiqueDisponible.Enqueue(etat.PourcentDisponible);
            while (_historiqueCommit.Count > Seuils.ANTICIPATION_RELEVES) _historiqueCommit.Dequeue();
            while (_historiqueDisponible.Count > Seuils.ANTICIPATION_RELEVES) _historiqueDisponible.Dequeue();
            CompterTendances(etat);
        }

        // --- Candidats ---------------------------------------------------------

        private bool EstOublie(string nom)
        {
            DateTime jusqua;
            return _oubliesJusqua.TryGetValue(nom, out jusqua) && DateTime.Now < jusqua;
        }

        private void Oublier(string nom) { _oubliesJusqua[nom] = DateTime.Now.AddMinutes(OUBLI_MIN); }

        private static bool EstInactif(GroupeProcessus g)
        {
            return g.Inactivite.TotalMinutes >= Seuils.InactiviteMin;
        }

        // Une appli qu'on peut proposer de fermer : assez grosse pour que ça change quelque chose,
        // fermable poliment (une fenêtre), et pas un composant de Windows. Les lanceurs sans
        // fenêtre restent candidats : le forçage leur est permis (décision du 2026-11-07).
        // Protection et AUneFenetre supposent un Protections.Analyser juste avant.
        private bool EstCandidatFermeture(GroupeProcessus g)
        {
            return EstFermablePeutEtre(g) && g.Protection == null
                && (g.AUneFenetre || Protections.EstLanceur(g));
        }

        // Partie peu coûteuse de EstCandidatFermeture : utilisable avant d'avoir lu les protections.
        private bool EstFermablePeutEtre(GroupeProcessus g)
        {
            return EstInactif(g) && !EstOublie(g.Nom) && !_resistantes.Contains(g.Nom)
                && g.PriveeOctets >= Seuils.TAILLE_MIN_FERMETURE_OCTETS
                && !Protections.EstComposantWindows(g);
        }

        // Vrai si FermerUneAppli a une chance d'agir ce tour-ci. Sans appli déjà autorisée ni
        // urgence, seule une question est possible : inutile tant que la pause n'est pas finie.
        private bool FermetureEnvisageable(List<GroupeProcessus> groupes)
        {
            if (_avis != null || DateTime.Now < _prochaineFermeture) return false;
            List<GroupeProcessus> possibles = groupes.Where(EstFermablePeutEtre).ToList();
            if (possibles.Count == 0) return false;
            return DateTime.Now >= _prochaineQuestion
                || _relevesCommitCritique >= Seuils.RELEVES_CONFIRMATION
                || possibles.Any(g => _reglages.EstSacrifiable(g.Nom));
        }

        private static double Score(GroupeProcessus g)
        {
            double go = g.PriveeOctets / (1024.0 * 1024 * 1024);
            return go * g.Inactivite.TotalMinutes * (Protections.EstLanceur(g) ? BONUS_LANCEUR : 1);
        }

        // --- Prévention : priorité mémoire -------------------------------------

        private void ReduirePriorites(List<GroupeProcessus> groupes)
        {
            List<string> nouveaux = new List<string>();
            bool toucheFichier = false;
            foreach (GroupeProcessus g in groupes)
            {
                // Inactive depuis le délai d'inactivité (15 min par défaut), pas une minute : une appli en
                // pause (ffmpeg entre deux passes, un onglet qu'on va rouvrir) relisait tout sur le disque.
                if (g.Protection != null || !EstInactif(g)) continue;
                if (g.PriveeOctets < Seuils.TAILLE_MIN_PRIORITE_OCTETS || Protections.EstComposantWindows(g)) continue;
                bool aChange = false;
                foreach (int pid in g.Ids)
                {
                    if (_prioriteReduite.ContainsKey(pid)) continue;
                    // Un seul cran sous la normale : « basse » faisait évincer ses pages en premier, trop tôt.
                    if (!Actions.ChangerPrioriteMemoire(pid, Natif.MEMORY_PRIORITY_BELOW_NORMAL)) continue;
                    _prioriteReduite[pid] = g.Nom;
                    aChange = true;
                }
                // Une ligne par appli et par session : ses processus naissent et meurent sans cesse,
                // et une ligne à chaque fois noyait les vraies actions dans le journal.
                if (aChange && _prioriteAnnoncee.Add(g.Nom)) nouveaux.Add(g.Libelle);
                if (aChange) toucheFichier = true;
            }
            if (toucheFichier) NoterPriorites();
            if (nouveaux.Count == 1) Journal.Ecrire("Priorité", nouveaux[0], "priorité mémoire abaissée");
            else if (nouveaux.Count > 1)
                Journal.Ecrire("Priorité", nouveaux.Count + " applis inactives", "priorité mémoire abaissée ("
                    + Format.Enumeration(nouveaux, NB_NOMS_JOURNAL) + ")");
        }

        private void RetablirPrioritesActives(List<GroupeProcessus> groupes)
        {
            if (_prioriteReduite.Count == 0) return;
            HashSet<string> actifs = new HashSet<string>(
                groupes.Where(g => g.Inactivite.TotalMinutes < ACTIVITE_RECENTE_MIN).Select(g => g.Nom),
                StringComparer.OrdinalIgnoreCase);
            string premierPlan = SuiviProcessus.NomPremierPlan();
            if (premierPlan != null) actifs.Add(premierPlan);

            int avant = _prioriteReduite.Count;
            foreach (KeyValuePair<int, string> entree in _prioriteReduite.ToList())
            {
                if (!actifs.Contains(entree.Value)) continue;
                Actions.ChangerPrioriteMemoire(entree.Key, Natif.MEMORY_PRIORITY_NORMAL);
                _prioriteReduite.Remove(entree.Key);
            }
            if (_prioriteReduite.Count != avant) NoterPriorites();
        }

        // --- RAM basse : dégonfler ---------------------------------------------

        // objectifDisponibleOctets : RAM libre visée (préparation d'une grosse tâche) ;
        // 0 = s'arrêter dès que la RAM disponible repasse au-dessus du seuil orange.
        private void Degonfler(List<GroupeProcessus> groupes, long objectifDisponibleOctets = 0)
        {
            List<GroupeProcessus> cibles = groupes
                .Where(g => g.Protection == null && EstADegonfler(g))
                .OrderByDescending(g => g.PriveeOctets).ToList();

            // Toutes les cibles possibles étaient protégées (premier plan, son...) : la situation ne
            // changera pas au prochain relevé, inutile de relire les protections avant 30 s.
            if (cibles.Count == 0)
            {
                _prochainDegonflage = DateTime.Now.AddSeconds(REDUCTION_PRIORITES_S);
                return;
            }

            // Une seule ligne de journal pour toute la passe (piste C du 2026-11-12) : sept lignes
            // « Dégonflé » à la suite noyaient le reste, dans le panneau comme dans le fichier.
            List<string> details = new List<string>();
            List<string> inutiles = new List<string>();
            long total = 0;
            EtatMemoire apres = null;
            // Trois au plus par passe en temps normal ; la préparation d'une grosse tâche vise une
            // taille précise et va jusqu'au bout de la liste si besoin.
            if (objectifDisponibleOctets <= 0 && cibles.Count > MAX_DEGONFLAGES_PAR_PASSE)
                cibles = cibles.Take(MAX_DEGONFLAGES_PAR_PASSE).ToList();
            foreach (GroupeProcessus g in cibles)
            {
                long libere = Actions.Degonfler(g);
                bool utile = libere >= DEGONFLAGE_UTILE_OCTETS;
                _redegonflagePasAvant[g.Nom] = DateTime.Now.AddMinutes(utile ? REDEGONFLAGE_MIN : REDEGONFLAGE_INUTILE_MIN);
                total += libere;
                if (utile) details.Add(g.Libelle + " " + Format.Go(libere));
                else inutiles.Add(g.Libelle);
                apres = EtatMemoire.Lire();
                bool assez = objectifDisponibleOctets > 0
                    ? apres.DisponibleOctets >= objectifDisponibleOctets
                    : apres.PourcentDisponible >= Seuils.RamOrange;
                if (assez) break;
            }
            JournaliserDegonflage(details, inutiles, total, apres);
        }

        // « Dégonflé  3 applis : 0,8 Go rendus, RAM disponible 12 % (eM Client 0,5 Go, …) ; trop peu,
        // pas d'essai avant 2 h : Teams, Antidote ». L'essentiel d'abord : le panneau coupe la fin.
        private static void JournaliserDegonflage(List<string> details, List<string> inutiles, long total, EtatMemoire apres)
        {
            int nombre = details.Count + inutiles.Count;
            if (nombre == 0 || apres == null) return;
            string texte = Format.Go(total) + " rendus, RAM disponible " + apres.PourcentDisponible + " %";
            if (details.Count > 0) texte += " (" + Format.Enumeration(details, NB_NOMS_JOURNAL) + ")";
            if (inutiles.Count > 0) texte += " ; trop peu, pas d'essai avant 2 h : " + Format.Enumeration(inutiles, NB_NOMS_JOURNAL);
            Journal.Ecrire("Dégonflé", nombre + (nombre > 1 ? " applis" : " appli"), texte);
            Historique.Gain("Dégonflage", nombre + (nombre > 1 ? " applis" : " appli"), total, false); // temporaire : l'appli reprend sa RAM
        }

        // Critères peu coûteux (sans les protections) : utilisable avant Protections.Analyser.
        private bool EstADegonfler(GroupeProcessus g)
        {
            DateTime pasAvant;
            if (_redegonflagePasAvant.TryGetValue(g.Nom, out pasAvant) && DateTime.Now < pasAvant) return false;
            // Une appli pilotée se libère par son API : la dégonfler enverrait ses données dans le fichier d'échange.
            if (_pilotes.Gere(g)) return false;
            // Une heure d'inactivité au moins : une appli dégonflée qu'on rouvre aussitôt relit tout
            // sur le disque, et c'est cette relecture qui donnait l'impression que RamWatch fait ramer.
            return g.Inactivite.TotalMinutes >= DEGONFLAGE_INACTIVITE_MIN && g.PriveeOctets >= Seuils.TAILLE_MIN_DEGONFLAGE_OCTETS
                && !_reglages.EstJamais(g.Nom) && !Protections.EstComposantWindows(g);
        }

        // --- Anticipation : profils et grosses tâches ---------------------------

        // Jeu : un jeu tourne. Création : une appli pilotée travaille, ou une grosse tâche connue
        // est active. Bureau : le reste. On reste en Création 5 min après le dernier signe d'activité.
        private void ChoisirProfil(List<GroupeProcessus> groupes)
        {
            string raison = null;
            if (_pilotes.Travailleur != null) raison = _pilotes.Travailleur + " travaille";
            else
            {
                GroupeProcessus lourde = groupes.FirstOrDefault(g => _anticipation.EstGrosseTache(g.Nom) && g.Inactivite.TotalMinutes < ACTIVITE_RECENTE_MIN);
                if (lourde != null) raison = lourde.Libelle + " travaille";
            }
            if (raison != null) _derniereCreation = DateTime.Now;

            string profil = _jeuEnCours ? PROFIL_JEU
                : (DateTime.Now - _derniereCreation).TotalMinutes < SORTIE_CREATION_MIN ? PROFIL_CREATION
                : PROFIL_BUREAU;
            if (profil == _profil) return;
            _profil = profil;
            Journal.Ecrire("Profil", profil, profil == PROFIL_JEU ? "un jeu est en cours"
                : profil == PROFIL_CREATION ? (raison ?? "tâche lourde en cours") + " : elle est protégée"
                : "retour au fonctionnement habituel");
        }

        // Une grosse tâche active compte comme protégée, comme un jeu.
        private void ProtegerGrossesTaches(List<GroupeProcessus> groupes)
        {
            foreach (GroupeProcessus g in groupes.Where(g => _anticipation.EstGrosseTache(g.Nom) && g.Inactivite.TotalMinutes < ACTIVITE_RECENTE_MIN))
                g.Protection = "tâche lourde en cours";
        }

        // Une grosse tâche connue vient de démarrer : on fait la place qu'elle prend d'habitude,
        // avant qu'elle ne la prenne. Les pilotes au repos d'abord (gain durable), puis le dégonflage.
        private void Preparer(GroupeProcessus lance, List<GroupeProcessus> groupes)
        {
            long attendu = _anticipation.TailleAttendue(lance.Nom);
            Protections.Analyser(groupes, _reglages);
            _pilotes.Proteger(groupes);
            lance.Protection = "vient de démarrer";
            _pilotes.LibererAuRepos(groupes);
            _prochainDegonflage = DateTime.MinValue;
            Degonfler(groupes, attendu);
            Journal.Ecrire("Préparation", lance.Libelle, "grosse tâche qui prend d'habitude " + Format.Go(attendu)
                + " : place préparée, " + Format.Go(EtatMemoire.Lire().DisponibleOctets) + " de RAM disponible");
        }

        // --- Mémoire engagée haute : fermer ------------------------------------

        private void FermerUneAppli(EtatMemoire etat, List<GroupeProcessus> groupes)
        {
            if (_avis != null || DateTime.Now < _prochaineFermeture) return;

            List<GroupeProcessus> candidats = groupes.Where(EstCandidatFermeture).OrderByDescending(Score).ToList();
            if (candidats.Count == 0)
            {
                // Tous protégés : pas la peine de relire les protections à chaque relevé.
                _prochaineFermeture = DateTime.Now.AddSeconds(REDUCTION_PRIORITES_S);
                return;
            }

            GroupeProcessus autorise = candidats.FirstOrDefault(g => _reglages.EstSacrifiable(g.Nom));

            // Pendant une partie, Windows bloque les notifications et un avis gênerait le jeu :
            // on ne ferme que ce que l'utilisateur a déjà autorisé, sans préavis.
            if (_jeuEnCours)
            {
                if (autorise != null) Fermer(autorise, etat, "pendant une partie, sans préavis");
                return;
            }

            if (autorise != null) { MontrerPreavis(autorise, etat); return; }

            // Au-delà de 95 %, le plantage menace : on se rabat sur le lanceur le plus inactif,
            // celui qu'on perd le moins à fermer, avec un préavis plutôt qu'une question.
            if (_relevesCommitCritique >= Seuils.RELEVES_CONFIRMATION)
            {
                GroupeProcessus lanceur = candidats.Where(Protections.EstLanceur)
                    .OrderByDescending(g => g.Inactivite).FirstOrDefault();
                if (lanceur != null) { MontrerPreavis(lanceur, etat); return; }
            }

            // Une question interrompt l'utilisateur : jamais deux de suite sans pause (§ 5.4).
            if (DateTime.Now < _prochaineQuestion) return;
            MontrerQuestion(candidats[0], etat);
        }

        private void PauseAvantQuestion() { _prochaineQuestion = DateTime.Now.AddMinutes(Seuils.PAUSE_ENTRE_QUESTIONS_MIN); }

        private void MontrerQuestion(GroupeProcessus g, EtatMemoire etat)
        {
            _avis = Avis.Question(g, etat);
            _avis.Termine += delegate(ReponseAvis reponse)
            {
                _avis = null;
                switch (reponse)
                {
                    case ReponseAvis.Fermer:
                        Fermer(g, etat, "accepté");
                        break;
                    case ReponseAvis.ToujoursAutoriser:
                        _reglages.AjouterSacrifiable(g.Nom);
                        Journal.Ecrire("Autorisé", g.Libelle, "ajouté à la liste « sacrifiable »");
                        Fermer(g, etat, "accepté");
                        break;
                    case ReponseAvis.Jamais:
                        _reglages.AjouterJamais(g.Nom);
                        PauseAvantQuestion();
                        Journal.Ecrire("Jamais", g.Libelle, "ajouté à la liste « jamais »");
                        break;
                    default:
                        Oublier(g.Nom);
                        PauseAvantQuestion();
                        Journal.Ecrire("Sans réponse", g.Libelle, "rien n'est fermé, nouvelle demande dans " + OUBLI_MIN + " min au plus tôt");
                        break;
                }
            };
            _avis.Afficher();
        }

        private void MontrerPreavis(GroupeProcessus g, EtatMemoire etat)
        {
            _avis = Avis.Preavis(g, etat);
            _avis.Termine += delegate(ReponseAvis reponse)
            {
                _avis = null;
                if (reponse == ReponseAvis.Delai) { Fermer(g, etat, "après préavis"); return; }
                Oublier(g.Nom);
                PauseAvantQuestion();
                Journal.Ecrire("Annulé", g.Libelle, "fermeture annulée");
            };
            _avis.Afficher();
        }

        private void Fermer(GroupeProcessus g, EtatMemoire etat, string contexte)
        {
            _prochaineFermeture = DateTime.Now.AddSeconds(PAUSE_APRES_FERMETURE_S);
            if (Actions.DemanderFermeture(g) == 0)
            {
                // Appli réduite dans la zone de notification : pas de fenêtre à fermer poliment.
                // Seuls les lanceurs et assistants peuvent alors être forcés (décision du 2026-11-07) :
                // ils ne contiennent pas de document, on ne risque pas de perdre un travail.
                if (!Protections.EstLanceur(g))
                {
                    Oublier(g.Nom);
                    Journal.Ecrire("Non fermé", g.Libelle, "aucune fenêtre à fermer, le forçage est réservé aux lanceurs");
                    return;
                }
                Actions.Forcer(g);
                Journal.Ecrire("Forcé", g.Libelle, Format.Go(g.PriveeOctets) + ", lanceur sans fenêtre, mémoire engagée "
                    + etat.PourcentCommit + " %, " + contexte);
            }
            else
            {
                Journal.Ecrire("Fermeture", g.Libelle, Format.Go(g.PriveeOctets) + ", mémoire engagée "
                    + etat.PourcentCommit + " %, " + contexte);
            }
            _verifications.Add(new Verification { Groupe = g, Echeance = DateTime.Now.AddSeconds(VERIFICATION_S) });
            if (_jeuEnCours) _fermesPendantJeu.Add(g.Libelle);
        }

        private void TraiterVerifications()
        {
            foreach (Verification v in _verifications.Where(v => DateTime.Now >= v.Echeance).ToList())
            {
                _verifications.Remove(v);
                if (v.Relancer)
                {
                    TerminerRedemarrage(v.Groupe);
                    continue;
                }
                if (Actions.CompterVivants(v.Groupe) == 0)
                {
                    Journal.Ecrire("Fermé", v.Groupe.Libelle, Format.Go(v.Groupe.PriveeOctets) + " libérés");
                    Historique.Gain("Fermeture", v.Groupe.Libelle, v.Groupe.PriveeOctets, true);
                    if (!_jeuEnCours) _notifier(v.Groupe.Libelle + " a été fermé : " + Format.Go(v.Groupe.PriveeOctets) + " libérés.");
                    continue;
                }
                // Vivante mais sans fenêtre : elle s'est cachée près de l'horloge au lieu de quitter.
                // L'utilisateur a déjà consenti à la fermer, et sans fenêtre elle n'attend aucun
                // enregistrement : on la ferme complètement (retour de Cédric du 2026-11-07).
                if (!Actions.AUneFenetreVisible(v.Groupe))
                {
                    Actions.Forcer(v.Groupe);
                    Journal.Ecrire("Fermé", v.Groupe.Libelle, Format.Go(v.Groupe.PriveeOctets)
                        + " libérés, il se cachait près de l'horloge : fermeture complète");
                    Historique.Gain("Fermeture", v.Groupe.Libelle, v.Groupe.PriveeOctets, true);
                    if (!_jeuEnCours) _notifier(v.Groupe.Libelle + " a été fermé : " + Format.Go(v.Groupe.PriveeOctets) + " libérés.");
                    continue;
                }
                // Un lanceur ne contient pas de document : le forçage lui est permis (décision du 2026-11-07),
                // et le laisser ouvert faisait reproposer sa fermeture toutes les 30 min.
                if (Protections.EstLanceur(v.Groupe))
                {
                    Actions.Forcer(v.Groupe);
                    Journal.Ecrire("Forcé", v.Groupe.Libelle, Format.Go(v.Groupe.PriveeOctets)
                        + " libérés, lanceur qui refusait de se fermer");
                    Historique.Gain("Fermeture", v.Groupe.Libelle, v.Groupe.PriveeOctets, true);
                    if (!_jeuEnCours) _notifier(v.Groupe.Libelle + " a été fermé : " + Format.Go(v.Groupe.PriveeOctets) + " libérés.");
                    continue;
                }
                _resistantes.Add(v.Groupe.Nom);
                Journal.Ecrire("Résiste", v.Groupe.Libelle, "ne s'est pas fermé, plus proposé jusqu'au prochain démarrage de RamWatch");
                if (!_jeuEnCours) _notifier(v.Groupe.Libelle + " ne s'est pas fermé : il attend peut-être que vous enregistriez.");
            }
        }

        // --- Fuites : proposer un redémarrage ----------------------------------

        private void ProposerRedemarrage(List<GroupeProcessus> groupes)
        {
            if (_avis != null || Protections.PleinEcran()) return;
            Fuite fuite = _detecteur.Fuites(groupes).FirstOrDefault(f => !FuiteIgnoree(f.Groupe.Nom));
            if (fuite != null)
            {
                Journal.Ecrire("Fuite", fuite.Groupe.Libelle, "+" + Format.Go(fuite.CroissanceOctets) + " en " + Format.Duree(fuite.Duree));
                MontrerRedemarrage(fuite.Groupe, Avis.Fuite(fuite.Groupe, fuite.CroissanceOctets, fuite.Duree));
                return;
            }

            // Pas de fuite lente, mais une appli bien plus grosse que d'habitude sur ce PC (taille apprise).
            List<long> habituel;
            List<GroupeProcessus> inhabituelles = _anticipation.Inhabituelles(groupes, out habituel);
            for (int i = 0; i < inhabituelles.Count; i++)
            {
                GroupeProcessus g = inhabituelles[i];
                if (FuiteIgnoree(g.Nom)) continue; // « Ignorer » vaut pour 24 h, fuite ou taille inhabituelle
                Journal.Ecrire("Inhabituel", g.Libelle, Format.Go(g.PriveeOctets) + ", d'habitude " + Format.Go(habituel[i]));
                MontrerRedemarrage(g, Avis.Inhabituel(g, habituel[i]));
                return;
            }

            // Ni fuite ni taille inhabituelle : une appli qui fait tourner un cœur entier en arrière-plan.
            // Pas un jeu, pas Windows, pas une appli pilotée ni une grosse tâche connue (leur calcul est
            // voulu), pas une appli de la liste « jamais » (la redémarrer, c'est d'abord la fermer).
            GroupeProcessus emballe = _emballes.Emballes(groupes).FirstOrDefault(g => !FuiteIgnoree(g.Nom)
                && !Protections.EstUnJeu(g) && !Protections.EstComposantWindows(g) && !_pilotes.Gere(g)
                && !_anticipation.EstGrosseTache(g.Nom) && !_reglages.EstJamais(g.Nom));
            if (emballe == null) return;
            TimeSpan duree = _emballes.Duree(emballe.Nom);
            Journal.Ecrire("Emballé", emballe.Libelle, "un cœur entier occupé en arrière-plan depuis " + Format.Duree(duree));
            MontrerRedemarrage(emballe, Avis.Emballe(emballe, duree));
        }

        private void MontrerRedemarrage(GroupeProcessus g, Avis avis)
        {
            _avis = avis;
            _avis.Termine += delegate(ReponseAvis reponse)
            {
                _avis = null;
                if (reponse == ReponseAvis.Redemarrer) { Redemarrer(g); return; }
                _fuitesIgnorees[g.Nom] = DateTime.Now.AddHours(OUBLI_FUITE_H);
                Journal.Ecrire("Ignoré", g.Libelle, "pas redémarré, rappel dans " + OUBLI_FUITE_H + " h au plus tôt");
            };
            _avis.Afficher();
        }

        private bool FuiteIgnoree(string nom)
        {
            DateTime jusqua;
            return _fuitesIgnorees.TryGetValue(nom, out jusqua) && DateTime.Now < jusqua;
        }

        private void Redemarrer(GroupeProcessus g)
        {
            if (string.IsNullOrEmpty(g.Chemin) || Actions.DemanderFermeture(g) == 0)
            {
                _fuitesIgnorees[g.Nom] = DateTime.Now.AddHours(OUBLI_FUITE_H);
                Journal.Ecrire("Non redémarré", g.Libelle, "aucune fenêtre à fermer");
                _notifier(g.Libelle + " n'a pas de fenêtre à fermer : redémarrez-le vous-même.");
                return;
            }
            Journal.Ecrire("Redémarrage", g.Libelle, Format.Go(g.PriveeOctets) + ", fermeture demandée");
            _detecteur.Oublier(g.Nom);
            _emballes.Oublier(g.Nom);
            _verifications.Add(new Verification { Groupe = g, Echeance = DateTime.Now.AddSeconds(VERIFICATION_S), Relancer = true });
        }

        private void TerminerRedemarrage(GroupeProcessus g)
        {
            if (Actions.CompterVivants(g) > 0)
            {
                _fuitesIgnorees[g.Nom] = DateTime.Now.AddHours(OUBLI_FUITE_H);
                Journal.Ecrire("Résiste", g.Libelle, "ne s'est pas fermé, pas de relance");
                _notifier(g.Libelle + " ne s'est pas fermé : il attend peut-être que vous enregistriez.");
                return;
            }
            try
            {
                System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(g.Chemin) { UseShellExecute = true });
                Journal.Ecrire("Redémarré", g.Libelle, Format.Go(g.PriveeOctets) + " rendus");
                Historique.Gain("Redémarrage", g.Libelle, g.PriveeOctets, true);
                _notifier(g.Libelle + " a été redémarré : " + Format.Go(g.PriveeOctets) + " rendus.");
            }
            catch (System.ComponentModel.Win32Exception ex)
            {
                Journal.Ecrire("Non relancé", g.Libelle, ex.Message);
                _notifier(g.Libelle + " est fermé mais n'a pas pu être relancé : rouvrez-le vous-même.");
            }
        }

        private void ResumerPartie()
        {
            if (_fermesPendantJeu.Count == 0) return;
            _notifier("Pendant votre partie, RamWatch a fermé : " + string.Join(", ", _fermesPendantJeu) + ".");
            _fermesPendantJeu.Clear();
        }
    }
}
