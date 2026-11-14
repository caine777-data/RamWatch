// Journal des actions de RamWatch : chaque dégonflage, fermeture ou décision,
// avec l'heure et la raison, pour savoir après coup ce qui a été fait.
// Fichier texte lisible (%APPDATA%\RamWatch\journal.txt), conservé 30 jours.

using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;

namespace RamWatch
{
    internal static class Journal
    {
        private const int JOURS_CONSERVES = 30;
        private const string FORMAT_DATE = "yyyy-MM-dd HH:mm:ss";
        public static readonly string Chemin = Path.Combine(Reglages.Dossier, "journal.txt");

        /// <summary>Ajoute une ligne : « 2026-11-07 10:12:03  Fermeture   Claude : 10,5 Go, … ».</summary>
        public static void Ecrire(string action, string appli, string detail)
        {
            string ligne = Horloge.Maintenant().ToString(FORMAT_DATE) + "  " + action.PadRight(14) + appli
                + (string.IsNullOrEmpty(detail) ? "" : " : " + detail);
            try
            {
                Directory.CreateDirectory(Reglages.Dossier);
                File.AppendAllText(Chemin, ligne + Environment.NewLine, new UTF8Encoding(true));
            }
            // Un journal momentanément verrouillé (ouvert dans un éditeur qui le bloque)
            // ne doit pas empêcher l'action elle-même : on perd la ligne, pas l'appli.
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        /// <summary>Retire les lignes de plus de 30 jours. Appelé au démarrage.</summary>
        public static void Purger()
        {
            if (!File.Exists(Chemin)) return;
            string limite = Horloge.Maintenant().AddDays(-JOURS_CONSERVES).ToString(FORMAT_DATE);
            string[] lignes = File.ReadAllLines(Chemin, Encoding.UTF8);
            // Les dates au format ISO se comparent comme du texte.
            string[] gardees = lignes.Where(l => string.CompareOrdinal(l, limite) >= 0).ToArray();
            if (gardees.Length != lignes.Length) File.WriteAllLines(Chemin, gardees, new UTF8Encoding(true));
        }

        /// <summary>Les dernières lignes, la plus récente en premier, pour l'aperçu du panneau.</summary>
        public static string[] DernieresLignes(int nombre)
        {
            if (!File.Exists(Chemin)) return new string[0];
            try { return File.ReadAllLines(Chemin, Encoding.UTF8).Reverse().Take(nombre).ToArray(); }
            catch (IOException) { return new string[0]; } // fichier en cours d'écriture : aperçu vide ce tour-ci
        }

        public static void Ouvrir()
        {
            if (!File.Exists(Chemin)) Ecrire("Journal", "RamWatch", "création du journal");
            Process.Start(Chemin);
        }
    }
}
