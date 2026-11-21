// Historique pour le bilan (cahier § 5.8) : une mesure par minute et chaque gain obtenu,
// gardés 7 jours dans %APPDATA%\RamWatch\historique.csv.
//
// Honnêteté avant tout : un gain est dit « durable » seulement s'il ne revient pas tout seul
// (appli fermée, modèles déchargés, démon arrêté). Le dégonflage rend de la RAM que l'appli
// reprend dès qu'elle se réveille : il est noté à part, comme temporaire, et le bilan ne
// l'additionne jamais aux gains durables. C'est ce qui distingue RamWatch des « nettoyeurs ».
//
// Format, une ligne par événement, séparateur « ; » (retiré des libellés) :
//   M;date;commit %;RAM disponible %;commit octets;limite octets;plus grosse appli;ses octets;processeur %
//   (le processeur, moyenne de la minute, arrive en 0.9.0 : absent des lignes plus anciennes)
//   G;date;1 si durable;type;appli;octets

using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;

namespace RamWatch
{
    internal sealed class PointHistorique
    {
        public DateTime Quand;
        public int Commit, Disponible;
        public long CommitOctets, LimiteOctets;
        public string PlusGrosse;
        public long PlusGrosseOctets;
        public int Processeur = -1;   // -1 : mesure d'avant la 0.9.0
    }

    internal sealed class GainHistorique
    {
        public DateTime Quand;
        public bool Durable;
        public string Type, Appli;
        public long Octets;
    }

    internal static class Historique
    {
        public const int JOURS_CONSERVES = 7;      // public : Resume.cs résume les jours avant qu'ils quittent l'historique
        private const int INTERVALLE_MESURE_S = 60; // assez fin pour voir un pic, 10 000 lignes par semaine
        private const string FORMAT_DATE = "yyyy-MM-ddTHH:mm:ss";
        public static readonly string Chemin = Path.Combine(Reglages.Dossier, "historique.csv");

        private static DateTime _prochaineMesure = DateTime.MinValue;

        /// <summary>Note l'état de la mémoire, la plus grosse appli et le processeur, une fois par minute.</summary>
        public static void Mesurer(EtatMemoire etat, List<GroupeProcessus> groupes, MesureProcesseur processeur)
        {
            if (Horloge.Maintenant() < _prochaineMesure || etat == null) return;
            _prochaineMesure = Horloge.Maintenant().AddSeconds(INTERVALLE_MESURE_S);
            GroupeProcessus plusGrosse = groupes.OrderByDescending(g => g.PriveeOctets).FirstOrDefault();
            Ajouter(string.Join(";", "M", Horloge.Maintenant().ToString(FORMAT_DATE, CultureInfo.InvariantCulture),
                etat.PourcentCommit, etat.PourcentDisponible, etat.CommitOctets, etat.LimiteCommitOctets,
                plusGrosse == null ? "" : Nettoyer(plusGrosse.Libelle), plusGrosse == null ? 0 : plusGrosse.PriveeOctets,
                processeur.MoyenneDepuisDernierAppel()));
        }

        /// <summary>Note un gain. durable : la mémoire ne revient pas d'elle-même (voir l'en-tête).</summary>
        public static void Gain(string type, string appli, long octets, bool durable)
        {
            if (octets <= 0) return;
            Ajouter(string.Join(";", "G", Horloge.Maintenant().ToString(FORMAT_DATE, CultureInfo.InvariantCulture),
                durable ? "1" : "0", Nettoyer(type), Nettoyer(appli), octets));
        }

        /// <summary>Retire ce qui a plus de 7 jours. Appelé au démarrage.</summary>
        public static void Purger()
        {
            if (!File.Exists(Chemin)) return;
            try
            {
                string limite = Horloge.Maintenant().AddDays(-JOURS_CONSERVES).ToString(FORMAT_DATE, CultureInfo.InvariantCulture);
                string[] lignes = File.ReadAllLines(Chemin, Encoding.UTF8);
                // « M;2026-11-13T… » : la date commence au 3e caractère et se compare comme du texte.
                string[] gardees = lignes.Where(l => l.Length > 2 && string.CompareOrdinal(l.Substring(2), limite) >= 0).ToArray();
                if (gardees.Length != lignes.Length) File.WriteAllLines(Chemin, gardees, new UTF8Encoding(false));
            }
            catch (IOException) { } // fichier momentanément pris : on purgera au prochain démarrage
        }

        /// <summary>Mesures et gains depuis une date, dans l'ordre du fichier (chronologique).</summary>
        public static void Lire(DateTime depuis, out List<PointHistorique> points, out List<GainHistorique> gains)
        {
            points = new List<PointHistorique>();
            gains = new List<GainHistorique>();
            if (!File.Exists(Chemin)) return;
            string[] lignes;
            try { lignes = File.ReadAllLines(Chemin, Encoding.UTF8); }
            catch (IOException) { return; }

            foreach (string ligne in lignes)
            {
                string[] c = ligne.Split(';');
                DateTime quand;
                if (c.Length < 2 || !DateTime.TryParseExact(c[1], FORMAT_DATE, CultureInfo.InvariantCulture, DateTimeStyles.None, out quand)) continue;
                if (quand < depuis) continue;
                // Une ligne abîmée (coupure pendant l'écriture) est ignorée, pas fatale.
                if (c[0] == "M" && c.Length >= 8)
                    points.Add(new PointHistorique
                    {
                        Quand = quand, Commit = Entier(c[2]), Disponible = Entier(c[3]),
                        CommitOctets = Long(c[4]), LimiteOctets = Long(c[5]), PlusGrosse = c[6], PlusGrosseOctets = Long(c[7]),
                        Processeur = c.Length >= 9 ? Entier(c[8]) : -1
                    });
                else if (c[0] == "G" && c.Length >= 6)
                    gains.Add(new GainHistorique { Quand = quand, Durable = c[2] == "1", Type = c[3], Appli = c[4], Octets = Long(c[5]) });
            }
        }

        private static void Ajouter(string ligne)
        {
            try
            {
                Directory.CreateDirectory(Reglages.Dossier);
                File.AppendAllText(Chemin, ligne + Environment.NewLine, new UTF8Encoding(false));
            }
            // Comme le journal : une ligne perdue ne doit jamais empêcher l'action elle-même.
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        private static string Nettoyer(string texte) { return (texte ?? "").Replace(';', ','); }

        private static int Entier(string s) { int v; return int.TryParse(s, out v) ? v : 0; }

        private static long Long(string s) { long v; return long.TryParse(s, out v) ? v : 0; }
    }
}
