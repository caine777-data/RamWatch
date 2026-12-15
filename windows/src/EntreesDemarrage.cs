// Ce qui démarre avec Windows (cahier § 5.14, Windows 0.14.0) : lecture des entrées et interrupteur.
//
// Sources lues, comme le Gestionnaire des tâches : clés Run de l'utilisateur et de la machine
// (64 et 32 bits), dossiers Démarrage de l'utilisateur et commun, tâches de démarrage des applis
// du Store. L'état « désactivé » n'est pas la suppression de l'entrée : Windows le range à part,
// dans StartupApproved, en premier octet d'une valeur de 12 octets (pair : actif, impair : désactivé,
// puis la date de désactivation). C'est ce que modifient le Gestionnaire des tâches et les
// Paramètres : un interrupteur de RamWatch se voit donc aussi chez eux, et inversement.
//
// RamWatch ne modifie que les entrées de l'utilisateur (HKCU), sans droits d'administrateur. Les
// entrées de la machine et celles du Store sont affichées, avec un renvoi vers les Paramètres.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using Microsoft.Win32;

namespace RamWatch
{
    internal enum SourceDemarrage { RunUtilisateur, RunMachine, RunMachine32, DossierUtilisateur, DossierCommun, Store }

    internal sealed class EntreeDemarrage
    {
        public string Cle;          // identifiant stable : source et nom de l'entrée
        public string Nom;          // nom de la valeur, du raccourci ou de la tâche
        public string Libelle;      // nom lisible (description de l'exe), à défaut le nom
        public string Editeur;      // éditeur de l'exe, ou ""
        public string Chemin;       // exe lancé, ou "" (raccourci illisible, tâche du Store)
        public SourceDemarrage Source;
        public bool Actif;
        public string Protection;   // raison de ne pas y toucher (pilote, sécurité, RamWatch), ou null

        /// <summary>Vrai si RamWatch peut basculer l'entrée lui-même (HKCU, non protégée).</summary>
        public bool Modifiable
        {
            get { return Protection == null && (Source == SourceDemarrage.RunUtilisateur || Source == SourceDemarrage.DossierUtilisateur); }
        }
    }

    internal static class EntreesDemarrage
    {
        private const string RUN = @"Software\Microsoft\Windows\CurrentVersion\Run";
        private const string RUN32 = @"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run";
        private const string APPROUVE = @"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\";
        private const string TACHES_STORE = @"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\SystemAppData";

