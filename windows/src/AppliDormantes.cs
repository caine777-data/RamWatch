// Applis installées que vous n'ouvrez plus (cahier § 5.14, Windows 0.14.0).
//
// Une appli est « dormante » si personne ne l'a ouverte depuis 90 jours, d'après deux témoins :
// - le compteur d'usage que tient l'Explorateur (UserAssist, registre de l'utilisateur, lecture seule) ;
// - les relevés de RamWatch lui-même (SuiviDemarrage.DerniereVue) : une appli vue en train de tourner
//   dans les 90 derniers jours n'est jamais dormante, même lancée hors de l'Explorateur.
// En cas de doute, on se tait : une appli sans dossier connu, un composant, un pilote, une
// bibliothèque partagée (« Redistributable », « Runtime ») ne sont jamais proposés.
// RamWatch ne désinstalle rien : le bouton ouvre les Paramètres de Windows.

using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace RamWatch
{
    internal sealed class AppliInstallee
    {
        public string Nom, Editeur, Dossier;
        public long Octets;                   // taille annoncée par l'installeur, 0 si inconnue
        public DateTime Installation;         // MinValue si inconnue
        public DateTime DerniereOuverture;    // MinValue si aucune ouverture relevée
    }

    internal static class AppliDormantes
    {
        public const int JOURS = 90;

        private const string DESINSTALLATION = @"Software\Microsoft\Windows\CurrentVersion\Uninstall";
        private const string DESINSTALLATION32 = @"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall";
        private const string USERASSIST = @"Software\Microsoft\Windows\CurrentVersion\Explorer\UserAssist";

        // Ce qui n'est pas une appli qu'on ouvre : bibliothèques, pilotes, mises à jour, composants.
        private static readonly Regex PAS_UNE_APPLI = new Regex(
            @"redistributable|runtime|\bsdk\b|driver|pilote|\bupdate\b|mise à jour|\.net\b|webview|language pack|module|plug-?in|codec|framework|bonjour|helper|service|support|vc\+\+|visual c\+\+|directx|vulkan|physx|launcher prerequisites",
            RegexOptions.IgnoreCase);
        private static readonly string[] EDITEURS_EXCLUS = { "microsoft", "nvidia", "intel", "advanced micro devices", "realtek", "kaspersky" };

        // Dossiers connus de Windows, désignés par GUID au début des chemins d'UserAssist.
        private static readonly Dictionary<string, Environment.SpecialFolder> DOSSIERS_CONNUS = new Dictionary<string, Environment.SpecialFolder>(StringComparer.OrdinalIgnoreCase)
        {
            { "{6D809377-6AF0-444B-8957-A3773F02200E}", Environment.SpecialFolder.ProgramFiles },
            { "{7C5A40EF-A0FB-4BFC-874A-C0F2E0B9FA8E}", Environment.SpecialFolder.ProgramFilesX86 },
            { "{F38BF404-1D43-42F2-9305-67DE0B28FC23}", Environment.SpecialFolder.Windows },
            { "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}", Environment.SpecialFolder.System },
            { "{D65231B0-B2F1-4857-A4CE-A8E7C6EA7D27}", Environment.SpecialFolder.SystemX86 },
        };

        // Jeux : lancés par Steam, EA, Epic…, ils n'apparaissent pas dans le compteur de l'Explorateur.
        // Les dire « pas ouverts » serait faux ; ils ne sont jamais proposés.
        private static readonly string[] DOSSIERS_DE_JEUX =
        {
            @"\steamapps\", @"\epic games\", @"\gog galaxy\games\", @"\xboxgames\", @"\ea games\", @"\electronic arts\",
            @"\ubisoft game launcher\", @"\riot games\", @"\battle.net\", @"\games\",
        };

        /// <summary>Les applis dormantes, de la plus lourde à la plus légère.
        /// temoinDepuis : date depuis laquelle RamWatch note lui-même les applis qui tournent.</summary>
        public static List<AppliInstallee> Trouver(Func<string, DateTime> derniereVueRamWatch, DateTime temoinDepuis)
        {
            DateTime maintenant = Horloge.Maintenant();
            Dictionary<string, DateTime> usages = LireUserAssist();
            List<AppliInstallee> dormantes = new List<AppliInstallee>();
            foreach (AppliInstallee a in LireInstallees())
            {
                a.DerniereOuverture = DerniereOuverture(a.Dossier, usages);
                DateTime vue = derniereVueRamWatch(a.Dossier);
                if (vue > a.DerniereOuverture) a.DerniereOuverture = vue;
                if (EstDormante(a, maintenant, temoinDepuis)) dormantes.Add(a);
            }
            return dormantes.OrderByDescending(a => a.Octets).ToList();
        }

        // --- Règles pures (testées) --------------------------------------------------------

        /// <summary>Dormante : installée depuis plus de 90 jours, pas ouverte depuis 90 jours, et RamWatch
        /// lui-même observe le PC depuis 90 jours sans l'avoir vue tourner. Le compteur de l'Explorateur
        /// seul ne suffit pas : il ignore les applis ouvertes par un fichier (VLC) ou par un lanceur (jeux).</summary>
        public static bool EstDormante(AppliInstallee a, DateTime maintenant, DateTime temoinDepuis)
        {
            DateTime limite = maintenant.AddDays(-JOURS);
            if (!ObservationSuffisante(maintenant, temoinDepuis)) return false;
            if (a.Installation != DateTime.MinValue && a.Installation >= limite) return false;
            return a.DerniereOuverture < limite;   // MinValue (aucune ouverture relevée) compris
        }

        /// <summary>Vrai quand RamWatch observe le PC depuis assez longtemps pour juger.</summary>
        public static bool ObservationSuffisante(DateTime maintenant, DateTime temoinDepuis)
        {
            return temoinDepuis != DateTime.MinValue && temoinDepuis <= maintenant.AddDays(-JOURS);
        }

        /// <summary>Vrai si le dossier est celui d'un jeu (bibliothèque Steam, EA, Epic…).</summary>
        public static bool EstUnJeu(string dossier, string desinstallation)
        {
            string d = (dossier ?? "").ToLowerInvariant().TrimEnd('\\') + "\\";
            string u = (desinstallation ?? "").ToLowerInvariant();
            return DOSSIERS_DE_JEUX.Any(j => d.Contains(j)) || u.StartsWith("steam://") || u.Contains("uplay://")
                || u.Contains(@"\ea desktop\") || u.Contains("eainstaller");
        }

        /// <summary>Vrai si l'entrée de désinstallation peut décrire une appli qu'on ouvre.</summary>
        public static bool EstCandidate(string nom, string editeur, string dossier)
        {
            if (string.IsNullOrWhiteSpace(nom) || string.IsNullOrWhiteSpace(dossier)) return false;
            if (PAS_UNE_APPLI.IsMatch(nom)) return false;
            string ed = (editeur ?? "").ToLowerInvariant();
            if (EDITEURS_EXCLUS.Any(e => ed.StartsWith(e))) return false;
            // Un dossier trop large (Program Files lui-même, Windows) ferait tout correspondre.
            string d = dossier.TrimEnd('\\').ToLowerInvariant();
            string[] racines =
            {
                Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),
                Environment.GetFolderPath(Environment.SpecialFolder.Windows), Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
            };
            if (racines.Any(r => r.Length > 0 && d == r.TrimEnd('\\').ToLowerInvariant())) return false;
            return !d.StartsWith(Environment.GetFolderPath(Environment.SpecialFolder.Windows).ToLowerInvariant());
        }

        /// <summary>UserAssist chiffre ses chemins en ROT13 (lettres latines seules).</summary>
        public static string Rot13(string s)
        {
            StringBuilder sb = new StringBuilder(s.Length);
            foreach (char c in s)
            {
                if (c >= 'a' && c <= 'z') sb.Append((char)('a' + (c - 'a' + 13) % 26));
                else if (c >= 'A' && c <= 'Z') sb.Append((char)('A' + (c - 'A' + 13) % 26));
                else sb.Append(c);
            }
            return sb.ToString();
        }

        /// <summary>Dossier d'une appli d'après son entrée : InstallLocation, sinon le dossier de son icône.</summary>
        public static string DossierAppli(string installLocation, string displayIcon)
        {
            string lieu = (installLocation ?? "").Trim().Trim('"');
            if (lieu.Length > 3) return lieu.TrimEnd('\\');
            string icone = (displayIcon ?? "").Trim();
            int virgule = icone.LastIndexOf(',');
            if (virgule > 0 && icone.Substring(virgule + 1).Trim().TrimStart('-').All(char.IsDigit)) icone = icone.Substring(0, virgule);
            icone = icone.Trim().Trim('"');
            if (!icone.EndsWith(".exe", StringComparison.OrdinalIgnoreCase)) return "";
            string dossier = Path.GetDirectoryName(icone);
            return dossier ?? "";
        }

        /// <summary>Texte de la colonne « Dernière ouverture ».</summary>
        public static string DepuisQuand(AppliInstallee a, DateTime maintenant)
        {
            if (a.DerniereOuverture == DateTime.MinValue) return "aucune ouverture relevée";
            int jours = (int)(maintenant - a.DerniereOuverture).TotalDays;
            if (jours >= 365) return jours / 365 == 1 ? "il y a plus d'un an" : "il y a " + jours / 365 + " ans";
            return "il y a " + Math.Max(3, jours / 30) + " mois";
        }

        // --- Lectures -----------------------------------------------------------------------

        private static DateTime DerniereOuverture(string dossier, Dictionary<string, DateTime> usages)
        {
            string prefixe = dossier.TrimEnd('\\') + "\\";
            DateTime derniere = DateTime.MinValue;
            foreach (KeyValuePair<string, DateTime> u in usages)
                if (u.Value > derniere && u.Key.StartsWith(prefixe, StringComparison.OrdinalIgnoreCase)) derniere = u.Value;
            return derniere;
        }

        // Chaque valeur : chemin chiffré → 72 octets, dont la date de dernière ouverture à l'octet 60.
        private static Dictionary<string, DateTime> LireUserAssist()
        {
            Dictionary<string, DateTime> usages = new Dictionary<string, DateTime>(StringComparer.OrdinalIgnoreCase);
            try
            {
                using (RegistryKey racine = Registry.CurrentUser.OpenSubKey(USERASSIST))
                {
                    if (racine == null) return usages;
                    foreach (string guid in racine.GetSubKeyNames())
                        using (RegistryKey compte = racine.OpenSubKey(guid + @"\Count"))
                        {
                            if (compte == null) continue;
                            foreach (string nom in compte.GetValueNames())
                            {
                                byte[] donnees = compte.GetValue(nom) as byte[];
                                if (donnees == null || donnees.Length < 68) continue;
                                long temps = BitConverter.ToInt64(donnees, 60);
                                if (temps <= 0) continue;
                                DateTime date;
                                try { date = DateTime.FromFileTime(temps); }
                                catch (ArgumentOutOfRangeException) { continue; }
                                string chemin = DeplierDossierConnu(Rot13(nom));
                                DateTime avant;
                                if (!usages.TryGetValue(chemin, out avant) || date > avant) usages[chemin] = date;
                            }
                        }
                }
            }
            catch (System.Security.SecurityException) { }
            return usages;
        }

        private static string DeplierDossierConnu(string chemin)
        {
            if (!chemin.StartsWith("{") || chemin.Length < 38) return chemin;
            Environment.SpecialFolder dossier;
            if (!DOSSIERS_CONNUS.TryGetValue(chemin.Substring(0, 38), out dossier)) return chemin;
            return Environment.GetFolderPath(dossier) + chemin.Substring(38);
        }

        private static List<AppliInstallee> LireInstallees()
        {
            Dictionary<string, AppliInstallee> parNom = new Dictionary<string, AppliInstallee>(StringComparer.OrdinalIgnoreCase);
            LireDesinstallation(parNom, Registry.LocalMachine, DESINSTALLATION);
            LireDesinstallation(parNom, Registry.LocalMachine, DESINSTALLATION32);
            LireDesinstallation(parNom, Registry.CurrentUser, DESINSTALLATION);
            return parNom.Values.ToList();
        }

        private static void LireDesinstallation(Dictionary<string, AppliInstallee> parNom, RegistryKey racine, string chemin)
        {
            try
            {
                using (RegistryKey liste = racine.OpenSubKey(chemin))
                {
                    if (liste == null) return;
                    foreach (string id in liste.GetSubKeyNames())
                        using (RegistryKey e = liste.OpenSubKey(id))
                        {
                            if (e == null) continue;
                            if (e.GetValue("SystemComponent") is int && (int)e.GetValue("SystemComponent") == 1) continue;
                            if (e.GetValue("ParentKeyName") != null || e.GetValue("ReleaseType") != null) continue;   // mises à jour
                            string nom = e.GetValue("DisplayName") as string;
                            string editeur = e.GetValue("Publisher") as string ?? "";
                            string dossier = DossierAppli(e.GetValue("InstallLocation") as string, e.GetValue("DisplayIcon") as string);
                            if (!EstCandidate(nom, editeur, dossier) || parNom.ContainsKey(nom)) continue;
                            if (EstUnJeu(dossier, e.GetValue("UninstallString") as string)) continue;
                            object taille = e.GetValue("EstimatedSize");
                            parNom[nom] = new AppliInstallee
                            {
                                Nom = nom.Trim(), Editeur = editeur.Trim(), Dossier = dossier,
                                Octets = taille is int ? (long)(int)taille * 1024 : 0,
                                Installation = DateInstallation(e.GetValue("InstallDate") as string),
                            };
                        }
                }
            }
            catch (System.Security.SecurityException) { }
        }

        private static DateTime DateInstallation(string aaaammjj)
        {
            DateTime d;
            return aaaammjj != null && DateTime.TryParseExact(aaaammjj.Trim(), "yyyyMMdd", CultureInfo.InvariantCulture, DateTimeStyles.None, out d)
                ? d : DateTime.MinValue;
        }
    }
}
