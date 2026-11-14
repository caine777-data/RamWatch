// Repère les applis qui grossissent sans arrêt (cahier § 5.6) : même règle que
// l'outil mesure-ram.ps1, appliquée en continu.
//
// La mémoire privée de chaque appli est notée toutes les 5 minutes ; on garde
// les 2 dernières heures. Il y a fuite probable si l'appli a pris au moins 300 Mo
// sur cette période ET si elle a monté à au moins 70 % des relevés : une appli
// qui monte puis redescend (cache, chargement d'un fichier) n'est pas une fuite.

using System;
using System.Collections.Generic;
using System.Linq;

namespace RamWatch
{
    internal sealed class Fuite
    {
        public GroupeProcessus Groupe;
        public long CroissanceOctets;
        public TimeSpan Duree;
    }

    internal sealed class DetecteurFuites
    {
        private const int PALIER_MIN = 5;
        private const int NB_PALIERS = 24;              // 24 × 5 min = 2 h
        private const long SEUIL_OCTETS = 300L * 1024 * 1024;
        private const double PART_HAUSSES = 0.7;

        private readonly Dictionary<string, List<long>> _historique = new Dictionary<string, List<long>>(StringComparer.OrdinalIgnoreCase);
        private DateTime _dernierPalier = DateTime.MinValue;

        /// <summary>Note la mémoire de chaque appli si un palier de 5 min est passé.</summary>
        public void Enregistrer(List<GroupeProcessus> groupes)
        {
            DateTime maintenant = Horloge.Maintenant();
            if ((maintenant - _dernierPalier).TotalMinutes < PALIER_MIN) return;
            _dernierPalier = maintenant;

            HashSet<string> presents = new HashSet<string>(groupes.Select(g => g.Nom), StringComparer.OrdinalIgnoreCase);
            // Une appli fermée entre deux paliers repart de zéro à son retour.
            foreach (string nom in _historique.Keys.Where(n => !presents.Contains(n)).ToList()) _historique.Remove(nom);

            foreach (GroupeProcessus g in groupes)
            {
                List<long> valeurs;
                if (!_historique.TryGetValue(g.Nom, out valeurs)) { valeurs = new List<long>(); _historique[g.Nom] = valeurs; }
                valeurs.Add(g.PriveeOctets);
                if (valeurs.Count > NB_PALIERS + 1) valeurs.RemoveAt(0);
            }
        }

        /// <summary>Applis dont la croissance sur 2 h ressemble à une fuite, la plus forte en premier.</summary>
        public List<Fuite> Fuites(List<GroupeProcessus> groupes)
        {
            List<Fuite> fuites = new List<Fuite>();
            foreach (GroupeProcessus g in groupes)
            {
                List<long> valeurs;
                if (!_historique.TryGetValue(g.Nom, out valeurs) || valeurs.Count < NB_PALIERS + 1) continue;

                long croissance = valeurs[valeurs.Count - 1] - valeurs[0];
                if (croissance < SEUIL_OCTETS) continue;
                int hausses = 0;
                for (int i = 1; i < valeurs.Count; i++) if (valeurs[i] > valeurs[i - 1]) hausses++;
                if (hausses < PART_HAUSSES * (valeurs.Count - 1)) continue;

                fuites.Add(new Fuite { Groupe = g, CroissanceOctets = croissance, Duree = TimeSpan.FromMinutes(PALIER_MIN * NB_PALIERS) });
            }
            return fuites.OrderByDescending(f => f.CroissanceOctets).ToList();
        }

        /// <summary>Efface l'historique d'une appli qu'on vient de redémarrer.</summary>
        public void Oublier(string nom) { _historique.Remove(nom); }
    }
}
