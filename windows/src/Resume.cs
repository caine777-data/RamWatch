// Résumé quotidien de la mémoire (resume.csv) et avis « Assez de mémoire ? », pendant de resume.py.
//
// L'historique ne garde que 7 jours ; l'avis d'achat a besoin de plus de recul. Chaque jour terminé
// se résume donc en une ligne, gardée 90 jours dans %APPDATA%\RamWatch\resume.csv :
//   J;date;minutes mesurées;minutes au rouge;besoin octets;RAM installée octets
// Le besoin d'un jour est la mémoire engagée que l'on dépasse seulement 5 % du temps : un pic
// d'une minute ne doit pas faire conseiller une machine plus grosse. L'avis ne compte que le
// rouge (choix de Cédric, 2026-11-21) : l'orange prévient, le rouge gêne vraiment.

using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;

namespace RamWatch
{
    internal sealed class JourResume
    {
        public DateTime Jour;
        public int Minutes, MinutesRouge;
        public long BesoinOctets, InstalleeOctets;
    }

    /// <summary>Réponse à « Assez de mémoire ? » : un texte, et s'il recommande d'en avoir plus.</summary>
    internal sealed class AvisMemoire
    {
        public string Texte;
        public bool Recommande;
    }

    internal static class Resume
    {
        private const string FORMAT_JOUR = "yyyy-MM-dd";
        private const int JOURS_CONSERVES = 90;
        private const int JOURS_MIN_AVIS = 7;           // en dessous, une seule semaine chargée ferait tout l'avis
        private const int JOURS_AVIS = 30;              // recul de l'avis : un mois d'usage
        private const double CENTILE_BESOIN = 0.95;
        private const double MARGE_BESOIN = 1.2;        // 20 % de marge : l'usage grossit avec les mises à jour des applis
        private const int MANQUE_NEGLIGEABLE_MIN = 5;   // minutes au rouge par jour en dessous desquelles on ne conseille rien
        private const int MESURES_MIN_JOUR = 60;        // un jour avec moins d'une heure de mesures ne dit rien de l'usage
        private const double GO = 1024.0 * 1024 * 1024;
        private static readonly int[] TAILLES_GO = { 8, 16, 24, 32, 48, 64, 96, 128 };  // tailles vendues couramment

        public static readonly string Chemin = Path.Combine(Reglages.Dossier, "resume.csv");

        // --- Calcul --------------------------------------------------------------

        /// <summary>Résumé d'une journée à partir de ses mesures (au moins une). installeeOctets : la RAM de ce PC,
        /// que l'historique ne garde pas (sa « limite » est celle de la mémoire engagée, fichier d'échange compris).</summary>
        public static JourResume Resumer(DateTime jour, List<PointHistorique> points, ValeursSeuils seuils, long installeeOctets)
        {
            List<long> demandes = points.Select(p => p.CommitOctets).OrderBy(d => d).ToList();
            int rang = Math.Min(demandes.Count - 1, (int)Math.Ceiling(CENTILE_BESOIN * demandes.Count) - 1);
            return new JourResume
            {
                Jour = jour.Date, Minutes = points.Count,
                MinutesRouge = points.Count(p => Recits.NiveauPoint(p, seuils) == 2),
                BesoinOctets = demandes[rang], InstalleeOctets = installeeOctets
            };
        }

        /// <summary>Plus petite taille du commerce, en Go, qui couvre le besoin avec la marge.</summary>
        public static int TailleConseillee(long besoinOctets)
        {
            double voulu = besoinOctets * MARGE_BESOIN / GO;
            foreach (int t in TAILLES_GO) if (t >= voulu) return t;
            return TAILLES_GO[TAILLES_GO.Length - 1];
        }

        /// <summary>« Assez de mémoire ? » sur les 30 derniers jours résumés ; null avant 7 jours de recul.
        /// appareil : « ce PC » ; achat : « Au prochain achat ou ajout de mémoire ».</summary>
        public static AvisMemoire AvisDeMemoire(List<JourResume> jours, string appareil, string achat)
        {
            List<JourResume> tous = jours.Where(j => j.Minutes >= MESURES_MIN_JOUR).ToList();
            List<JourResume> utiles = tous.Skip(Math.Max(0, tous.Count - JOURS_AVIS)).ToList();
            if (utiles.Count < JOURS_MIN_AVIS) return null;
            int n = utiles.Count;
            double rougeParJour = utiles.Sum(j => (double)j.MinutesRouge) / n;
            long installee = utiles[n - 1].InstalleeOctets;
            if (installee <= 0) return null;            // RAM inconnue : rien de chiffré à dire
            long besoin = utiles.Max(j => j.BesoinOctets);
            string installeeTxt = (long)Math.Round(installee / GO) + " Go";
            string debut = "Sur les " + n + " derniers jours";
            TimeSpan moyenne = TimeSpan.FromMinutes(Math.Round(rougeParJour));

            if (rougeParJour < MANQUE_NEGLIGEABLE_MIN)
            {
                string manque0 = rougeParJour == 0 ? "la mémoire n'a jamais manqué"
                    : "la mémoire n'a manqué que " + Format.Duree(moyenne) + " par jour";
                return new AvisMemoire { Texte = debut + ", " + manque0 + ". " + installeeTxt + " suffisent pour votre usage.", Recommande = false };
            }

            string manque = debut + ", " + appareil + " a manqué de mémoire " + Format.Duree(moyenne) + " par jour en moyenne.";
            int conseillee = TailleConseillee(besoin);
            if (conseillee * GO <= installee)
                // Le besoin tient dans la RAM installée : ce sont des pics, pas un manque de fond.
                return new AvisMemoire
                {
                    Texte = manque + " Ce sont des pics courts : " + installeeTxt + " suffisent, "
                        + "fermer l'appli la plus lourde au bon moment règle le problème.",
                    Recommande = false
                };
            return new AvisMemoire
            {
                Texte = manque + " Vos applis demandent jusqu'à " + Format.Go(besoin) + " pour " + installeeTxt + " installés. "
                    + achat + ", visez " + conseillee + " Go.",
                Recommande = true
            };
        }

