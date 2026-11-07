// Mode automatique (cahier § 5) : décide quoi faire à chaque relevé.
//
// Deux problèmes distincts, deux réponses :
// - RAM disponible basse (le PC rame) : dégonfler les applis inactives ;
// - mémoire engagée haute (risque de plantage) : fermer l'appli la plus sacrifiable.
// En prévention, dès 70 % de mémoire engagée, la priorité mémoire des applis
// inactives est abaissée, puis rétablie dès qu'elles redeviennent actives.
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
        private const int PAUSE_APRES_FERMETURE_S = 15; // le temps qu'elle se ferme et qu'on remesure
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
        private readonly Dictionary<string, DateTime> _oubliesJusqua = new Dictionary<string, DateTime>(StringComparer.OrdinalIgnoreCase);
        private readonly Dictionary<string, DateTime> _degonfles = new Dictionary<string, DateTime>(StringComparer.OrdinalIgnoreCase);
        private readonly Dictionary<int, string> _prioriteReduite = new Dictionary<int, string>();
        private readonly List<Verification> _verifications = new List<Verification>();
        private readonly List<string> _fermesPendantJeu = new List<string>();

        private int _relevesCommitOrange, _relevesCommitRouge, _relevesCommitCritique, _relevesRamBasse;
        private DateTime _prochaineFermeture = DateTime.MinValue;
        private DateTime _prochaineQuestion = DateTime.MinValue;
        private readonly HashSet<string> _prioriteAnnoncee = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private bool _jeuEnCours;
        private Avis _avis;

        public Arbitre(Reglages reglages, Action<string> notifier)
        {
            _reglages = reglages;
            _notifier = notifier;
        }

        /// <summary>Vrai si la mémoire est assez tendue pour que le programme relève
        /// les processus à chaque tour : on ne décide pas sur une liste vieille de 30 s.</summary>
        public static bool EstTendu(EtatMemoire etat)
        {
            return etat.PourcentCommit >= Seuils.CommitOrange || etat.PourcentDisponible < Seuils.RamOrange;
        }

        public bool AttendUnePartie { get { return _fermesPendantJeu.Count > 0; } }

        /// <summary>Appelé à chaque relevé. Les fuites sont surveillées en permanence (on ne fait
        /// que proposer) ; le reste n'agit que si le mode automatique est actif.
        /// groupesFrais : la liste des processus vient d'être relevée.</summary>
        public void Surveiller(EtatMemoire etat, List<GroupeProcessus> groupes, bool groupesFrais, bool modeAuto)
        {
            if (modeAuto) Evaluer(etat, groupes, groupesFrais);
            else TraiterVerifications();

            if (!groupesFrais) return;
            _detecteur.Enregistrer(groupes);
            ProposerRedemarrage(groupes);
        }

        /// <summary>Décisions du mode automatique (accessible seul pour les tests).</summary>
        public void Evaluer(EtatMemoire etat, List<GroupeProcessus> groupes, bool groupesFrais)
        {
            CompterReleves(etat);
            TraiterVerifications();
            RetablirPrioritesActives(groupes);
            if (!groupesFrais || (!EstTendu(etat) && !AttendUnePartie)) return;

            bool jeu = Protections.Analyser(groupes, _reglages);
            if (_jeuEnCours && !jeu) ResumerPartie();
            _jeuEnCours = jeu;

            bool monteeRapide = MonteeRapide(etat), chuteRapide = ChuteRapide(etat);
            SignalerAnticipation(etat, monteeRapide || chuteRapide);

            if (_relevesCommitOrange >= Seuils.RELEVES_CONFIRMATION) ReduirePriorites(groupes);
            // Les deux problèmes ensemble : on dégonfle d'abord (effet immédiat), puis on ferme.
            if (_relevesRamBasse >= Seuils.RELEVES_CONFIRMATION || chuteRapide) Degonfler(groupes);
            if (_relevesCommitRouge >= Seuils.RELEVES_CONFIRMATION || monteeRapide) FermerUneAppli(etat, groupes);
        }

        // --- Anticipation ------------------------------------------------------

        // Le commit a pris 10 points en 30 s et dépasse déjà le seuil orange : le pic arrive.
        private bool MonteeRapide(EtatMemoire etat)
        {
            return _historiqueCommit.Count == Seuils.ANTICIPATION_RELEVES
                && etat.PourcentCommit >= Seuils.CommitOrange
                && etat.PourcentCommit - _historiqueCommit.Min() >= Seuils.ANTICIPATION_POINTS;
        }

        private bool ChuteRapide(EtatMemoire etat)
        {
            return _historiqueDisponible.Count == Seuils.ANTICIPATION_RELEVES
                && etat.PourcentDisponible < Seuils.RamOrange
                && _historiqueDisponible.Max() - etat.PourcentDisponible >= Seuils.ANTICIPATION_POINTS;
        }

        // Une ligne de journal par épisode, pas une à chaque relevé.
        private void SignalerAnticipation(EtatMemoire etat, bool rapide)
        {
            if (rapide && !_anticipationEnCours)
                Journal.Ecrire("Anticipation", "Mémoire", "hausse rapide : engagée " + etat.PourcentCommit
                    + " %, RAM disponible " + etat.PourcentDisponible + " %");
            _anticipationEnCours = rapide;
        }

        /// <summary>Mode automatique coupé ou RamWatch qui quitte : on rend tout comme avant.</summary>
        public void Desactiver()
        {
            foreach (int pid in _prioriteReduite.Keys.ToList())
                Actions.ChangerPrioriteMemoire(pid, Natif.MEMORY_PRIORITY_NORMAL);
            _prioriteReduite.Clear();
            if (_avis != null) { _avis.Abandonner(); _avis = null; }
            _relevesCommitOrange = _relevesCommitRouge = _relevesCommitCritique = _relevesRamBasse = 0;
        }

        private void CompterReleves(EtatMemoire etat)
        {
            int commit = etat.PourcentCommit;
            _relevesCommitOrange = commit >= Seuils.CommitOrange ? _relevesCommitOrange + 1 : 0;
            _relevesCommitRouge = commit >= Seuils.CommitRouge ? _relevesCommitRouge + 1 : 0;
            _relevesCommitCritique = commit >= Seuils.CommitCritique ? _relevesCommitCritique + 1 : 0;
            _relevesRamBasse = etat.PourcentDisponible < Seuils.RamRouge ? _relevesRamBasse + 1 : 0;

            // Fenêtre glissante des 30 dernières secondes, relevé courant compris.
            _historiqueCommit.Enqueue(commit);
            _historiqueDisponible.Enqueue(etat.PourcentDisponible);
            while (_historiqueCommit.Count > Seuils.ANTICIPATION_RELEVES) _historiqueCommit.Dequeue();
            while (_historiqueDisponible.Count > Seuils.ANTICIPATION_RELEVES) _historiqueDisponible.Dequeue();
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
        private bool EstCandidatFermeture(GroupeProcessus g)
        {
            return g.Protection == null && EstInactif(g) && !EstOublie(g.Nom)
                && g.PriveeOctets >= Seuils.TAILLE_MIN_FERMETURE_OCTETS
                && (g.AUneFenetre || Protections.EstLanceur(g))
                && !Protections.EstComposantWindows(g);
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
            foreach (GroupeProcessus g in groupes)
            {
                if (g.Protection != null || g.Inactivite.TotalMinutes < ACTIVITE_RECENTE_MIN) continue;
                if (g.PriveeOctets < Seuils.TAILLE_MIN_PRIORITE_OCTETS || Protections.EstComposantWindows(g)) continue;
                bool aChange = false;
                foreach (int pid in g.Ids)
                {
                    if (_prioriteReduite.ContainsKey(pid)) continue;
                    if (!Actions.ChangerPrioriteMemoire(pid, Natif.MEMORY_PRIORITY_LOW)) continue;
                    _prioriteReduite[pid] = g.Nom;
                    aChange = true;
                }
                // Une ligne par appli et par session : ses processus naissent et meurent sans cesse,
                // et une ligne à chaque fois noyait les vraies actions dans le journal.
                if (aChange && _prioriteAnnoncee.Add(g.Nom)) nouveaux.Add(g.Libelle);
            }
            if (nouveaux.Count > 0) Journal.Ecrire("Priorité", string.Join(", ", nouveaux), "priorité mémoire abaissée");
        }

        private void RetablirPrioritesActives(List<GroupeProcessus> groupes)
        {
            if (_prioriteReduite.Count == 0) return;
            HashSet<string> actifs = new HashSet<string>(
                groupes.Where(g => g.Inactivite.TotalMinutes < ACTIVITE_RECENTE_MIN).Select(g => g.Nom),
                StringComparer.OrdinalIgnoreCase);
            string premierPlan = SuiviProcessus.NomPremierPlan();
            if (premierPlan != null) actifs.Add(premierPlan);

            foreach (KeyValuePair<int, string> entree in _prioriteReduite.ToList())
            {
                if (!actifs.Contains(entree.Value)) continue;
                Actions.ChangerPrioriteMemoire(entree.Key, Natif.MEMORY_PRIORITY_NORMAL);
                _prioriteReduite.Remove(entree.Key);
            }
        }

        // --- RAM basse : dégonfler ---------------------------------------------

        private void Degonfler(List<GroupeProcessus> groupes)
        {
            IEnumerable<GroupeProcessus> cibles = groupes
                .Where(g => g.Protection == null && EstInactif(g) && !RecemmentDegonfle(g.Nom)
                    && g.PriveeOctets >= Seuils.TAILLE_MIN_DEGONFLAGE_OCTETS && !Protections.EstComposantWindows(g))
                .OrderByDescending(g => g.PriveeOctets);

            foreach (GroupeProcessus g in cibles)
            {
                long libere = Actions.Degonfler(g);
                _degonfles[g.Nom] = DateTime.Now;
                EtatMemoire apres = EtatMemoire.Lire();
                Journal.Ecrire("Dégonflé", g.Libelle, Format.Go(libere) + " rendus, RAM disponible "
                    + apres.PourcentDisponible + " %");
                if (apres.PourcentDisponible >= Seuils.RamOrange) break;
            }
        }

        private bool RecemmentDegonfle(string nom)
        {
            DateTime quand;
            return _degonfles.TryGetValue(nom, out quand) && (DateTime.Now - quand).TotalMinutes < REDEGONFLAGE_MIN;
        }

        // --- Mémoire engagée haute : fermer ------------------------------------

        private void FermerUneAppli(EtatMemoire etat, List<GroupeProcessus> groupes)
        {
            if (_avis != null || DateTime.Now < _prochaineFermeture) return;

            List<GroupeProcessus> candidats = groupes.Where(EstCandidatFermeture).OrderByDescending(Score).ToList();
            if (candidats.Count == 0) return;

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
                    if (!_jeuEnCours) _notifier(v.Groupe.Libelle + " a été fermé : " + Format.Go(v.Groupe.PriveeOctets) + " libérés.");
                    continue;
                }
                Oublier(v.Groupe.Nom);
                Journal.Ecrire("Résiste", v.Groupe.Libelle, "ne s'est pas fermé, attend peut-être un enregistrement");
                if (!_jeuEnCours) _notifier(v.Groupe.Libelle + " ne s'est pas fermé : il attend peut-être que vous enregistriez.");
            }
        }

        // --- Fuites : proposer un redémarrage ----------------------------------

        private void ProposerRedemarrage(List<GroupeProcessus> groupes)
        {
            if (_avis != null || Protections.PleinEcran()) return;
            Fuite fuite = _detecteur.Fuites(groupes).FirstOrDefault(f => !FuiteIgnoree(f.Groupe.Nom));
            if (fuite == null) return;

            GroupeProcessus g = fuite.Groupe;
            Journal.Ecrire("Fuite", g.Libelle, "+" + Format.Go(fuite.CroissanceOctets) + " en " + Format.Duree(fuite.Duree));
            _avis = Avis.Fuite(g, fuite.CroissanceOctets, fuite.Duree);
            _avis.Termine += delegate(ReponseAvis reponse)
            {
                _avis = null;
                if (reponse == ReponseAvis.Redemarrer) { Redemarrer(g); return; }
                _fuitesIgnorees[g.Nom] = DateTime.Now.AddHours(OUBLI_FUITE_H);
                Journal.Ecrire("Ignoré", g.Libelle, "fuite non traitée, rappel dans " + OUBLI_FUITE_H + " h au plus tôt");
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
