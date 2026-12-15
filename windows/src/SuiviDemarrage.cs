// Mesure du démarrage (cahier § 5.14, Windows 0.14.0), faite par RamWatch lui-même.
//
// RamWatch démarre avec la session : il connaît l'heure d'ouverture de session (lancement de
// l'Explorateur de cette session) et suit le PC jusqu'à ce qu'il soit « calme » (processeur sous
// 15 % et disque sous 20 % pendant 10 s). Ce temps est celui d'un PC utilisable, pas le démarrage
// complet depuis le BIOS : la page le dit. Aucun journal système, aucun droit d'administrateur.
//
// Pendant les 2 premières minutes, le coût de chaque appli (mémoire, processeur moyen) est noté :
// c'est lui qu'affiche la page Démarrage pour chaque entrée. Si RamWatch a été lancé à la main
// longtemps après l'ouverture de session, rien n'est mesuré : on garde la mesure précédente.
//
// Fichier demarrage.json : les 30 derniers démarrages, les coûts du dernier, les entrées coupées
// depuis RamWatch (pour le bilan « gagné depuis »), et la dernière fois que RamWatch a vu tourner
// chaque dossier d'appli (pour ne jamais dire « dormante » une appli qu'il a vue servir).

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Web.Script.Serialization;

namespace RamWatch
{
    internal sealed class MesureDemarrage
    {
        public DateTime Date;        // ouverture de session
        public int Secondes;         // jusqu'au calme ; -1 si le PC n'a pas été calme en 10 min
    }

    internal sealed class CoutDemarrage
    {
        public long Octets;          // mémoire privée à la fin de la fenêtre de mesure
        public double Processeur;    // occupation moyenne, en % de tout le processeur
    }

    internal sealed class Desactivation
    {
        public string Cle, Libelle;
        public DateTime Date;
        public long Octets;          // coût mesuré au moment de couper : la mémoire rendue
    }

    internal sealed class DonneesDemarrage
    {
        public List<MesureDemarrage> Demarrages = new List<MesureDemarrage>();
        public Dictionary<string, CoutDemarrage> Couts = new Dictionary<string, CoutDemarrage>();   // par nom de groupe
        public DateTime DateCouts;
        public List<Desactivation> Desactivations = new List<Desactivation>();
        public Dictionary<string, DateTime> Vues = new Dictionary<string, DateTime>(StringComparer.OrdinalIgnoreCase);
        public DateTime TemoinDepuis;   // premier lancement de RamWatch 0.14 : depuis quand il note les applis vues               // dossier d'exe → dernière vue
    }

    /// <summary>Bilan « gagné depuis » : ce qu'a rendu la dernière entrée coupée depuis RamWatch.</summary>
    internal sealed class GainDemarrage
    {
        public string Libelle;
        public long Octets;
        public int Secondes;         // 0 si le démarrage n'a pas raccourci (ou pas encore assez de mesures)
    }

    internal sealed class SuiviDemarrage
    {
        public const int NB_DEMARRAGES = 30;
        public const int FENETRE_COUTS_S = 120;          // coûts relevés sur les 2 premières minutes
        public const int CALME_PROCESSEUR = 15, CALME_DISQUE = 20;
        public const int CALME_DUREE_S = 10;
        public const int ABANDON_S = 600;                // pas calme en 10 min : « plus de 10 min »
        public const int RETARD_MAX_S = 180;             // RamWatch lancé plus tard : ce n'était pas un démarrage
        private const int VUES_JOURS = 180;
        private static readonly TimeSpan ECRITURE_VUES = TimeSpan.FromHours(1);

        public static readonly string Chemin = Path.Combine(Reglages.Dossier, "demarrage.json");

        private readonly DonneesDemarrage _donnees;
        private readonly DateTime _ouverture;            // ouverture de session, ou MinValue si pas de mesure
        private bool _mesureEnCours, _coutsFaits;
        private DateTime? _calmeDepuis;
        private int _secondes = -2;                      // -2 : pas encore trouvé
        private readonly Dictionary<string, double> _sommeCoeurs = new Dictionary<string, double>();
        private readonly Dictionary<string, long> _octets = new Dictionary<string, long>();
        private int _nbEchantillons;
        private DateTime _ecritureVues = DateTime.MinValue;
        private bool _vuesModifiees;

        public SuiviDemarrage() : this(OuvertureDeSession(), Horloge.Maintenant()) { }

        /// <summary>ouverture : heure d'ouverture de session ; MinValue si inconnue.</summary>
        public SuiviDemarrage(DateTime ouverture, DateTime maintenant)
        {
            _donnees = Charger();
            if (_donnees.TemoinDepuis == DateTime.MinValue) _donnees.TemoinDepuis = maintenant;
            _ouverture = ouverture;
            _mesureEnCours = ouverture != DateTime.MinValue && (maintenant - ouverture).TotalSeconds <= RETARD_MAX_S;
        }

        public DonneesDemarrage Donnees { get { return _donnees; } }
        public bool MesureEnCours { get { return _mesureEnCours; } }

