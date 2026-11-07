// Lecture de l'état de la mémoire et suivi des processus.
//
// EtatMemoire : instantané global (commit, RAM physique), lu par GetPerformanceInfo,
// les mêmes valeurs que CommittedBytes / CommitLimit de l'outil mesure-ram.ps1.
// SuiviProcessus : regroupe les processus par nom (Chrome, Claude ou Teams en lancent
// des dizaines, c'est leur somme qui compte) et mesure depuis quand chacun est inactif.

using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;

namespace RamWatch
{
    internal sealed class EtatMemoire
    {
        public long CommitOctets;
        public long LimiteCommitOctets;
        public long TotalPhysiqueOctets;
        public long DisponibleOctets;

        /// <summary>Part de la limite de commit déjà engagée : c'est l'indicateur de saturation.</summary>
        public int PourcentCommit
        {
            get
            {
                if (LimiteCommitOctets <= 0) return 0;
                return (int)Math.Round(100.0 * CommitOctets / LimiteCommitOctets);
            }
        }

        public int PourcentDisponible
        {
            get
            {
                if (TotalPhysiqueOctets <= 0) return 100;
                return (int)Math.Round(100.0 * DisponibleOctets / TotalPhysiqueOctets);
            }
        }

        // Niveaux 0 (vert), 1 (orange), 2 (rouge) de chacun des deux signaux.
        public int NiveauCommit
        {
            get
            {
                int p = PourcentCommit;
                return p >= Seuils.CommitRouge ? 2 : p >= Seuils.CommitOrange ? 1 : 0;
            }
        }

        public int NiveauRam
        {
            get
            {
                int d = PourcentDisponible;
                return d < Seuils.RamRouge ? 2 : d < Seuils.RamOrange ? 1 : 0;
            }
        }

        /// <summary>Le pire des deux signaux : c'est lui qui colore l'anneau (cahier § 3).</summary>
        public int Niveau { get { return Math.Max(NiveauCommit, NiveauRam); } }

        /// <summary>Phrase affichée sous le pourcentage quand l'anneau n'est pas vert, sinon null.</summary>
        public string Cause
        {
            get
            {
                if (Niveau == 0) return null;
                return NiveauRam >= NiveauCommit
                    ? "RAM presque pleine : le PC ralentit"
                    : "Mémoire engagée élevée : risque de plantage";
            }
        }

        /// <summary>Cause en deux ou trois mots, pour l'en-tête du panneau où la place est comptée.</summary>
        public string CauseCourte
        {
            get
            {
                if (Niveau == 0) return "Tout va bien";
                return NiveauRam >= NiveauCommit ? "Le PC ralentit" : "Risque de plantage";
            }
        }

        /// <summary>Lit l'état courant. Lève Win32Exception si Windows refuse l'appel.</summary>
        public static EtatMemoire Lire()
        {
            Natif.PERFORMANCE_INFORMATION info;
            uint taille = (uint)Marshal.SizeOf(typeof(Natif.PERFORMANCE_INFORMATION));
            if (!Natif.GetPerformanceInfo(out info, taille))
                throw new Win32Exception();

            long page = (long)info.PageSize.ToUInt64();
            EtatMemoire etat = new EtatMemoire();
            etat.CommitOctets = (long)info.CommitTotal.ToUInt64() * page;
            etat.LimiteCommitOctets = (long)info.CommitLimit.ToUInt64() * page;
            etat.TotalPhysiqueOctets = (long)info.PhysicalTotal.ToUInt64() * page;
            etat.DisponibleOctets = (long)info.PhysicalAvailable.ToUInt64() * page;
            return etat;
        }
    }

    internal sealed class GroupeProcessus
    {
        public string Nom;
        public string Libelle;
        public long PriveeOctets;
        public TimeSpan TempsProcesseur;
        public DateTime DerniereActivite;
        public string Chemin;      // exe du premier processus du groupe, pour reconnaître un jeu
        public string Protection;  // raison de ne pas y toucher, ou null ; rempli par Protections.Analyser
        public bool AUneFenetre;   // une fenêtre visible : seule une telle appli peut être fermée poliment ; idem
        public readonly List<int> Ids = new List<int>();

        public TimeSpan Inactivite { get { return DateTime.Now - DerniereActivite; } }
    }

    internal sealed class SuiviProcessus
    {
        // Un groupe est « actif » s'il consomme plus de 1 % du processeur total sur la période :
        // sous ce seuil, Claude ou Edge en arrière-plan ne font que de l'entretien.
        private const double SEUIL_ACTIVITE = 0.01;

        // Processus du système ou du bureau : les fermer casserait la session.
        private static readonly HashSet<string> Proteges = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        {
            "Idle", "System", "Registry", "Memory Compression", "csrss", "winlogon", "dwm",
            "explorer", "sihost", "ctfmon", "fontdrvhost", "svchost", "RuntimeBroker", "taskhostw",
            "SearchHost", "StartMenuExperienceHost", "ShellExperienceHost", "TextInputHost",
            "ApplicationFrameHost", "SecurityHealthSystray", "smartscreen", "dllhost", "conhost",
            "LockApp", "Widgets", "WidgetService", "RamWatch"
        };

        private sealed class Suivi
        {
            public TimeSpan Cpu;
            public DateTime DerniereActivite;
        }

        private readonly Dictionary<string, Suivi> _suivis = new Dictionary<string, Suivi>(StringComparer.OrdinalIgnoreCase);
        private readonly Dictionary<string, string> _libelles = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        private readonly Dictionary<string, string> _chemins = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        private readonly int _session = Process.GetCurrentProcess().SessionId;
        private DateTime _dernierEchantillon = DateTime.Now;

