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
        // Cœurs occupés en moyenne depuis le relevé précédent (1 = un cœur entier). 0 au premier relevé.
        public double Coeurs;
        public DateTime DerniereActivite;
        public string Chemin;      // exe du premier processus du groupe, pour reconnaître un jeu
        public string Protection;  // raison de ne pas y toucher, ou null ; rempli par Protections.Analyser
        public bool AUneFenetre;   // une fenêtre visible : seule une telle appli peut être fermée poliment ; idem
        public readonly List<int> Ids = new List<int>();

        public TimeSpan Inactivite { get { return Horloge.Maintenant() - DerniereActivite; } }
    }

    internal sealed class SuiviProcessus
    {
        // Un groupe est « actif » s'il consomme plus de 1 % du processeur total sur la période :
        // sous ce seuil, Claude ou Edge en arrière-plan ne font que de l'entretien.
        private const double SEUIL_ACTIVITE = 0.01;
        private const long TAILLE_MIN_LIBELLE_OCTETS = 50L * 1024 * 1024;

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
        // Temps processeur de chaque processus au relevé précédent. Compté par processus et non par
        // groupe : quand un processus d'Edge se termine, la somme du groupe baisse et le calcul par
        // groupe ne donnait rien pendant ce relevé.
        private Dictionary<int, long> _cpuAvant = new Dictionary<int, long>();
        private Dictionary<int, long> _cpuNouveau = new Dictionary<int, long>();
        private double _intervalleS = 1;
        private int _tailleTampon = 512 * 1024; // grandit au besoin puis reste à la bonne taille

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
            _intervalleS = intervalleS;
            Dictionary<int, long> echange = _cpuAvant;
            _cpuAvant = _cpuNouveau;
            _cpuNouveau = echange;
            _cpuNouveau.Clear();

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

            // Libellé seulement à partir de 50 Mo : en dessous, aucune appli n'est affichée ni traitée
            // (les seuils d'action commencent à 100 Mo), et lire la description de 90 exe bloquait
            // le premier relevé 6 s (mesure du 2026-11-12). Le cache évite de relire l'exe ensuite.
            List<GroupeProcessus> tries = groupes.Values.OrderByDescending(g => g.PriveeOctets).ToList();
            foreach (GroupeProcessus g in tries)
                if (g.PriveeOctets >= TAILLE_MIN_LIBELLE_OCTETS) g.Libelle = LibellePour(g);
            return tries;
        }

        private Dictionary<string, GroupeProcessus> RegrouperProcessus()
        {
            Dictionary<string, GroupeProcessus> groupes = new Dictionary<string, GroupeProcessus>(StringComparer.OrdinalIgnoreCase);
            IntPtr tampon = LireListeProcessus();
            try
            {
                int decalage = 0;
                while (true)
                {
                    IntPtr entree = new IntPtr(tampon.ToInt64() + decalage);
                    Natif.SYSTEM_PROCESS_INFORMATION info = (Natif.SYSTEM_PROCESS_INFORMATION)
                        Marshal.PtrToStructure(entree, typeof(Natif.SYSTEM_PROCESS_INFORMATION));
                    AjouterAuGroupe(groupes, info);
                    if (info.NextEntryOffset == 0) break;
                    decalage += (int)info.NextEntryOffset;
                }
            }
            finally { Marshal.FreeHGlobal(tampon); }
            return groupes;
        }

        private void AjouterAuGroupe(Dictionary<string, GroupeProcessus> groupes, Natif.SYSTEM_PROCESS_INFORMATION info)
        {
            // Les services (session 0) ne sont pas à nous : on ne les montre pas.
            // Le processus inactif (pid 0) n'a pas de nom et vit lui aussi en session 0.
            if (info.SessionId != _session || info.NomTampon == IntPtr.Zero) return;
            string nom = NomCourt(Marshal.PtrToStringUni(info.NomTampon, info.NomLongueur / 2));
            if (EstProtege(nom)) return;

            int pid = info.UniqueProcessId.ToInt32();
            GroupeProcessus g;
            if (!groupes.TryGetValue(nom, out g))
            {
                g = new GroupeProcessus { Nom = nom, Libelle = nom };
                g.Chemin = CheminPour(nom, pid);
                groupes[nom] = g;
            }
            g.PriveeOctets += info.PrivatePageCount.ToInt64();
            g.Ids.Add(pid);
            long cpu = info.UserTime + info.KernelTime;
            g.TempsProcesseur += new TimeSpan(cpu);
            long avant;
            // Un processus né depuis le relevé précédent n'a pas de point de départ : il compte au suivant.
            if (_cpuAvant.TryGetValue(pid, out avant) && cpu >= avant)
                g.Coeurs += (cpu - avant) / 1e7 / _intervalleS;
            _cpuNouveau[pid] = cpu;
        }

        // Même nom que Process.ProcessName (« msedge » pour « msedge.exe ») : les listes des réglages
        // et le reste du code s'appuient dessus.
        private static string NomCourt(string nomImage)
        {
            return nomImage.EndsWith(".exe", StringComparison.OrdinalIgnoreCase)
                ? nomImage.Substring(0, nomImage.Length - 4)
                : nomImage;
        }

        // Tampon rempli par Windows ; à libérer par l'appelant (FreeHGlobal). La liste grandit
        // entre deux appels quand des processus naissent : on agrandit et on recommence.
        private IntPtr LireListeProcessus()
        {
            while (true)
            {
                IntPtr tampon = Marshal.AllocHGlobal(_tailleTampon);
                Natif.SYSTEM_SESSION_PROCESS_INFORMATION demande = new Natif.SYSTEM_SESSION_PROCESS_INFORMATION
                {
                    SessionId = (uint)_session,
                    TailleTampon = (uint)_tailleTampon,
                    Tampon = tampon
                };
                int requise;
                uint statut = Natif.NtQuerySystemInformation(Natif.SYSTEM_SESSION_PROCESS_INFORMATION_CLASSE,
                    ref demande, Marshal.SizeOf(typeof(Natif.SYSTEM_SESSION_PROCESS_INFORMATION)), out requise);
                if (statut == 0) return tampon;

                Marshal.FreeHGlobal(tampon);
                if (statut != Natif.STATUS_INFO_LENGTH_MISMATCH)
                    throw new Win32Exception("Liste des processus illisible (statut 0x" + statut.ToString("X8") + ")");
                // Marge de 64 Ko : la taille requise est déjà dépassée au prochain appel si un processus naît.
                _tailleTampon = Math.Max(_tailleTampon * 2, requise + 64 * 1024);
            }
        }

        // Chemin de l'exe, lu une seule fois par nom. QueryFullProcessImageName se contente
        // du droit de lecture limité : il marche aussi sur les processus lancés en administrateur.
        private string CheminPour(string nom, int pid)
        {
            string chemin;
            if (_chemins.TryGetValue(nom, out chemin)) return chemin;

            chemin = LireChemin(pid);
            _chemins[nom] = chemin;
            return chemin;
        }

        // Chemin complet de l'exe d'un processus, ou "" si Windows refuse (processus protégé, terminé).
        private static string LireChemin(int pid)
        {
            IntPtr h = Natif.OpenProcess(Natif.PROCESS_QUERY_LIMITED_INFORMATION, false, pid);
            if (h == IntPtr.Zero) return "";
            try
            {
                StringBuilder tampon = new StringBuilder(1024);
                int taille = tampon.Capacity;
                return Natif.QueryFullProcessImageName(h, 0, tampon, ref taille) ? tampon.ToString() : "";
            }
            finally { Natif.CloseHandle(h); }
        }

        /// <summary>Nom (au sens de Process.ProcessName) de l'appli au premier plan, ou null.</summary>
        /// <remarks>Surtout pas Process.GetProcessById(pid).ProcessName : .NET Framework relit alors la
        /// liste de tous les processus du système, 170 ms sur le PC de Cédric, et cette fonction est
        /// appelée à chaque relevé (mesure du 2026-11-12, cause principale des 4 % de processeur).</remarks>
        public static string NomPremierPlan()
        {
            uint pid;
            Natif.GetWindowThreadProcessId(Natif.GetForegroundWindow(), out pid);
            if (pid == 0) return null;
            string chemin = LireChemin((int)pid);
            return chemin.Length == 0 ? null : NomCourt(System.IO.Path.GetFileName(chemin));
        }

        // Nom lisible (« Microsoft Edge » plutôt que « msedge »), lu une fois puis gardé en cache.
        // Lu dans le fichier de l'exe et non par Process.MainModule, qui relit tous les processus.
        private string LibellePour(GroupeProcessus g)
        {
            string libelle;
            if (_libelles.TryGetValue(g.Nom, out libelle)) return libelle;

            libelle = g.Nom;
            if (g.Chemin.Length > 0)
            {
                try
                {
                    string description = FileVersionInfo.GetVersionInfo(g.Chemin).FileDescription;
                    if (!string.IsNullOrWhiteSpace(description)) libelle = description.Trim();
                }
                catch (System.IO.FileNotFoundException) { } // exe supprimé depuis (mise à jour en cours) : nom technique
            }
            _libelles[g.Nom] = libelle;
            return libelle;
        }
    }
}
