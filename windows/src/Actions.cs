// Actions sur un groupe de processus : dégonfler, demander la fermeture, forcer,
// changer la priorité mémoire.
//
// Dégonfler vide la mémoire de travail : la RAM physique se libère, mais la mémoire
// engagée (commit) ne change pas, car les pages partent vers le fichier d'échange.
// Seule la fermeture fait baisser le commit.
//
// Performance : on relève les processus du groupe en UN appel (GetProcessesByName) et on
// lit leurs valeurs dans ce relevé. GetProcessById ou Refresh() par processus reparcourent
// toute la liste de Windows à chaque appel : le dégonflage d'Edge (27 processus) prenait
// 14 à 20 s, presque tout en relectures (mesuré le 2026-11-07).

using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Linq;
using System.Text;

namespace RamWatch
{
    internal static class Actions
    {
        // Délai après la demande de fermeture au-delà duquel une appli encore vivante mais sans
        // fenêtre est considérée comme cachée près de l'horloge (le temps que ses fenêtres se ferment).
        public const int DELAI_AVANT_CACHEE_S = 3;

        /// <summary>Vide la mémoire de travail de chaque processus du groupe.
        /// Renvoie le nombre d'octets de RAM physique rendus.</summary>
        public static long Degonfler(GroupeProcessus groupe)
        {
            List<Process> processus = ProcessusDuGroupe(groupe, false);
            long avant = processus.Sum(p => LireWorkingSet(p));
            foreach (Process p in processus)
            {
                IntPtr h = Natif.OpenProcess(Natif.PROCESS_QUERY_LIMITED_INFORMATION | Natif.PROCESS_SET_QUOTA, false, p.Id);
                if (h == IntPtr.Zero) continue; // accès refusé (processus élevé) : on passe au suivant
                try { Natif.EmptyWorkingSet(h); }
                finally { Natif.CloseHandle(h); }
            }
            Liberer(processus);

            // Second relevé groupé pour mesurer ce qui a été rendu.
            List<Process> apres = ProcessusDuGroupe(groupe, false);
            long reste = apres.Sum(p => LireWorkingSet(p));
            Liberer(apres);
            return Math.Max(0, avant - reste);
        }

        /// <summary>Demande poliment la fermeture, comme un clic sur la croix de CHAQUE fenêtre
        /// de l'appli : elle peut proposer d'enregistrer. Renvoie le nombre de fenêtres
        /// sollicitées (0 = aucune fenêtre).</summary>
        /// <remarks>Avant la 0.5.4, seule la « fenêtre principale » de .NET était fermée : une appli
        /// à plusieurs fenêtres restait ouverte, et une appli du Microsoft Store n'était jamais
        /// trouvée, sa fenêtre appartenant au processus ApplicationFrameHost (retour de Cédric).</remarks>
        public static int DemanderFermeture(GroupeProcessus groupe)
        {
            List<IntPtr> fenetres = FenetresDuGroupe(groupe);
            foreach (IntPtr fenetre in fenetres) Natif.PostMessage(fenetre, Natif.WM_CLOSE, IntPtr.Zero, IntPtr.Zero);
            return fenetres.Count;
        }

        /// <summary>Vrai si l'appli a encore une fenêtre visible. Une appli vivante SANS fenêtre
        /// après une demande de fermeture s'est cachée près de l'horloge.</summary>
        public static bool AUneFenetreVisible(GroupeProcessus groupe)
        {
            return FenetresDuGroupe(groupe).Count > 0;
        }

