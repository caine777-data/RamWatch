// Anticipation (cahier § 5.9) : apprendre les habitudes de ce PC pour agir avant le pic.
//
// - Grosses tâches : une appli qui atteint 6 Go dans les 10 min suivant son lancement, trois
//   fois, est retenue. À son lancement suivant, l'Arbitre prépare la place tout de suite
//   (pilotes au repos, applis inactives dégonflées) au lieu d'attendre la saturation.
//   Un lancement léger lui retire un point : une habitude qui change s'oublie.
// - Taille habituelle : moyenne lissée de la mémoire de chaque appli d'au moins 300 Mo,
//   relevée toutes les 5 min (demi-vie d'un jour). Au-delà du double, plus 1 Go, et après
//   un jour d'observation, l'appli est signalée sans attendre les 2 h du détecteur de fuites.
// Ce qui est appris est gardé dans %APPDATA%\RamWatch\apprentissage.json.

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Web.Script.Serialization;

namespace RamWatch
{
    /// <summary>Ce que RamWatch a appris de ce PC ; sérialisé tel quel en JSON.</summary>
    internal sealed class Apprentissage
    {
        public Dictionary<string, int> GrossesTaches { get; set; }      // nom → lancements lourds comptés
        public Dictionary<string, long> GrossesTachesOctets { get; set; } // nom → taille atteinte la dernière fois
        public Dictionary<string, double> TailleHabituelle { get; set; } // nom → moyenne lissée, en octets
        public Dictionary<string, int> NbMesures { get; set; }

        public Apprentissage()
        {
            GrossesTaches = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            GrossesTachesOctets = new Dictionary<string, long>(StringComparer.OrdinalIgnoreCase);
            TailleHabituelle = new Dictionary<string, double>(StringComparer.OrdinalIgnoreCase);
            NbMesures = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        }
    }

    internal sealed class Anticipation
    {
        public const int LANCEMENTS_POUR_APPRENDRE = 3;
        private const int LANCEMENTS_MAX = 10;               // plafond : une habitude s'oublie en quelques lancements
        private const long GROSSE_TACHE_OCTETS = 6L * 1024 * 1024 * 1024;
        private const int OBSERVATION_MIN = 10;
        private const int PALIER_TAILLE_MIN = 5;
        private const long TAILLE_SUIVIE_MIN_OCTETS = 300L * 1024 * 1024;
        private const double LISSAGE = 0.0024;               // 1 - 0,5^(1/288) : demi-vie d'un jour de relevés à 5 min
        private const int MESURES_AVANT_JUGEMENT = 288;      // un jour d'observation
        private const double FACTEUR_INHABITUEL = 2;
        private const long MARGE_INHABITUEL_OCTETS = 1024L * 1024 * 1024;
        private const int ENREGISTREMENT_MIN = 30;
        private static readonly string Chemin = Path.Combine(Reglages.Dossier, "apprentissage.json");

        private sealed class Observation { public DateTime Debut; public long Max; }

        private readonly Apprentissage _appris = Charger();
        private readonly Dictionary<string, Observation> _observations = new Dictionary<string, Observation>(StringComparer.OrdinalIgnoreCase);
        private HashSet<string> _vus;                        // null avant le premier relevé
        private DateTime _prochainPalier = DateTime.MinValue, _prochainEnregistrement = DateTime.Now.AddMinutes(ENREGISTREMENT_MIN);

        /// <summary>Applis reconnues comme grosses tâches qui viennent de démarrer à ce relevé.</summary>
        public List<GroupeProcessus> Lancements { get; private set; }

        public Anticipation() { Lancements = new List<GroupeProcessus>(); }

        public bool EstGrosseTache(string nom)
        {
            int n;
            return _appris.GrossesTaches.TryGetValue(nom, out n) && n >= LANCEMENTS_POUR_APPRENDRE;
        }

        /// <summary>Taille atteinte au dernier lancement lourd, pour dimensionner la préparation.</summary>
        public long TailleAttendue(string nom)
        {
            long octets;
            return _appris.GrossesTachesOctets.TryGetValue(nom, out octets) ? octets : 0;
        }

        /// <summary>À chaque relevé frais : repérer les lancements, suivre les observations,
        /// mettre à jour les tailles habituelles.</summary>
        public void Suivre(List<GroupeProcessus> groupes)
        {
            Lancements = new List<GroupeProcessus>();
            HashSet<string> presents = new HashSet<string>(groupes.Select(g => g.Nom), StringComparer.OrdinalIgnoreCase);
            // Au premier relevé tout est « nouveau » : ce ne sont pas des lancements.
            if (_vus != null)
                foreach (GroupeProcessus g in groupes.Where(g => !_vus.Contains(g.Nom)))
                {
                    _observations[g.Nom] = new Observation { Debut = DateTime.Now, Max = g.PriveeOctets };
                    if (EstGrosseTache(g.Nom)) Lancements.Add(g);
                }
            _vus = presents;

            SuivreObservations(groupes);
            MesurerTailles(groupes);
            if (DateTime.Now >= _prochainEnregistrement) Enregistrer();
        }

