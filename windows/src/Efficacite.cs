// Mode efficacité pendant un jeu ou une tâche lourde (0.9.0, cahier § 5.10).
//
// Pendant les profils Jeu et Création, les applis inactives en arrière-plan passent en mode
// efficacité de Windows 11 (EcoQoS : cœurs économes, fréquence réduite) et un cran sous la
// priorité normale. Leurs réveils périodiques (synchronisation, publicités, mises à jour)
// ne volent plus de temps au jeu ou au rendu. Elles retrouvent leur vitesse dès qu'elles se
// remettent à travailler, qu'on les met au premier plan, ou que le profil se termine.
//
// Jamais sur une appli qui travaille vraiment : seulement 5 min d'inactivité au moins, et
// jamais sur ce qui est protégé (son, jeu, tâche lourde, appli pilotée, liste « jamais »),
// ni sur les lanceurs de jeux (anti-triche, sauvegardes en ligne) ni sur Windows lui-même.

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace RamWatch
{
    internal sealed class ModeEfficacite
    {
        private const int INACTIVITE_MIN = 5;
        private const int REVUE_S = 60;                  // les protections coûtent 150 ms : une revue par minute suffit
        private const double ACTIVITE_RECENTE_MIN = 1;
        private const long TAILLE_MIN_OCTETS = 50L * 1024 * 1024; // en dessous, l'appli n'a même pas de nom lisible
        private const int NB_NOMS_JOURNAL = 3;

        private sealed class Ralenti
        {
            public string Nom, Libelle;
            public bool PrioriteBaissee;
        }

        // Un RamWatch arrêté de force laisserait des applis ralenties jusqu'à leur fermeture :
        // chaque processus touché est noté (identifiant, date de création, priorité touchée)
        // et le démarrage suivant le rétablit, comme pour priorites.txt.
        private static readonly string Chemin = Path.Combine(Reglages.Dossier, "efficacite.txt");

        private readonly Dictionary<int, Ralenti> _ralentis = new Dictionary<int, Ralenti>();
        private readonly HashSet<string> _annonces = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private DateTime _prochaineRevue = DateTime.MinValue;
        private string _profil;

        /// <summary>Même signature qu'Actions.Ralentir.</summary>
        public delegate bool Ralentisseur(int pid, out bool prioriteBaissee);

        // Les appels à Windows passent par ces trois délégués : les tests y branchent des faux
        // et vérifient quelles applis seraient ralenties, sans toucher à un vrai processus.
        private readonly Ralentisseur _ralentir;
        private readonly Action<int, bool> _rendreVitesse;
        private readonly Func<string> _premierPlan;

        public ModeEfficacite() : this(Actions.Ralentir, Actions.RendreVitesse, SuiviProcessus.NomPremierPlan) { }

        public ModeEfficacite(Ralentisseur ralentir, Action<int, bool> rendreVitesse, Func<string> premierPlan)
        {
            _ralentir = ralentir;
            _rendreVitesse = rendreVitesse;
            _premierPlan = premierPlan;
            RetablirOubliees();
        }

        /// <summary>Libellés des applis ralenties en ce moment, par ordre alphabétique.</summary>
        public List<string> Libelles
        {
            get { return _ralentis.Values.Select(r => r.Libelle).Distinct(StringComparer.OrdinalIgnoreCase).OrderBy(l => l).ToList(); }
        }

        public bool Concerne(string nom) { return _ralentis.Values.Any(r => string.Equals(r.Nom, nom, StringComparison.OrdinalIgnoreCase)); }

        /// <summary>Appelé à chaque relevé frais en mode automatique.</summary>
        /// <param name="voulu">Profil Jeu ou Création, et mode efficacité permis dans les réglages.</param>
        /// <param name="proteger">Remplit Protection sur les groupes (son, fenêtres, pilotes, tâches lourdes).</param>
        public void Suivre(bool voulu, string profil, List<GroupeProcessus> groupes, Action<List<GroupeProcessus>> proteger)
        {
            if (!voulu)
            {
                if (_ralentis.Count > 0) ToutRetablir("fin du profil " + _profil);
                return;
            }
            _profil = profil;
            RetablirReveillees(groupes);
            if (Horloge.Maintenant() < _prochaineRevue) return;
            _prochaineRevue = Horloge.Maintenant().AddSeconds(REVUE_S);

            proteger(groupes);
            string premierPlan = _premierPlan();
            List<string> nouveaux = new List<string>();
            bool aChange = false;
            foreach (GroupeProcessus g in groupes.Where(g => EstCandidat(g, premierPlan)))
            {
                foreach (int pid in g.Ids)
                {
                    bool prioriteBaissee;
                    if (_ralentis.ContainsKey(pid) || !_ralentir(pid, out prioriteBaissee)) continue;
                    _ralentis[pid] = new Ralenti { Nom = g.Nom, Libelle = g.Libelle, PrioriteBaissee = prioriteBaissee };
                    aChange = true;
                }
                if (Concerne(g.Nom) && _annonces.Add(g.Nom)) nouveaux.Add(g.Libelle);
            }
            if (aChange) Noter();
            // Une ligne par revue au plus, et chaque appli n'y figure qu'une fois par profil.
            if (nouveaux.Count == 1) Journal.Ecrire("Efficacité", nouveaux[0], "mode efficacité pendant le profil " + profil);
            else if (nouveaux.Count > 1)
                Journal.Ecrire("Efficacité", nouveaux.Count + " applis en arrière-plan", "mode efficacité pendant le profil "
                    + profil + " (" + Format.Enumeration(nouveaux, NB_NOMS_JOURNAL) + ")");
        }

        private static bool EstCandidat(GroupeProcessus g, string premierPlan)
        {
            return g.Protection == null
                && g.Inactivite.TotalMinutes >= INACTIVITE_MIN
                && g.PriveeOctets >= TAILLE_MIN_OCTETS
                && !string.Equals(g.Nom, premierPlan, StringComparison.OrdinalIgnoreCase)
                && !Protections.EstComposantWindows(g) && !Protections.EstLanceur(g) && !Protections.EstUnJeu(g);
        }

        // Une appli qui se remet à travailler ou qu'on ramène au premier plan reprend sa vitesse tout
        // de suite : on ne la ralentira de nouveau qu'après 5 nouvelles minutes d'inactivité.
        private void RetablirReveillees(List<GroupeProcessus> groupes)
        {
            if (_ralentis.Count == 0) return;
            HashSet<string> reveillees = new HashSet<string>(
                groupes.Where(g => g.Inactivite.TotalMinutes < ACTIVITE_RECENTE_MIN).Select(g => g.Nom), StringComparer.OrdinalIgnoreCase);
            string premierPlan = _premierPlan();
            if (premierPlan != null) reveillees.Add(premierPlan);

            bool aChange = false;
            foreach (KeyValuePair<int, Ralenti> r in _ralentis.ToList())
            {
                if (!reveillees.Contains(r.Value.Nom)) continue;
                _rendreVitesse(r.Key, r.Value.PrioriteBaissee);
                _ralentis.Remove(r.Key);
                aChange = true;
            }
            if (aChange) Noter();
        }

        /// <summary>Rend leur vitesse à toutes les applis (fin du profil, mode automatique coupé, arrêt).</summary>
        public void ToutRetablir(string raison)
        {
            if (_ralentis.Count == 0) return;
            int nb = _ralentis.Values.Select(r => r.Nom).Distinct(StringComparer.OrdinalIgnoreCase).Count();
            foreach (KeyValuePair<int, Ralenti> r in _ralentis) _rendreVitesse(r.Key, r.Value.PrioriteBaissee);
            _ralentis.Clear();
            _annonces.Clear();
            _prochaineRevue = DateTime.MinValue;
            Noter();
            Journal.Ecrire("Efficacité", nb + (nb > 1 ? " applis" : " appli"), "vitesse normale rendue, " + raison);
        }

        // --- Filet de sécurité -------------------------------------------------

        private void RetablirOubliees()
        {
            if (!File.Exists(Chemin)) return;
            try
            {
                foreach (string ligne in File.ReadAllLines(Chemin))
                {
                    string[] c = ligne.Split(';');
                    int pid;
                    long creation;
                    // La date de création écarte un identifiant que Windows aurait donné à un autre processus.
                    if (c.Length == 3 && int.TryParse(c[0], out pid) && long.TryParse(c[1], out creation)
                        && creation != 0 && Actions.LireCreation(pid) == creation)
                        _rendreVitesse(pid, c[2] == "1");
                }
                File.Delete(Chemin);
            }
            catch (IOException) { } // fichier pris : on réessaiera au prochain démarrage
        }

        private void Noter()
        {
            try
            {
                if (_ralentis.Count == 0) { File.Delete(Chemin); return; }
                File.WriteAllLines(Chemin, _ralentis.Select(r => r.Key + ";" + Actions.LireCreation(r.Key) + ";"
                    + (r.Value.PrioriteBaissee ? "1" : "0")).ToArray());
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }
}
