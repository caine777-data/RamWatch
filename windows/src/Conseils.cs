// Conseils du bilan (cahier § 5.8) : ce qui ferait gagner de la mémoire durablement,
// tiré des réglages et des mesures de ce PC, jamais d'une liste générique.
//
// Chaque conseil n'apparaît que si sa condition est vraie ici et maintenant. RamWatch ne
// modifie rien lui-même : il explique quoi faire et pourquoi, l'utilisateur décide.
// Tout se lit sans droits d'administrateur (registre de l'utilisateur et de la machine en lecture).

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace RamWatch
{
    internal sealed class Conseil
    {
        public string Titre;
        public string Texte;
    }

    internal static class Conseils
    {
        // Outils qui vident la mémoire des applis à intervalles fixes : le gain disparaît en une
        // minute et le PC relit ensuite le disque. Reconnus à leur nom ou au dossier de leur exe.
        private static readonly string[] Nettoyeurs =
        {
            "winoptimizer", "live-tuner", "memreduct", "wisememoryoptim", "cleanmem", "ramrush", "razer cortex"
        };
        private const long TAILLE_DEMARRAGE_OCTETS = 300L * 1024 * 1024;
        private const double INUTILISEE_H = 2;          // aucune activité depuis 2 h : elle ne sert pas
        private const int SEUIL_SATURATION = 90;        // % de mémoire engagée
        private const int JOURS_SATURES_MIN = 3;        // sur les 7 jours de l'historique

        /// <summary>Conseils valables sur ce PC, du plus utile au moins utile.</summary>
        public static List<Conseil> Calculer(List<GroupeProcessus> groupes, List<PointHistorique> semaine, EtatMemoire etat)
        {
            List<Conseil> conseils = new List<Conseil>();
            AjouterSiNonNul(conseils, AjouterDeLaRam(semaine, etat));
            AjouterSiNonNul(conseils, FichierEchange(etat));
            AjouterSiNonNul(conseils, NettoyeurInstalle(groupes));
            conseils.AddRange(DemarrageInutile(groupes));
            AjouterSiNonNul(conseils, WslSansRecuperation());
            return conseils;
        }

        private static void AjouterSiNonNul(List<Conseil> conseils, Conseil c) { if (c != null) conseils.Add(c); }

        // Saturation plusieurs jours de la semaine : aucun réglage ne remplacera de la RAM en plus.
        private static Conseil AjouterDeLaRam(List<PointHistorique> semaine, EtatMemoire etat)
        {
            int jours = semaine.Where(p => p.Commit >= SEUIL_SATURATION).Select(p => p.Quand.Date).Distinct().Count();
            if (jours < JOURS_SATURES_MIN || etat == null) return null;
            int goInstalles = (int)Math.Round(etat.TotalPhysiqueOctets / (1024.0 * 1024 * 1024));
            return new Conseil
            {
                Titre = "Ajouter de la RAM",
                Texte = "La mémoire a dépassé " + SEUIL_SATURATION + " % " + jours + " jours sur les 7 derniers. RamWatch limite les dégâts, "
                    + "mais seule de la RAM en plus règle le problème : passer de " + goInstalles + " à " + (goInstalles * 2) + " Go suffirait."
            };
        }

        // PagingFiles : « ?:\pagefile.sys » ou « C:\pagefile.sys 0 0 » = géré par Windows ;
        // « C:\pagefile.sys 1024 4096 » = tailles fixes en Mo ; vide = aucun fichier d'échange.
        private static Conseil FichierEchange(EtatMemoire etat)
        {
            string[] fichiers = LireMultiChaine(Registry.LocalMachine,
                @"SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management", "PagingFiles");
            if (fichiers == null || etat == null) return null;
            const string REGLER = "Laissez Windows le gérer : Paramètres système avancés, Performances, Mémoire virtuelle, « Gestion automatique ».";
            if (fichiers.All(string.IsNullOrWhiteSpace))
                return new Conseil
                {
                    Titre = "Aucun fichier d'échange",
                    Texte = "Sans fichier d'échange, la mémoire engagée plafonne à la RAM installée et une appli gourmande peut planter. " + REGLER
                };

            long maxMo = 0;
            foreach (string f in fichiers)
            {
                string[] parties = f.Trim().Split(' ');
                long max;
                if (parties.Length >= 3 && long.TryParse(parties[2], out max)) maxMo += max;
                else return null; // au moins un fichier géré par Windows : rien à dire
            }
            long ramMo = etat.TotalPhysiqueOctets / (1024 * 1024);
            if (maxMo == 0 || maxMo >= ramMo) return null;
            return new Conseil
            {
                Titre = "Fichier d'échange trop petit",
                Texte = "Il est limité à " + Format.Go(maxMo * 1024 * 1024) + " : la mémoire engagée sature plus tôt qu'elle ne le devrait. " + REGLER
            };
        }

        private static Conseil NettoyeurInstalle(List<GroupeProcessus> groupes)
        {
            GroupeProcessus nettoyeur = groupes.FirstOrDefault(g => Nettoyeurs.Any(n =>
                g.Nom.IndexOf(n, StringComparison.OrdinalIgnoreCase) >= 0
                || (g.Chemin ?? "").IndexOf(n, StringComparison.OrdinalIgnoreCase) >= 0));
            if (nettoyeur == null) return null;
            return new Conseil
            {
                Titre = "Un nettoyeur de mémoire tourne",
                Texte = nettoyeur.Libelle + " vide la mémoire des applis à intervalles fixes. Le gain affiché disparaît en une minute, "
                    + "le temps que les applis relisent le disque, et il gêne Windows et RamWatch. Vous pouvez couper sa fonction de nettoyage de la RAM."
            };
        }

        // Appli lancée avec Windows, lourde, et sans aucune activité depuis 2 h : elle occupe la RAM pour rien.
        private static IEnumerable<Conseil> DemarrageInutile(List<GroupeProcessus> groupes)
        {
            foreach (string exe in ExesAuDemarrage().Distinct(StringComparer.OrdinalIgnoreCase))
            {
                GroupeProcessus g = groupes.FirstOrDefault(x => string.Equals(x.Nom, exe, StringComparison.OrdinalIgnoreCase));
                if (g == null || g.PriveeOctets < TAILLE_DEMARRAGE_OCTETS || g.Inactivite.TotalHours < INUTILISEE_H) continue;
                yield return new Conseil
                {
                    Titre = g.Libelle + " au démarrage",
                    Texte = g.Libelle + " démarre avec Windows et occupe " + Format.Go(g.PriveeOctets) + " sans avoir servi depuis "
                        + Format.Duree(g.Inactivite) + ". Si vous ne l'utilisez pas tous les jours, coupez son lancement : Paramètres, Applications, Démarrage."
                };
            }
        }

        // Exes lancés par les clés Run de l'utilisateur et de la machine, sauf ceux désactivés
        // dans le Gestionnaire des tâches (StartupApproved : premier octet impair = désactivé).
        private static IEnumerable<string> ExesAuDemarrage()
        {
            const string RUN = @"Software\Microsoft\Windows\CurrentVersion\Run";
            const string APPROUVE = @"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run";
            foreach (RegistryKey ruche in new[] { Registry.CurrentUser, Registry.LocalMachine })
            {
                using (RegistryKey run = ruche.OpenSubKey(RUN))
                using (RegistryKey approuve = ruche.OpenSubKey(APPROUVE))
                {
                    if (run == null) continue;
                    foreach (string nom in run.GetValueNames())
                    {
                        byte[] etat = approuve == null ? null : approuve.GetValue(nom) as byte[];
                        if (etat != null && etat.Length > 0 && (etat[0] & 1) == 1) continue;
                        Match m = Regex.Match(Convert.ToString(run.GetValue(nom)), "\"?([^\"]+?\\.exe)", RegexOptions.IgnoreCase);
                        if (m.Success) yield return Path.GetFileNameWithoutExtension(m.Groups[1].Value);
                    }
                }
            }
        }

        // WSL installé avec au moins une distribution, sans récupération automatique de la mémoire :
        // la machine virtuelle garde ce que Linux a utilisé, même une fois le travail fini.
        private static Conseil WslSansRecuperation()
        {
            using (RegistryKey lxss = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Lxss"))
                if (lxss == null || lxss.SubKeyCount == 0) return null;
            string config = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".wslconfig");
            try
            {
                if (File.Exists(config) && File.ReadAllText(config).IndexOf("autoMemoryReclaim", StringComparison.OrdinalIgnoreCase) >= 0)
                    return null;
            }
            catch (IOException) { return null; }
            return new Conseil
            {
                Titre = "WSL garde sa mémoire",
                Texte = "Après usage, WSL conserve la RAM que Linux a prise. Ajoutez ces deux lignes au fichier .wslconfig de votre dossier "
                    + "personnel : « [experimental] » puis « autoMemoryReclaim=gradual ». Il la rendra peu à peu."
            };
        }

        private static string[] LireMultiChaine(RegistryKey ruche, string cle, string valeur)
        {
            using (RegistryKey k = ruche.OpenSubKey(cle)) return k == null ? null : k.GetValue(valeur) as string[];
        }
    }
}