        // Fenêtres visibles et titrées de l'appli, en un seul parcours. Pour une appli du Store,
        // la fenêtre visible est un cadre « ApplicationFrameWindow » d'ApplicationFrameHost ;
        // on la reconnaît à la fenêtre enfant « Windows.UI.Core.CoreWindow » qui appartient à l'appli.
        private static List<IntPtr> FenetresDuGroupe(GroupeProcessus groupe)
        {
            HashSet<int> pids = new HashSet<int>(groupe.Ids);
            List<IntPtr> trouvees = new List<IntPtr>();
            StringBuilder tampon = new StringBuilder(256);
            Natif.RappelFenetre rappel = delegate(IntPtr fenetre, IntPtr parametre)
            {
                if (!Natif.IsWindowVisible(fenetre)) return true;
                tampon.Length = 0;
                if (Natif.GetWindowText(fenetre, tampon, tampon.Capacity) == 0) return true;
                uint pid;
                Natif.GetWindowThreadProcessId(fenetre, out pid);
                if (pids.Contains((int)pid) || EstCadreDuStorePour(fenetre, pids)) trouvees.Add(fenetre);
                return true;
            };
            Natif.EnumWindows(rappel, IntPtr.Zero);
            GC.KeepAlive(rappel);
            return trouvees;
        }

        private static bool EstCadreDuStorePour(IntPtr cadre, HashSet<int> pids)
        {
            StringBuilder classe = new StringBuilder(64);
            Natif.GetClassName(cadre, classe, classe.Capacity);
            if (classe.ToString() != "ApplicationFrameWindow") return false;

            bool trouve = false;
            Natif.RappelFenetre rappel = delegate(IntPtr enfant, IntPtr parametre)
            {
                uint pid;
                Natif.GetWindowThreadProcessId(enfant, out pid);
                if (pids.Contains((int)pid)) { trouve = true; return false; } // arrêt du parcours
                return true;
            };
            Natif.EnumChildWindows(cadre, rappel, IntPtr.Zero);
            GC.KeepAlive(rappel);
            return trouve;
        }

        /// <summary>Nombre de processus du groupe encore vivants (appelé chaque seconde pendant une fermeture).</summary>
        public static int CompterVivants(GroupeProcessus groupe)
        {
            List<Process> processus = ProcessusDuGroupe(groupe, true);
            int vivants = processus.Count;
            Liberer(processus);
            return vivants;
        }

        /// <summary>Termine les processus sans leur demander leur avis. Réservé au clic explicite
        /// et aux lanceurs sans fenêtre en mode automatique.</summary>
        public static void Forcer(GroupeProcessus groupe)
        {
            List<Process> processus = ProcessusDuGroupe(groupe, false);
            foreach (Process p in processus)
            {
                try { p.Kill(); }
                catch (Win32Exception) { }          // accès refusé ou déjà en cours d'arrêt
                catch (InvalidOperationException) { } // déjà terminé
            }
            Liberer(processus);
        }

        /// <summary>Change la priorité mémoire d'un processus : en priorité basse, Windows retire
        /// ses pages de la RAM avant celles des autres. Renvoie faux si l'accès est refusé.</summary>
        public static bool ChangerPrioriteMemoire(int pid, uint priorite)
        {
            IntPtr h = Natif.OpenProcess(Natif.PROCESS_SET_INFORMATION, false, pid);
            if (h == IntPtr.Zero) return false;
            try
            {
                Natif.MEMORY_PRIORITY_INFORMATION info = new Natif.MEMORY_PRIORITY_INFORMATION { MemoryPriority = priorite };
                return Natif.SetProcessInformation(h, Natif.PROCESS_MEMORY_PRIORITY, ref info,
                    System.Runtime.InteropServices.Marshal.SizeOf(typeof(Natif.MEMORY_PRIORITY_INFORMATION)));
            }
            finally { Natif.CloseHandle(h); }
        }

        /// <summary>Met un processus en mode efficacité (EcoQoS) et, s'il était en priorité normale,
        /// un cran en dessous : c'est ce que fait le Gestionnaire des tâches. Renvoie faux si l'accès
        /// est refusé ; prioriteBaissee dit si la priorité a été touchée, pour la rendre à l'identique.</summary>
        public static bool Ralentir(int pid, out bool prioriteBaissee)
        {
            prioriteBaissee = false;
            IntPtr h = Natif.OpenProcess(Natif.PROCESS_SET_INFORMATION | Natif.PROCESS_QUERY_LIMITED_INFORMATION, false, pid);
            if (h == IntPtr.Zero) return false;
            try
            {
                if (!DefinirEconomie(h, true)) return false;
                // Une priorité choisie par l'utilisateur (haute, basse) n'est pas la nôtre : on n'y touche pas.
                if (Natif.GetPriorityClass(h) == Natif.NORMAL_PRIORITY_CLASS)
                    prioriteBaissee = Natif.SetPriorityClass(h, Natif.BELOW_NORMAL_PRIORITY_CLASS);
                return true;
            }
            finally { Natif.CloseHandle(h); }
        }