        // Après 10 min, une appli qui a atteint 6 Go gagne un point, sinon elle en perd un.
        private void SuivreObservations(List<GroupeProcessus> groupes)
        {
            foreach (KeyValuePair<string, Observation> o in _observations.ToList())
            {
                GroupeProcessus g = groupes.FirstOrDefault(x => string.Equals(x.Nom, o.Key, StringComparison.OrdinalIgnoreCase));
                if (g == null) { _observations.Remove(o.Key); continue; } // fermée avant la fin : on ne conclut rien
                o.Value.Max = Math.Max(o.Value.Max, g.PriveeOctets);
                if ((DateTime.Now - o.Value.Debut).TotalMinutes < OBSERVATION_MIN) continue;

                _observations.Remove(o.Key);
                int n;
                _appris.GrossesTaches.TryGetValue(o.Key, out n);
                if (o.Value.Max >= GROSSE_TACHE_OCTETS)
                {
                    _appris.GrossesTaches[o.Key] = Math.Min(LANCEMENTS_MAX, n + 1);
                    _appris.GrossesTachesOctets[o.Key] = o.Value.Max;
                    Journal.Ecrire("Appris", g.Libelle, "lancement lourd (" + Format.Go(o.Value.Max) + " en " + OBSERVATION_MIN + " min), "
                        + Math.Min(n + 1, LANCEMENTS_POUR_APPRENDRE) + " sur " + LANCEMENTS_POUR_APPRENDRE
                        + (n + 1 >= LANCEMENTS_POUR_APPRENDRE ? " : la place sera préparée à son prochain lancement" : ""));
                }
                else if (n > 0) _appris.GrossesTaches[o.Key] = n - 1;
            }
        }

        private void MesurerTailles(List<GroupeProcessus> groupes)
        {
            if (DateTime.Now < _prochainPalier) return;
            _prochainPalier = DateTime.Now.AddMinutes(PALIER_TAILLE_MIN);
            foreach (GroupeProcessus g in groupes.Where(g => g.PriveeOctets >= TAILLE_SUIVIE_MIN_OCTETS))
            {
                double moyenne;
                int n;
                _appris.NbMesures.TryGetValue(g.Nom, out n);
                // Une grosse tâche est grosse par nature : sa taille ne dit rien d'une anomalie.
                if (EstGrosseTache(g.Nom)) continue;
                _appris.TailleHabituelle[g.Nom] = _appris.TailleHabituelle.TryGetValue(g.Nom, out moyenne)
                    ? moyenne + LISSAGE * (g.PriveeOctets - moyenne)
                    : g.PriveeOctets;
                _appris.NbMesures[g.Nom] = n + 1;
            }
        }

        /// <summary>Applis bien plus grosses que d'habitude, la plus anormale en premier.
        /// habituel reçoit la taille habituelle de chacune, dans le même ordre.</summary>
        public List<GroupeProcessus> Inhabituelles(List<GroupeProcessus> groupes, out List<long> habituel)
        {
            List<KeyValuePair<GroupeProcessus, long>> trouvees = new List<KeyValuePair<GroupeProcessus, long>>();
            foreach (GroupeProcessus g in groupes)
            {
                double moyenne;
                int n;
                if (EstGrosseTache(g.Nom) || !_appris.TailleHabituelle.TryGetValue(g.Nom, out moyenne)) continue;
                if (!_appris.NbMesures.TryGetValue(g.Nom, out n) || n < MESURES_AVANT_JUGEMENT) continue;
                if (g.PriveeOctets > FACTEUR_INHABITUEL * moyenne + MARGE_INHABITUEL_OCTETS)
                    trouvees.Add(new KeyValuePair<GroupeProcessus, long>(g, (long)moyenne));
            }
            trouvees = trouvees.OrderByDescending(p => p.Key.PriveeOctets - p.Value).ToList();
            habituel = trouvees.Select(p => p.Value).ToList();
            return trouvees.Select(p => p.Key).ToList();
        }

        /// <summary>Écrit ce qui est appris. Appelé toutes les 30 min et quand RamWatch quitte.</summary>
        public void Enregistrer()
        {
            _prochainEnregistrement = DateTime.Now.AddMinutes(ENREGISTREMENT_MIN);
            try
            {
                Directory.CreateDirectory(Reglages.Dossier);
                File.WriteAllText(Chemin, new JavaScriptSerializer().Serialize(_appris), new UTF8Encoding(false));
            }
            catch (IOException) { }                 // on réessaiera dans 30 min
            catch (UnauthorizedAccessException) { }
        }

        // Fichier absent ou illisible : on repart de zéro, l'apprentissage se refait seul.
        private static Apprentissage Charger()
        {
            try
            {
                if (!File.Exists(Chemin)) return new Apprentissage();
                Apprentissage lu = new JavaScriptSerializer().Deserialize<Apprentissage>(File.ReadAllText(Chemin, Encoding.UTF8));
                Apprentissage a = new Apprentissage();
                Copier(lu.GrossesTaches, a.GrossesTaches);
                Copier(lu.GrossesTachesOctets, a.GrossesTachesOctets);
                Copier(lu.TailleHabituelle, a.TailleHabituelle);
                Copier(lu.NbMesures, a.NbMesures);
                return a;
            }
            catch (ArgumentException) { return new Apprentissage(); }
            catch (InvalidOperationException) { return new Apprentissage(); }
            catch (IOException) { return new Apprentissage(); }
        }

        // Le désérialiseur crée des dictionnaires sensibles à la casse : on recopie dans les nôtres.
        private static void Copier<T>(Dictionary<string, T> source, Dictionary<string, T> cible)
        {
            if (source == null) return;
            foreach (KeyValuePair<string, T> p in source) cible[p.Key] = p.Value;
        }
    }
}