        public static bool EstProtege(string nom)
        {
            return Proteges.Contains(nom);
        }

        /// <summary>Relève les processus de la session, du plus gros au plus petit en mémoire privée.</summary>
        public List<GroupeProcessus> Echantillonner()
        {
            DateTime maintenant = DateTime.Now;
            double intervalleS = Math.Max(1, (maintenant - _dernierEchantillon).TotalSeconds);
            _dernierEchantillon = maintenant;

            Dictionary<string, GroupeProcessus> groupes = RegrouperProcessus();
            string nomPremierPlan = NomPremierPlan();
            double seuilCpuS = SEUIL_ACTIVITE * intervalleS * Environment.ProcessorCount;

            foreach (GroupeProcessus g in groupes.Values)
            {
                Suivi s;
                if (!_suivis.TryGetValue(g.Nom, out s))
                {
                    // Premier relevé : on ne sait rien de son passé, l'inactivité se compte à partir de maintenant.
                    s = new Suivi { Cpu = g.TempsProcesseur, DerniereActivite = maintenant };
                    _suivis[g.Nom] = s;
                }
                else
                {
                    double deltaS = (g.TempsProcesseur - s.Cpu).TotalSeconds;
                    // Delta négatif : un processus du groupe s'est terminé, on ne peut pas conclure.
                    bool estActif = deltaS < 0 || deltaS > seuilCpuS
                        || string.Equals(g.Nom, nomPremierPlan, StringComparison.OrdinalIgnoreCase);
                    if (estActif) s.DerniereActivite = maintenant;
                    s.Cpu = g.TempsProcesseur;
                }
                g.DerniereActivite = s.DerniereActivite;
            }

            // Libellé pour tous : le mode automatique peut proposer de fermer n'importe lequel.
            // Le cache évite de relire l'exe à chaque relevé.
            List<GroupeProcessus> tries = groupes.Values.OrderByDescending(g => g.PriveeOctets).ToList();
            foreach (GroupeProcessus g in tries) g.Libelle = LibellePour(g);
            return tries;
        }

        private Dictionary<string, GroupeProcessus> RegrouperProcessus()
        {
            Dictionary<string, GroupeProcessus> groupes = new Dictionary<string, GroupeProcessus>(StringComparer.OrdinalIgnoreCase);
            foreach (Process p in Process.GetProcesses())
            {
                using (p)
                {
                    // Les services (session 0) ne sont pas à nous : on ne les montre pas.
                    if (p.SessionId != _session || EstProtege(p.ProcessName)) continue;

                    GroupeProcessus g;
                    if (!groupes.TryGetValue(p.ProcessName, out g))
                    {
                        g = new GroupeProcessus { Nom = p.ProcessName, Libelle = p.ProcessName };
                        g.Chemin = CheminPour(p.ProcessName, p.Id);
                        groupes[p.ProcessName] = g;
                    }
                    g.PriveeOctets += p.PrivateMemorySize64;
                    g.Ids.Add(p.Id);
                    try { g.TempsProcesseur += p.TotalProcessorTime; }
                    catch (Win32Exception) { }          // processus protégé : pas d'accès à son temps processeur
                    catch (InvalidOperationException) { } // processus terminé entre-temps
                }
            }
            return groupes;
        }

        // Chemin de l'exe, lu une seule fois par nom. QueryFullProcessImageName se contente
        // du droit de lecture limité : il marche aussi sur les processus lancés en administrateur.
        private string CheminPour(string nom, int pid)
        {
            string chemin;
            if (_chemins.TryGetValue(nom, out chemin)) return chemin;

            chemin = "";
            IntPtr h = Natif.OpenProcess(Natif.PROCESS_QUERY_LIMITED_INFORMATION, false, pid);
            if (h != IntPtr.Zero)
            {
                try
                {
                    StringBuilder tampon = new StringBuilder(1024);
                    int taille = tampon.Capacity;
                    if (Natif.QueryFullProcessImageName(h, 0, tampon, ref taille)) chemin = tampon.ToString();
                }
                finally { Natif.CloseHandle(h); }
            }
            _chemins[nom] = chemin;
            return chemin;
        }

        public static string NomPremierPlan()
        {
            uint pid;
            Natif.GetWindowThreadProcessId(Natif.GetForegroundWindow(), out pid);
            try
            {
                using (Process p = Process.GetProcessById((int)pid)) return p.ProcessName;
            }
            catch (ArgumentException) { return null; }
        }

        // Nom lisible (« Microsoft Edge » plutôt que « msedge »), lu une fois puis gardé en cache.
        private string LibellePour(GroupeProcessus g)
        {
            string libelle;
            if (_libelles.TryGetValue(g.Nom, out libelle)) return libelle;

            libelle = g.Nom;
            foreach (int id in g.Ids)
            {
                try
                {
                    using (Process p = Process.GetProcessById(id))
                    {
                        string description = p.MainModule.FileVersionInfo.FileDescription;
                        if (!string.IsNullOrWhiteSpace(description)) libelle = description.Trim();
                    }
                    break;
                }
                catch (Win32Exception) { }          // processus élevé : nom technique en repli
                catch (ArgumentException) { }       // terminé entre-temps
                catch (InvalidOperationException) { }
            }
            _libelles[g.Nom] = libelle;
            return libelle;
        }
    }
}