        // Ce qu'on ne propose jamais de couper : pilotes, sécurité, composants de Windows (cadrage § 3).
        // Repérés par l'éditeur ou par le chemin, parce que les noms d'entrées ne suivent aucune règle.
        private static readonly string[] EDITEURS_PROTEGES =
        {
            "nvidia", "realtek", "intel", "advanced micro devices", "amd ", "kaspersky", "bitdefender", "eset", "avast",
            "avg ", "norton", "mcafee", "malwarebytes", "synaptics", "elan microelectronics", "dolby", "conexant", "waves audio",
        };
        private static readonly string[] CHEMINS_PROTEGES = { @"\windows\system32\", @"\windows\syswow64\", @"\driverstore\", @"\windows defender\" };
        private static readonly string[] NOMS_PROTEGES = { "securityhealth", "windowsdefender" };

        /// <summary>Toutes les entrées, actives ou non. Une source illisible est sautée, jamais fatale.</summary>
        public static List<EntreeDemarrage> Lire()
        {
            List<EntreeDemarrage> entrees = new List<EntreeDemarrage>();
            LireRun(entrees, Registry.CurrentUser, RUN, SourceDemarrage.RunUtilisateur, "Run");
            LireRun(entrees, Registry.LocalMachine, RUN, SourceDemarrage.RunMachine, "Run");
            LireRun(entrees, Registry.LocalMachine, RUN32, SourceDemarrage.RunMachine32, "Run32");
            LireDossier(entrees, Environment.GetFolderPath(Environment.SpecialFolder.Startup), SourceDemarrage.DossierUtilisateur, Registry.CurrentUser);
            LireDossier(entrees, Environment.GetFolderPath(Environment.SpecialFolder.CommonStartup), SourceDemarrage.DossierCommun, Registry.LocalMachine);
            LireStore(entrees);
            foreach (EntreeDemarrage e in entrees) Decrire(e);
            return entrees;
        }

        /// <summary>Active ou désactive une entrée de l'utilisateur, comme le Gestionnaire des tâches.
        /// L'entrée elle-même n'est jamais supprimée : la bascule est réversible ici comme dans Windows.</summary>
        public static bool Basculer(EntreeDemarrage e, bool actif)
        {
            if (!e.Modifiable) return false;
            string sous = e.Source == SourceDemarrage.DossierUtilisateur ? "StartupFolder" : "Run";
            try
            {
                using (RegistryKey cle = Registry.CurrentUser.CreateSubKey(APPROUVE + sous))
                    cle.SetValue(e.Nom, ValeurApprobation(actif, Horloge.Maintenant()), RegistryValueKind.Binary);
                e.Actif = actif;
                Journal.Ecrire("Démarrage", e.Libelle, actif ? "remis au démarrage" : "ne démarre plus avec Windows");
                return true;
            }
            catch (Exception ex)
            {
                // Refus (antivirus, droits) : on le dit au journal, l'interrupteur reste où il était.
                if (!(ex is UnauthorizedAccessException || ex is System.Security.SecurityException || ex is IOException)) throw;
                Journal.Ecrire("Démarrage", e.Libelle, "modification refusée par Windows");
                return false;
            }
        }

        // --- Règles pures (testées) ----------------------------------------------------

        /// <summary>Lit l'état d'approbation : premier octet impair = désactivé. Sans valeur : actif.</summary>
        public static bool EstApprouve(byte[] valeur)
        {
            return valeur == null || valeur.Length == 0 || (valeur[0] & 1) == 0;
        }

        /// <summary>Valeur écrite par le Gestionnaire des tâches : 02 pour actif ; 03 et la date pour désactivé.</summary>
        public static byte[] ValeurApprobation(bool actif, DateTime maintenant)
        {
            byte[] valeur = new byte[12];
            valeur[0] = (byte)(actif ? 2 : 3);
            if (!actif) Array.Copy(BitConverter.GetBytes(maintenant.ToFileTimeUtc()), 0, valeur, 4, 8);
            return valeur;
        }

        /// <summary>Exe d'une ligne de commande : entre guillemets, ou jusqu'au premier « .exe ».</summary>
        public static string ExeDeCommande(string commande)
        {
            if (string.IsNullOrWhiteSpace(commande)) return "";
            string c = Environment.ExpandEnvironmentVariables(commande.Trim());
            if (c.StartsWith("\""))
            {
                int fin = c.IndexOf('"', 1);
                return fin > 1 ? c.Substring(1, fin - 1) : c.Trim('"');
            }
            int exe = c.IndexOf(".exe", StringComparison.OrdinalIgnoreCase);
            return exe > 0 ? c.Substring(0, exe + 4) : c.Split(' ')[0];
        }

        /// <summary>Raison de protéger une entrée, ou null.</summary>
        public static string Protection(string nom, string chemin, string editeur)
        {
            string n = (nom ?? "").ToLowerInvariant(), c = (chemin ?? "").ToLowerInvariant(), ed = (editeur ?? "").ToLowerInvariant() + " ";
            if (n == "ramwatch" || c.EndsWith(@"\ramwatch.exe")) return "RamWatch mesure votre démarrage";
            if (NOMS_PROTEGES.Any(p => n.StartsWith(p)) || CHEMINS_PROTEGES.Any(p => c.Contains(p))) return "composant de Windows ou pilote";
            if (EDITEURS_PROTEGES.Any(p => ed.StartsWith(p) || ed.Contains(" " + p))) return "pilote ou sécurité";
            return null;
        }

        /// <summary>« IntelArcSoftware » → « Intel Arc Software » : les noms de paquets du Store collent les mots.</summary>
        public static string Lisible(string nom)
        {
            return System.Text.RegularExpressions.Regex.Replace(nom ?? "", @"(?<=[a-z])(?=[A-Z])", " ");
        }

        // --- Lecture des sources ------------------------------------------------------------

        private static void LireRun(List<EntreeDemarrage> entrees, RegistryKey racine, string chemin, SourceDemarrage source, string sousApprouve)
        {
            using (RegistryKey run = OuvrirLecture(racine, chemin))
            using (RegistryKey approuve = OuvrirLecture(racine, APPROUVE + sousApprouve))
            {
                if (run == null) return;
                foreach (string nom in run.GetValueNames())
                {
                    if (nom.Length == 0) continue;   // valeur par défaut de la clé
                    string commande = run.GetValue(nom) as string;
                    if (commande == null) continue;
                    entrees.Add(new EntreeDemarrage
                    {
                        Cle = source + "|" + nom, Nom = nom, Source = source, Chemin = ExeDeCommande(commande),
                        Actif = EstApprouve(approuve == null ? null : approuve.GetValue(nom) as byte[]),
                    });
                }
            }
        }

        private static void LireDossier(List<EntreeDemarrage> entrees, string dossier, SourceDemarrage source, RegistryKey racineApprouve)
        {
            if (string.IsNullOrEmpty(dossier) || !Directory.Exists(dossier)) return;
            using (RegistryKey approuve = OuvrirLecture(racineApprouve, APPROUVE + "StartupFolder"))
                foreach (string fichier in Directory.GetFiles(dossier))
                {
                    string nom = Path.GetFileName(fichier);
                    if (nom.Equals("desktop.ini", StringComparison.OrdinalIgnoreCase)) continue;
                    entrees.Add(new EntreeDemarrage
                    {
                        Cle = source + "|" + nom, Nom = nom, Source = source,
                        Chemin = nom.EndsWith(".lnk", StringComparison.OrdinalIgnoreCase) ? CibleRaccourci(fichier) : fichier,
                        Actif = EstApprouve(approuve == null ? null : approuve.GetValue(nom) as byte[]),
                    });
                }
        }

        // Tâches de démarrage des applis du Store : State 2 ou 4 = actives (0, 1, 3 : désactivées).
        // Basculer passe par l'appli elle-même ou par les Paramètres : écrire State ne suffit pas.
        private static void LireStore(List<EntreeDemarrage> entrees)
        {
            using (RegistryKey paquets = OuvrirLecture(Registry.CurrentUser, TACHES_STORE))
            {
                if (paquets == null) return;
                foreach (string paquet in paquets.GetSubKeyNames())
                    using (RegistryKey p = OuvrirLecture(paquets, paquet))
                    {
                        if (p == null) continue;
                        foreach (string tache in p.GetSubKeyNames())
                            using (RegistryKey t = OuvrirLecture(p, tache))
                            {
                                object etat = t == null ? null : t.GetValue("State");
                                if (!(etat is int)) continue;
                                int s = (int)etat;
                                entrees.Add(new EntreeDemarrage
                                {
                                    Cle = "Store|" + paquet + "|" + tache, Nom = paquet, Source = SourceDemarrage.Store,
                                    Chemin = "", Actif = s == 2 || s == 4,
                                });
                            }
                    }
            }
        }

        // Libellé et éditeur depuis les métadonnées de l'exe ; protection d'après les trois.
        private static void Decrire(EntreeDemarrage e)
        {
            e.Libelle = e.Nom;
            e.Editeur = "";
            if (e.Source == SourceDemarrage.Store)
            {
                // « Microsoft.Todos_8wekyb3d8bbwe » : le nom du paquet, sans son suffixe d'éditeur.
                string paquet = e.Nom.Split('_')[0];
                int point = paquet.IndexOf('.');
                e.Libelle = NomDuPaquet(e.Nom) ?? Lisible(point > 0 && point < paquet.Length - 1 ? paquet.Substring(point + 1) : paquet);
                e.Editeur = point > 0 ? paquet.Substring(0, point) : "";
            }
            else if (e.Chemin.Length > 0 && File.Exists(e.Chemin))
            {
                try
                {
                    FileVersionInfo infos = FileVersionInfo.GetVersionInfo(e.Chemin);
                    // Certaines descriptions ne sont que le nom du fichier (« RazerAppEngineLauncher.exe ») :
                    // le nom du produit dit alors mieux de quoi il s'agit.
                    string description = (infos.FileDescription ?? "").Trim();
                    if (description.Length == 0 || description.EndsWith(".exe", StringComparison.OrdinalIgnoreCase))
                        description = (infos.ProductName ?? "").Trim();
                    if (description.Length > 0) e.Libelle = description;
                    e.Editeur = (infos.CompanyName ?? "").Trim();
                }
                catch (FileNotFoundException) { }
            }
            if (e.Libelle.EndsWith(".lnk", StringComparison.OrdinalIgnoreCase)) e.Libelle = e.Libelle.Substring(0, e.Libelle.Length - 4);
            // Ni description ni produit utiles : le nom de l'entrée, mots décollés (« RazerAppEngine »).
            if (e.Libelle.EndsWith(".exe", StringComparison.OrdinalIgnoreCase)) e.Libelle = Lisible(e.Nom);
            e.Protection = Protection(e.Nom, e.Chemin, e.Editeur);
        }

        // Cible d'un raccourci par l'objet WScript.Shell de Windows, appelé par réflexion :
        // csc sans Microsoft.CSharp.dll n'a pas « dynamic », et ce composant est présent partout.
        private static string CibleRaccourci(string lnk)
        {
            try
            {
                Type type = Type.GetTypeFromProgID("WScript.Shell");
                if (type == null) return "";
                object shell = Activator.CreateInstance(type);
                object raccourci = type.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { lnk });
                return raccourci.GetType().InvokeMember("TargetPath", BindingFlags.GetProperty, null, raccourci, null) as string ?? "";
            }
            catch (Exception ex)
            {
                if (!(ex is TargetInvocationException || ex is System.Runtime.InteropServices.COMException || ex is UnauthorizedAccessException)) throw;
                return "";
            }
        }

