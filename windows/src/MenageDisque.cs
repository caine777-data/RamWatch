// Ménage du disque (cahier § 5.15) : ce qui peut partir sans risque, mesuré, puis libéré.
//
// Règle d'or du cadrage : RamWatch ne supprime LUI-MÊME que la corbeille et les fichiers
// temporaires de plus de 7 jours, et seulement après l'accord de l'utilisateur. Les caches de pip
// et de npm se vident par leur propre outil (il sait ce qui est sûr) ; les mises à jour de Windows
// par les Paramètres (droits d'administrateur gérés par Windows) ; les vieux téléchargements, par
// l'utilisateur lui-même : RamWatch ouvre le dossier et ne touche à rien.
//
// La place récupérée est mesurée, jamais estimée : octets réellement supprimés pour les
// temporaires, taille avant et après pour les caches et la corbeille.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;

namespace RamWatch
{
    internal enum ActionMenage { RamWatchSupprime, OutilOfficiel, Parametres, OuvrirDossier }

    internal sealed class CategorieMenage
    {
        public string Id, Nom, Explication, Bouton, Dossier;
        public ActionMenage Action;
        public long Octets = -1;   // -1 : taille que seul Windows connaît (« à voir »)
    }

    internal static class MenageDisque
    {
        public const int JOURS_TEMPORAIRES = 7, JOURS_TELECHARGEMENTS = 90;

        // --- Mesure (fil d'arrière-plan de la page) -------------------------------------------

        /// <summary>Les catégories présentes sur ce PC, avec leur poids. Une catégorie vide ou absente
        /// (pas de pip, corbeille déjà vide) n'est pas proposée.</summary>
        public static List<CategorieMenage> Mesurer()
        {
            DateTime maintenant = Horloge.Maintenant();
            string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            List<CategorieMenage> liste = new List<CategorieMenage>();

            liste.Add(new CategorieMenage { Id = "corbeille", Nom = "Corbeille", Explication = "Fichiers déjà supprimés, gardés au cas où.",
                Bouton = "Vider…", Action = ActionMenage.RamWatchSupprime, Octets = TailleCorbeille() });
            string temp = Path.GetTempPath();
            liste.Add(new CategorieMenage { Id = "temporaires", Nom = "Fichiers temporaires anciens",
                Explication = "Laissés par des installations et des applis, plus de " + JOURS_TEMPORAIRES + " jours.",
                Bouton = "Supprimer…", Action = ActionMenage.RamWatchSupprime, Dossier = temp,
                Octets = Taille(temp, maintenant.AddDays(-JOURS_TEMPORAIRES)) });
            liste.Add(new CategorieMenage { Id = "pip", Nom = "Cache de pip", Explication = "Paquets Python déjà installés ; retéléchargés si besoin.",
                Bouton = "Vider avec pip", Action = ActionMenage.OutilOfficiel, Dossier = Path.Combine(local, @"pip\cache") });
            liste.Add(new CategorieMenage { Id = "npm", Nom = "Cache de npm", Explication = "Paquets JavaScript déjà installés ; retéléchargés si besoin.",
                Bouton = "Vider avec npm", Action = ActionMenage.OutilOfficiel, Dossier = Path.Combine(local, "npm-cache") });
            liste.Add(new CategorieMenage { Id = "windows", Nom = "Anciennes mises à jour de Windows",
                Explication = "Windows les nettoie lui-même depuis ses Paramètres.", Bouton = "Paramètres…", Action = ActionMenage.Parametres });
            string telechargements = DossierTelechargements();
            liste.Add(new CategorieMenage { Id = "telechargements", Nom = "Téléchargements de plus de " + JOURS_TELECHARGEMENTS + " jours",
                Explication = "À trier vous-même : RamWatch ne touche pas à vos fichiers.", Bouton = "Ouvrir le dossier",
                Action = ActionMenage.OuvrirDossier, Dossier = telechargements,
                Octets = Taille(telechargements, maintenant.AddDays(-JOURS_TELECHARGEMENTS)) });

            foreach (CategorieMenage c in liste.Where(c => c.Action == ActionMenage.OutilOfficiel))
                c.Octets = Directory.Exists(c.Dossier) ? Taille(c.Dossier, DateTime.MaxValue) : 0;
            return liste.Where(c => c.Octets != 0).ToList();
        }