        /// <summary>Annule Ralentir : Windows redécide seul de l'économie, la priorité redevient normale
        /// si c'est nous qui l'avions baissée (et que personne ne l'a changée depuis).</summary>
        public static void RendreVitesse(int pid, bool prioriteBaissee)
        {
            IntPtr h = Natif.OpenProcess(Natif.PROCESS_SET_INFORMATION | Natif.PROCESS_QUERY_LIMITED_INFORMATION, false, pid);
            if (h == IntPtr.Zero) return; // terminé entre-temps : rien à rendre
            try
            {
                DefinirEconomie(h, false);
                if (prioriteBaissee && Natif.GetPriorityClass(h) == Natif.BELOW_NORMAL_PRIORITY_CLASS)
                    Natif.SetPriorityClass(h, Natif.NORMAL_PRIORITY_CLASS);
            }
            finally { Natif.CloseHandle(h); }
        }

        private static bool DefinirEconomie(IntPtr h, bool active)
        {
            Natif.PROCESS_POWER_THROTTLING_STATE etat = new Natif.PROCESS_POWER_THROTTLING_STATE
            {
                Version = Natif.PROCESS_POWER_THROTTLING_CURRENT_VERSION,
                ControlMask = active ? Natif.PROCESS_POWER_THROTTLING_EXECUTION_SPEED : 0,
                StateMask = active ? Natif.PROCESS_POWER_THROTTLING_EXECUTION_SPEED : 0
            };
            return Natif.SetProcessInformation(h, Natif.PROCESS_POWER_THROTTLING, ref etat,
                System.Runtime.InteropServices.Marshal.SizeOf(typeof(Natif.PROCESS_POWER_THROTTLING_STATE)));
        }

        /// <summary>Date de création d'un processus (unités FILETIME), ou 0 s'il n'existe plus.
        /// Sert à reconnaître un identifiant que Windows aurait réattribué à un autre processus.</summary>
        public static long LireCreation(int pid)
        {
            IntPtr h = Natif.OpenProcess(Natif.PROCESS_QUERY_LIMITED_INFORMATION, false, pid);
            if (h == IntPtr.Zero) return 0;
            try
            {
                long creation, fin, noyau, utilisateur;
                return Natif.GetProcessTimes(h, out creation, out fin, out noyau, out utilisateur) ? creation : 0;
            }
            finally { Natif.CloseHandle(h); }
        }

        // Processus vivants du groupe, relevés en un seul appel.
        // seulementConnus : ne garder que les identifiants du relevé d'origine. Indispensable pour
        // compter ceux qui restent après une fermeture : l'appli relancée entre-temps a d'autres
        // identifiants et ne doit pas faire croire que la fermeture a échoué.
        private static List<Process> ProcessusDuGroupe(GroupeProcessus groupe, bool seulementConnus)
        {
            int session = Process.GetCurrentProcess().SessionId;
            HashSet<int> connus = new HashSet<int>(groupe.Ids);
            List<Process> retenus = new List<Process>();
            foreach (Process p in Process.GetProcessesByName(groupe.Nom))
            {
                if (p.SessionId == session && (!seulementConnus || connus.Contains(p.Id))) retenus.Add(p);
                else p.Dispose();
            }
            return retenus;
        }

        // Valeur déjà présente dans le relevé groupé. Surtout pas de Refresh() : il reparcourt
        // tout le système à chaque appel (10 s pour les 27 processus d'Edge, mesuré le 2026-11-07).
        private static long LireWorkingSet(Process p)
        {
            try { return p.WorkingSet64; }
            catch (InvalidOperationException) { return 0; } // terminé entre-temps
        }

        private static void Liberer(List<Process> processus)
        {
            foreach (Process p in processus) p.Dispose();
        }
    }
}
