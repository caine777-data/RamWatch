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

namespace RamWatch
{
    internal static class Actions
    {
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

        /// <summary>Demande poliment la fermeture, comme un clic sur la croix : l'appli peut
        /// proposer d'enregistrer. Renvoie le nombre de fenêtres sollicitées (0 = aucune fenêtre).</summary>
        public static int DemanderFermeture(GroupeProcessus groupe)
        {
            List<Process> processus = ProcessusDuGroupe(groupe, true);
            int nbFenetres = processus.Count(p => p.MainWindowHandle != IntPtr.Zero && p.CloseMainWindow());
            Liberer(processus);
            return nbFenetres;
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