        /// <summary>Octets des fichiers de dossier (sous-dossiers compris) modifiés et créés avant
        /// avant. Les jonctions ne sont pas suivies, les fichiers dans le nuage pas comptés.</summary>
        public static long Taille(string dossier, DateTime avant)
        {
            long total = 0;
            foreach (FileInfo f in Fichiers(dossier))
                if (Ancien(f, avant)) total += f.Length;
            return total;
        }

        // Un fichier téléchargé garde parfois la date de modification du serveur : la date de
        // création, elle, est celle de son arrivée sur ce PC. Il faut que les deux soient anciennes.
        private static bool Ancien(FileInfo f, DateTime avant)
        {
            return f.LastWriteTime < avant && f.CreationTime < avant;
        }

        private static IEnumerable<FileInfo> Fichiers(string racine)
        {
            if (string.IsNullOrEmpty(racine) || !Directory.Exists(racine)) yield break;
            Stack<DirectoryInfo> pile = new Stack<DirectoryInfo>();
            pile.Push(new DirectoryInfo(racine));
            while (pile.Count > 0)
            {
                DirectoryInfo dossier = pile.Pop();
                FileSystemInfo[] contenu;
                try { contenu = dossier.GetFileSystemInfos(); }
                catch (UnauthorizedAccessException) { continue; }
                catch (IOException) { continue; }
                foreach (FileSystemInfo info in contenu)
                {
                    // Jamais de jonction ni de lien : dans %TEMP%, l'une d'elles pourrait mener à
                    // des fichiers qui ne sont pas temporaires du tout.
                    if ((info.Attributes & FileAttributes.ReparsePoint) != 0) continue;
                    DirectoryInfo sous = info as DirectoryInfo;
                    if (sous != null) pile.Push(sous);
                    else if ((info.Attributes & FileAttributes.Offline) == 0) yield return (FileInfo)info;
                }
            }
        }

        // --- Actions --------------------------------------------------------------------------

        /// <summary>Exécute l'action d'une catégorie (après confirmation de la page pour les deux
        /// suppressions). Rend la place récupérée en octets, 0 si rien, -1 si l'outil manque.</summary>
        public static long Executer(CategorieMenage c)
        {
            long gain;
            switch (c.Id)
            {
                case "corbeille": gain = ViderCorbeille(); break;
                case "temporaires": gain = SupprimerAnciens(c.Dossier, Horloge.Maintenant().AddDays(-JOURS_TEMPORAIRES)); break;
                case "pip": gain = LancerOutil("python", "-m pip cache purge", c.Dossier); break;
                case "npm": gain = LancerOutil("cmd.exe", "/c npm cache clean --force", c.Dossier); break;
                case "windows": Ouvrir("ms-settings:storagerecommendations"); return 0;
                default: Ouvrir(c.Dossier); return 0;
            }
            if (gain > 0)
            {
                VeilleurDisque.NoterRecupere(c.Id, gain);
                Journal.Ecrire("Ménage du disque", c.Nom, Format.Taille(gain) + " récupérés");
            }
            return gain;
        }

