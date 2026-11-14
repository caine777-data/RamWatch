// Processeur (0.9.0) : occupation totale relevée à chaque tour, et détection des processus
// « emballés », ceux qui occupent un cœur entier en arrière-plan sans que personne ne s'en serve.
//
// Un processus emballé est presque toujours une boucle bloquée (onglet figé, lanceur qui
// tourne à vide, extension en erreur) : il chauffe le PC et vide la batterie pour rien. RamWatch
// le signale et propose de le redémarrer ; il ne le touche jamais seul, car un calcul ou un
// encodage légitime lui ressemble et seul l'utilisateur sait lequel des deux il regarde.

using System;
using System.Collections.Generic;
using System.Linq;

namespace RamWatch
{
    /// <summary>Occupation totale du processeur, relevée à chaque tour (toutes les 5 s).</summary>
    internal sealed class MesureProcesseur
    {
        public const int NB_POINTS = 120;               // 10 min de courbe à un relevé toutes les 5 s

        private long _inactifAvant, _totalAvant;
        private long _inactifMinute, _totalMinute;      // point de départ de la moyenne pour l'historique
        private readonly List<int> _recents = new List<int>();

        /// <summary>Occupation au dernier relevé, en pourcentage de tous les cœurs.</summary>
        public int Total { get; private set; }

        /// <summary>Les derniers relevés, du plus ancien au plus récent.</summary>
        public IList<int> Recents { get { return _recents.AsReadOnly(); } }

        public void Relever()
        {
            long inactif, noyau, utilisateur;
            if (!Natif.GetSystemTimes(out inactif, out noyau, out utilisateur)) return;
            long total = noyau + utilisateur; // le temps noyau inclut le temps inactif
            if (_totalAvant == 0) { _inactifMinute = inactif; _totalMinute = total; } // premier relevé : point de départ
            else if (total > _totalAvant)
            {
                Total = Pourcent(inactif - _inactifAvant, total - _totalAvant);
                _recents.Add(Total);
                if (_recents.Count > NB_POINTS) _recents.RemoveAt(0);
            }
            _inactifAvant = inactif;
            _totalAvant = total;
        }

        /// <summary>Moyenne depuis l'appel précédent (une fois par minute, pour l'historique) :
        /// un relevé instantané toutes les minutes manquerait les pics courts.
        /// -1 tant qu'il n'y a pas deux relevés : on n'écrit pas un 0 % qui n'a pas été mesuré.</summary>
        public int MoyenneDepuisDernierAppel()
        {
            int moyenne = _totalAvant > _totalMinute ? Pourcent(_inactifAvant - _inactifMinute, _totalAvant - _totalMinute) : -1;
            _inactifMinute = _inactifAvant;
            _totalMinute = _totalAvant;
            return moyenne;
        }

        private static int Pourcent(long inactif, long total)
        {
            return Math.Max(0, Math.Min(100, (int)Math.Round(100.0 * (1 - (double)inactif / total))));
        }
    }

    /// <summary>Repère les applis qui occupent au moins un cœur entier, en arrière-plan, sans interruption.</summary>
    internal sealed class DetecteurEmballes
    {
        // 0,9 et non 1 : un cœur entier plafonne rarement à 100 % pile (interruptions, autres processus).
        public const double SEUIL_COEURS = 0.9;
        public const int DUREE_MIN = 10;
        // Au-delà de 2 min sans relevé (veille du PC, RamWatch arrêté), on ne sait plus ce qui s'est
        // passé entre-temps : on repart de zéro plutôt que de compter un trou comme du calcul.
        private const int TROU_MAX_S = 120;

        private readonly Dictionary<string, DateTime> _depuis = new Dictionary<string, DateTime>(StringComparer.OrdinalIgnoreCase);
        private DateTime _dernier = DateTime.MinValue;
        private readonly Func<string> _premierPlan;

        public DetecteurEmballes() : this(SuiviProcessus.NomPremierPlan) { }

        /// <param name="premierPlan">Nom de l'appli au premier plan ; les tests en fournissent un fictif.</param>
        public DetecteurEmballes(Func<string> premierPlan) { _premierPlan = premierPlan; }

        /// <summary>Appelé à chaque relevé frais des processus.</summary>
        public void Enregistrer(List<GroupeProcessus> groupes)
        {
            DateTime maintenant = Horloge.Maintenant();
            if ((maintenant - _dernier).TotalSeconds > TROU_MAX_S) _depuis.Clear();
            _dernier = maintenant;

            // L'appli au premier plan est celle qu'on regarde : son calcul est voulu.
            string premierPlan = _premierPlan();
            HashSet<string> chauds = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (GroupeProcessus g in groupes)
                if (g.Coeurs >= SEUIL_COEURS && !string.Equals(g.Nom, premierPlan, StringComparison.OrdinalIgnoreCase))
                    chauds.Add(g.Nom);

            // Un seul relevé sous le seuil remet le compteur à zéro : « sans interruption ».
            foreach (string nom in _depuis.Keys.ToList())
                if (!chauds.Contains(nom)) _depuis.Remove(nom);
            foreach (string nom in chauds)
                if (!_depuis.ContainsKey(nom)) _depuis[nom] = maintenant;
        }

        /// <summary>Depuis combien de temps l'appli occupe un cœur entier en arrière-plan (zéro sinon).</summary>
        public TimeSpan Duree(string nom)
        {
            DateTime depuis;
            return _depuis.TryGetValue(nom, out depuis) ? Horloge.Maintenant() - depuis : TimeSpan.Zero;
        }

        /// <summary>Les applis emballées depuis au moins 10 min, la plus ancienne d'abord.</summary>
        public List<GroupeProcessus> Emballes(List<GroupeProcessus> groupes)
        {
            return groupes.Where(g => Duree(g.Nom).TotalMinutes >= DUREE_MIN)
                .OrderByDescending(g => Duree(g.Nom)).ToList();
        }

        public void Oublier(string nom) { _depuis.Remove(nom); }
    }
}