        private const string PAQUETS = @"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages";

        [System.Runtime.InteropServices.DllImport("shlwapi.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode)]
        private static extern int SHLoadIndirectString(string source, System.Text.StringBuilder sortie, int taille, IntPtr reserve);

        // Nom affiché d'une appli du Store (« WhatsApp ») : celui que Windows range pour le paquet
        // installé, Nom_Version_Archi__Éditeur, retrouvé à partir de la famille Nom_Éditeur. Une
        // valeur « @{…ms-resource…} » se traduit par SHLoadIndirectString. null si introuvable.
        private static string NomDuPaquet(string famille)
        {
            int tiret = famille.LastIndexOf('_');
            if (tiret <= 0) return null;
            string nom = famille.Substring(0, tiret) + "_", editeur = "__" + famille.Substring(tiret + 1);
            using (RegistryKey paquets = OuvrirLecture(Registry.CurrentUser, PAQUETS))
            {
                if (paquets == null) return null;
                foreach (string complet in paquets.GetSubKeyNames())
                {
                    if (!complet.StartsWith(nom, StringComparison.OrdinalIgnoreCase) || !complet.EndsWith(editeur, StringComparison.OrdinalIgnoreCase)) continue;
                    using (RegistryKey p = OuvrirLecture(paquets, complet))
                    {
                        string affiche = p == null ? null : p.GetValue("DisplayName") as string;
                        if (string.IsNullOrWhiteSpace(affiche)) continue;
                        if (affiche.StartsWith("@")) return Traduire(affiche);
                        if (!affiche.StartsWith("ms-resource:", StringComparison.OrdinalIgnoreCase)) return affiche.Trim();
                        // « ms-resource:AppStoreName » seul : la ressource se cherche dans le paquet installé,
                        // d'abord telle quelle, puis sous la forme longue ms-resource://Nom/Resources/Clé.
                        string cle = affiche.Substring("ms-resource:".Length);
                        string traduit = Traduire("@{" + complet + "?" + affiche + "}");
                        if (traduit == null && !cle.StartsWith("//"))
                            traduit = Traduire("@{" + complet + "?ms-resource://" + complet.Split('_')[0] + "/Resources/" + cle + "}");
                        if (traduit != null) return traduit;
                    }
                }
            }
            return null;
        }

        private static string Traduire(string reference)
        {
            System.Text.StringBuilder sortie = new System.Text.StringBuilder(256);
            return SHLoadIndirectString(reference, sortie, sortie.Capacity, IntPtr.Zero) == 0 && sortie.Length > 0 ? sortie.ToString() : null;
        }

        private static RegistryKey OuvrirLecture(RegistryKey racine, string chemin)
        {
            try { return racine.OpenSubKey(chemin, false); }
            catch (System.Security.SecurityException) { return null; }
        }
    }
}