        /// <summary>Supprime les fichiers de dossier plus anciens que avant, puis les sous-dossiers
        /// devenus vides. Un fichier ouvert par une appli est laissé (l'appli s'en sert encore).
        /// Rend les octets réellement supprimés.</summary>
        public static long SupprimerAnciens(string dossier, DateTime avant)
        {
            long supprimes = 0;
            foreach (FileInfo f in Fichiers(dossier).ToList())
            {
                if (!Ancien(f, avant)) continue;
                long taille = f.Length;
                try { f.Delete(); supprimes += taille; }
                catch (IOException) { }                    // verrouillé : en usage
                catch (UnauthorizedAccessException) { }    // lecture seule ou à un autre compte
            }
            // Les dossiers vides, du plus profond au moins profond ; jamais le dossier racine lui-même.
            if (Directory.Exists(dossier))
            {
                List<string> sous;
                try { sous = Directory.GetDirectories(dossier, "*", SearchOption.AllDirectories).ToList(); }
                catch (UnauthorizedAccessException) { sous = new List<string>(); }
                catch (IOException) { sous = new List<string>(); }
                foreach (string s in sous.OrderByDescending(s => s.Length))
                {
                    try
                    {
                        DirectoryInfo d = new DirectoryInfo(s);
                        if ((d.Attributes & FileAttributes.ReparsePoint) == 0 && d.CreationTime < avant && !d.EnumerateFileSystemInfos().Any())
                            d.Delete();
                    }
                    catch (IOException) { }
                    catch (UnauthorizedAccessException) { }
                }
            }
            return supprimes;
        }

        // L'outil de l'écosystème vide son propre cache : le gain est la taille avant moins après.
        private static long LancerOutil(string exe, string arguments, string cache)
        {
            long avant = Taille(cache, DateTime.MaxValue);
            try
            {
                using (Process p = Process.Start(new ProcessStartInfo(exe, arguments) { CreateNoWindow = true, UseShellExecute = false, WindowStyle = ProcessWindowStyle.Hidden }))
                    if (!p.WaitForExit(120000)) return 0;
            }
            catch (System.ComponentModel.Win32Exception) { return -1; }   // python ou npm absent du PATH
            return Math.Max(0, avant - Taille(cache, DateTime.MaxValue));
        }

        private static void Ouvrir(string cible)
        {
            try { Process.Start(new ProcessStartInfo(cible) { UseShellExecute = true }); }
            catch (Exception ex) { Journal.Ecrire("Ménage du disque", "", "ouverture impossible de " + cible + " : " + ex.Message); }
        }

        // --- Corbeille et dossier Téléchargements (API du Shell) -------------------------------

        // Alignement naturel (8 octets en 64 bits, comme shellapi.h) : RamWatch tourne en 64 bits.
        [StructLayout(LayoutKind.Sequential)]
        private struct SHQUERYRBINFO { public int cbSize; public long i64Size, i64NumItems; }

        [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
        private static extern int SHQueryRecycleBin(string racine, ref SHQUERYRBINFO infos);

        [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
        private static extern int SHEmptyRecycleBin(IntPtr fenetre, string racine, int options);
        private const int SHERB_NOCONFIRMATION = 1, SHERB_NOPROGRESSUI = 2, SHERB_NOSOUND = 4;

        [DllImport("shell32.dll")]
        private static extern int SHGetKnownFolderPath([MarshalAs(UnmanagedType.LPStruct)] Guid id, int options, IntPtr jeton, out IntPtr chemin);
        private static readonly Guid FOLDERID_Downloads = new Guid("374DE290-123F-4565-9164-39C4925E467B");

        /// <summary>Taille de toutes les corbeilles (tous les disques).</summary>
        public static long TailleCorbeille()
        {
            SHQUERYRBINFO infos = new SHQUERYRBINFO { cbSize = Marshal.SizeOf(typeof(SHQUERYRBINFO)) };
            return SHQueryRecycleBin(null, ref infos) == 0 ? infos.i64Size : 0;
        }

        // RamWatch a déjà demandé confirmation : pas de seconde boîte de Windows.
        private static long ViderCorbeille()
        {
            long avant = TailleCorbeille();
            SHEmptyRecycleBin(IntPtr.Zero, null, SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND);
            return Math.Max(0, avant - TailleCorbeille());
        }

        // Le dossier Téléchargements peut avoir été déplacé (autre disque) : on demande au Shell.
        private static string DossierTelechargements()
        {
            IntPtr chemin;
            if (SHGetKnownFolderPath(FOLDERID_Downloads, 0, IntPtr.Zero, out chemin) != 0)
                return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Downloads");
            try { return Marshal.PtrToStringUni(chemin); }
            finally { Marshal.FreeCoTaskMem(chemin); }
        }
    }
}