        /// <summary>RAM installée de ce PC, 0 si Windows ne répond pas.</summary>
        public static long RamInstallee()
        {
            try { return EtatMemoire.Lire().TotalPhysiqueOctets; }
            catch (Win32Exception) { return 0; }
        }

        // --- Fichier -------------------------------------------------------------

        /// <summary>Jours résumés, du plus ancien au plus récent.</summary>
        public static List<JourResume> Lire()
        {
            List<JourResume> jours = new List<JourResume>();
            if (!File.Exists(Chemin)) return jours;
            string[] lignes;
            try { lignes = File.ReadAllLines(Chemin, Encoding.UTF8); }
            catch (IOException) { return jours; }
            foreach (string ligne in lignes)
            {
                string[] c = ligne.Split(';');
                DateTime jour;
                int minutes, rouge;
                long besoin, installee;
                // Ligne abîmée : ignorée, comme dans l'historique.
                if (c.Length < 6 || c[0] != "J"
                    || !DateTime.TryParseExact(c[1], FORMAT_JOUR, CultureInfo.InvariantCulture, DateTimeStyles.None, out jour)
                    || !int.TryParse(c[2], out minutes) || !int.TryParse(c[3], out rouge)
                    || !long.TryParse(c[4], out besoin) || !long.TryParse(c[5], out installee)) continue;
                jours.Add(new JourResume { Jour = jour, Minutes = minutes, MinutesRouge = rouge, BesoinOctets = besoin, InstalleeOctets = installee });
            }
            return jours.OrderBy(j => j.Jour).ToList();
        }

        /// <summary>Résume chaque jour terminé de l'historique qui ne l'est pas encore, puis purge au-delà de 90 jours.
        /// Appelé au démarrage (avant la purge de l'historique) et à chaque changement de jour : l'historique couvre
        /// 7 jours, un arrêt de RamWatch de moins d'une semaine ne perd donc aucun jour.</summary>
        public static void MettreAJour(ValeursSeuils seuils, DateTime maintenant, long installeeOctets)
        {
            List<JourResume> existants = Lire();
            HashSet<DateTime> deja = new HashSet<DateTime>(existants.Select(j => j.Jour));
            DateTime aujourdhui = maintenant.Date;
            List<PointHistorique> points;
            List<GainHistorique> gains;
            Historique.Lire(maintenant.AddDays(-Historique.JOURS_CONSERVES), out points, out gains);
            // Le plus vieux jour de l'historique est entamé par la purge : il serait résumé à moitié.
            DateTime plusVieux = maintenant.AddDays(-Historique.JOURS_CONSERVES).Date;
            List<JourResume> nouveaux = points
                .Where(p => p.Quand.Date > plusVieux && p.Quand.Date < aujourdhui && !deja.Contains(p.Quand.Date))
                .GroupBy(p => p.Quand.Date).OrderBy(g => g.Key)
                .Select(g => Resumer(g.Key, g.ToList(), seuils, installeeOctets)).ToList();
            DateTime limite = aujourdhui.AddDays(-JOURS_CONSERVES);
            List<JourResume> gardes = existants.Concat(nouveaux).Where(j => j.Jour >= limite).OrderBy(j => j.Jour).ToList();
            if (nouveaux.Count == 0 && gardes.Count == existants.Count) return;
            try
            {
                Directory.CreateDirectory(Reglages.Dossier);
                string[] lignes = gardes.Select(j => string.Join(";", "J", j.Jour.ToString(FORMAT_JOUR, CultureInfo.InvariantCulture),
                    j.Minutes, j.MinutesRouge, j.BesoinOctets, j.InstalleeOctets)).ToArray();
                // Écrit à côté puis recopié : une coupure en pleine écriture ne laisse pas un fichier tronqué.
                string temporaire = Chemin + ".tmp";
                File.WriteAllLines(temporaire, lignes, new UTF8Encoding(false));
                File.Copy(temporaire, Chemin, true);
                File.Delete(temporaire);
            }
            // Comme le journal : le résumé est un confort, il ne doit jamais empêcher RamWatch de démarrer.
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }
}