        /// <summary>Un relevé (toutes les 5 s). disque : % d'occupation du disque le plus chargé, -1 si inconnu.</summary>
        public void Relever(int processeur, double disque, List<GroupeProcessus> groupes, bool groupesFrais)
        {
            DateTime maintenant = Horloge.Maintenant();
            if (groupesFrais && groupes != null) NoterVues(groupes, maintenant);
            if (!_mesureEnCours) return;
            double ecoule = (maintenant - _ouverture).TotalSeconds;

            // Coûts : moyenne du processeur et dernière mémoire vue, par appli, sur la fenêtre.
            if (!_coutsFaits && groupesFrais && groupes != null && ecoule <= FENETRE_COUTS_S)
            {
                _nbEchantillons++;
                foreach (GroupeProcessus g in groupes)
                {
                    double somme;
                    _sommeCoeurs.TryGetValue(g.Nom, out somme);
                    _sommeCoeurs[g.Nom] = somme + g.Coeurs;
                    _octets[g.Nom] = g.PriveeOctets;
                }
            }
            if (!_coutsFaits && ecoule > FENETRE_COUTS_S) FinirCouts(maintenant);

            // Calme : processeur et disque bas, tenus 10 s. Un disque inconnu ne retient pas la mesure.
            if (_secondes == -2)
            {
                bool calme = processeur < CALME_PROCESSEUR && (disque < 0 || disque < CALME_DISQUE);
                if (!calme) _calmeDepuis = null;
                else if (_calmeDepuis == null) _calmeDepuis = maintenant;
                if (_calmeDepuis.HasValue && (maintenant - _calmeDepuis.Value).TotalSeconds >= CALME_DUREE_S)
                    _secondes = Math.Max(0, (int)Math.Round((_calmeDepuis.Value - _ouverture).TotalSeconds));
                else if (ecoule > ABANDON_S) _secondes = -1;
            }

            if (_secondes != -2 && _coutsFaits)
            {
                _mesureEnCours = false;
                _donnees.Demarrages.Add(new MesureDemarrage { Date = _ouverture, Secondes = _secondes });
                if (_donnees.Demarrages.Count > NB_DEMARRAGES) _donnees.Demarrages.RemoveRange(0, _donnees.Demarrages.Count - NB_DEMARRAGES);
                Journal.Ecrire("Démarrage", "Windows", _secondes < 0 ? "PC pas encore calme après 10 min" : "PC utilisable en " + _secondes + " s");
                Enregistrer();
            }
        }

        private void FinirCouts(DateTime maintenant)
        {
            _coutsFaits = true;
            if (_nbEchantillons == 0) return;   // aucun échantillon frais : on garde les coûts précédents
            _donnees.Couts = _octets.ToDictionary(kv => kv.Key, kv => new CoutDemarrage
            {
                Octets = kv.Value,
                Processeur = 100.0 * _sommeCoeurs[kv.Key] / _nbEchantillons / Environment.ProcessorCount,
            });
            _donnees.DateCouts = maintenant;
        }

        /// <summary>Note qu'une entrée vient d'être coupée depuis RamWatch, avec ce qu'elle coûtait.</summary>
        public void NoterDesactivation(EntreeDemarrage e, long octets)
        {
            _donnees.Desactivations.RemoveAll(d => d.Cle == e.Cle);
            _donnees.Desactivations.Add(new Desactivation { Cle = e.Cle, Libelle = e.Libelle, Date = Horloge.Maintenant(), Octets = octets });
            Enregistrer();
        }

        /// <summary>Une entrée remise au démarrage n'a plus rien rendu.</summary>
        public void NoterReactivation(EntreeDemarrage e)
        {
            if (_donnees.Desactivations.RemoveAll(d => d.Cle == e.Cle) > 0) Enregistrer();
        }

        // --- Règles pures (testées) --------------------------------------------------------

        /// <summary>Gain de la dernière coupure suivie d'au moins un démarrage mesuré, ou null.
        /// Les secondes comparent la moyenne des démarrages d'avant (10 au plus) à ceux d'après.</summary>
        public static GainDemarrage Gain(DonneesDemarrage d)
        {
            Desactivation derniere = d.Desactivations.OrderByDescending(x => x.Date).FirstOrDefault();
            if (derniere == null) return null;
            List<int> avant = d.Demarrages.Where(m => m.Date < derniere.Date && m.Secondes >= 0).Select(m => m.Secondes).ToList();
            List<int> apres = d.Demarrages.Where(m => m.Date > derniere.Date && m.Secondes >= 0).Select(m => m.Secondes).ToList();
            if (apres.Count == 0) return null;   // pas encore redémarré : rien de constaté
            int secondes = avant.Count == 0 ? 0 : (int)Math.Round(avant.Skip(Math.Max(0, avant.Count - 10)).Average() - apres.Average());
            return new GainDemarrage { Libelle = derniere.Libelle, Octets = derniere.Octets, Secondes = Math.Max(0, secondes) };
        }

        /// <summary>Niveau lisible du processeur moyen pendant le démarrage.</summary>
        public static string NiveauProcesseur(double pourcent)
        {
            return pourcent >= 8 ? "élevé" : pourcent >= 2 ? "moyen" : "faible";
        }

        // --- Vues des applis --------------------------------------------------------------

        /// <summary>Dernière fois que RamWatch a vu tourner un exe de ce dossier (ou d'un sous-dossier).</summary>
        public DateTime DerniereVue(string dossier)
        {
            DateTime vue = DateTime.MinValue;
            foreach (KeyValuePair<string, DateTime> kv in _donnees.Vues)
                if (kv.Key.StartsWith(dossier, StringComparison.OrdinalIgnoreCase) && kv.Value > vue) vue = kv.Value;
            return vue;
        }

        private void NoterVues(List<GroupeProcessus> groupes, DateTime maintenant)
        {
            foreach (GroupeProcessus g in groupes)
            {
                if (string.IsNullOrEmpty(g.Chemin)) continue;
                string dossier = Path.GetDirectoryName(g.Chemin);
                if (string.IsNullOrEmpty(dossier)) continue;
                DateTime avant;
                if (_donnees.Vues.TryGetValue(dossier, out avant) && avant.Date == maintenant.Date) continue;
                _donnees.Vues[dossier] = maintenant;
                _vuesModifiees = true;
            }
            // Une écriture par heure au plus : un jour de précision suffit pour un seuil de 90 jours.
            if (_vuesModifiees && maintenant - _ecritureVues >= ECRITURE_VUES)
            {
                foreach (string vieux in _donnees.Vues.Where(kv => (maintenant - kv.Value).TotalDays > VUES_JOURS).Select(kv => kv.Key).ToList())
                    _donnees.Vues.Remove(vieux);
                _ecritureVues = maintenant;
                _vuesModifiees = false;
                Enregistrer();
            }
        }

        // --- Fichier -----------------------------------------------------------------------

        private static DonneesDemarrage Charger()
        {
            try
            {
                if (!File.Exists(Chemin)) return new DonneesDemarrage();
                DonneesDemarrage lues = new JavaScriptSerializer().Deserialize<DonneesDemarrage>(File.ReadAllText(Chemin, Encoding.UTF8));
                if (lues == null) return new DonneesDemarrage();
                // JavaScriptSerializer relit les dates en temps universel : on les remet à l'heure locale,
                // sinon les comparaisons avec Horloge.Maintenant() seraient décalées d'une ou deux heures.
                if (lues.Demarrages == null) lues.Demarrages = new List<MesureDemarrage>();
                if (lues.Desactivations == null) lues.Desactivations = new List<Desactivation>();
                if (lues.Couts == null) lues.Couts = new Dictionary<string, CoutDemarrage>();
                if (lues.Vues == null) lues.Vues = new Dictionary<string, DateTime>();
                foreach (MesureDemarrage m in lues.Demarrages) m.Date = Local(m.Date);
                foreach (Desactivation d in lues.Desactivations) d.Date = Local(d.Date);
                lues.DateCouts = Local(lues.DateCouts);
                lues.TemoinDepuis = Local(lues.TemoinDepuis);
                lues.Vues = lues.Vues.ToDictionary(kv => kv.Key, kv => Local(kv.Value), StringComparer.OrdinalIgnoreCase);
                return lues;
            }
            catch (Exception ex)
            {
                // Fichier abîmé : on repart de zéro plutôt que d'empêcher RamWatch de démarrer.
                if (!(ex is IOException || ex is ArgumentException || ex is InvalidOperationException || ex is UnauthorizedAccessException)) throw;
                return new DonneesDemarrage();
            }
        }

        private static DateTime Local(DateTime d)
        {
            return d.Kind == DateTimeKind.Utc ? d.ToLocalTime() : d;
        }

        private void Enregistrer()
        {
            try
            {
                Directory.CreateDirectory(Reglages.Dossier);
                string temporaire = Chemin + ".tmp";
                File.WriteAllText(temporaire, new JavaScriptSerializer().Serialize(_donnees), new UTF8Encoding(false));
                if (File.Exists(Chemin)) File.Replace(temporaire, Chemin, null); else File.Move(temporaire, Chemin);
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        // Ouverture de session : lancement de l'Explorateur de la session de RamWatch.
        private static DateTime OuvertureDeSession()
        {
            int session = Process.GetCurrentProcess().SessionId;
            DateTime ouverture = DateTime.MinValue;
            foreach (Process p in Process.GetProcessesByName("explorer"))
            {
                try
                {
                    if (p.SessionId == session && (ouverture == DateTime.MinValue || p.StartTime < ouverture)) ouverture = p.StartTime;
                }
                catch (InvalidOperationException) { }
                catch (System.ComponentModel.Win32Exception) { }
                finally { p.Dispose(); }
            }
            return ouverture;
        }
    }
}
