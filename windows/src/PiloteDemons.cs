// Pilote des démons de compilation Java (Gradle, Kotlin) : après une compilation Android,
// Flutter ou Java, ils restent en mémoire des heures (3 h par défaut pour Gradle) pour
// accélérer la suivante, souvent 0,5 à 1,5 Go chacun (OpenJDK à 1,3 Go vu le 2026-11-12).
//
// Un démon au repos ne contient aucun travail de l'utilisateur : la compilation suivante en
// relance un, seulement un peu plus lentement. Il est donc arrêté sans question, ce que
// « gradle --stop » ferait aussi. On le reconnaît à la classe principale de sa ligne de
// commande, jamais au seul nom « java », que portent aussi des applis (Minecraft, éditeurs).
// Son activité se mesure processus par processus : le groupe « java » peut mêler un démon
// endormi et une appli active.

using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.InteropServices;

namespace RamWatch
{
    internal sealed class PiloteDemons : IPilote
    {
        private static readonly string[] NomsJava = { "java", "javaw" };
        // Classe principale → nom affiché. Ce sont les points d'entrée documentés des deux démons.
        private static readonly Dictionary<string, string> Demons = new Dictionary<string, string>
        {
            { "org.gradle.launcher.daemon.bootstrap.GradleDaemon", "Gradle" },
            { "org.jetbrains.kotlin.daemon.KotlinCompileDaemon", "Kotlin" }
        };
        // Actif s'il a consommé plus de 1 % d'un cœur depuis le relevé précédent.
        private const double SEUIL_ACTIVITE = 0.01;
        private const int TAILLE_LIGNE_MAX_OCTETS = 64 * 1024;

        private sealed class Demon
        {
            public string Type;
            public long CpuTicks;          // noyau + utilisateur, unités de 100 ns
            public DateTime Releve;
            public DateTime DerniereActivite;
            public long PriveeOctets;
        }

        private readonly Dictionary<int, Demon> _demons = new Dictionary<int, Demon>();
        private readonly HashSet<int> _autresJava = new HashSet<int>(); // ligne déjà lue : pas un démon
        private string _explication = "";

        public string Nom { get { return "Démons Java"; } }
        public string Explication { get { return _explication; } }
        public string ProtectionSiOccupe { get { return ""; } }
        public bool UneLiberationParRepos { get { return false; } } // un nouveau démon renaît à la compilation suivante
        public long TailleMinOctets { get { return Seuils.TAILLE_MIN_DEGONFLAGE_OCTETS; } }
        public bool EstOccupe { get { return false; } }              // un démon actif n'est jamais arrêté, inutile de protéger
        public DateTime DerniereActivite { get { return DateTime.MinValue; } } // repos jugé démon par démon
        public bool PeutLiberer { get { return DemonsAuRepos().Any(); } }

        // Le groupe « java » reste dégonflable : il peut contenir d'autres applis.
        public bool EstConcerne(GroupeProcessus g) { return false; }

        public long OctetsGeres(List<GroupeProcessus> groupes)
        {
            return DemonsAuRepos().Sum(paire => paire.Value.PriveeOctets);
        }

        public void Actualiser(List<GroupeProcessus> groupes, bool groupesFrais)
        {
            if (!groupesFrais) return;
            HashSet<int> vivants = new HashSet<int>();
            foreach (GroupeProcessus g in groupes.Where(g => NomsJava.Contains(g.Nom, StringComparer.OrdinalIgnoreCase)))
                foreach (int pid in g.Ids)
                {
                    vivants.Add(pid);
                    Suivre(pid);
                }
            // Processus terminés : on oublie leurs identifiants, Windows les réattribuera.
            foreach (int pid in _demons.Keys.Where(p => !vivants.Contains(p)).ToList()) _demons.Remove(pid);
            _autresJava.RemoveWhere(p => !vivants.Contains(p));
        }

        public void Liberer(List<GroupeProcessus> groupes)
        {
            List<string> arretes = new List<string>();
            foreach (KeyValuePair<int, Demon> paire in DemonsAuRepos().ToList())
            {
                if (!Arreter(paire.Key)) continue;
                arretes.Add(paire.Value.Type);
                _demons.Remove(paire.Key);
            }
            _explication = arretes.Count + (arretes.Count > 1 ? " démons arrêtés (" : " démon arrêté (")
                + string.Join(", ", arretes.Distinct()) + "), au repos depuis " + Seuils.InactiviteMin + " min";
        }

        private IEnumerable<KeyValuePair<int, Demon>> DemonsAuRepos()
        {
            return _demons.Where(p => (DateTime.Now - p.Value.DerniereActivite).TotalMinutes >= Seuils.InactiviteMin);
        }

        private void Suivre(int pid)
        {
            if (_autresJava.Contains(pid)) return;
            Demon demon;
            if (!_demons.TryGetValue(pid, out demon))
            {
                string type = TypeDeDemon(LireLigneDeCommande(pid));
                if (type == null) { _autresJava.Add(pid); return; }
                // Premier relevé : on ne sait rien de son passé, le repos se compte à partir de maintenant.
                demon = new Demon { Type = type, Releve = DateTime.Now, DerniereActivite = DateTime.Now, CpuTicks = -1 };
                _demons[pid] = demon;
            }
            MesurerDemon(pid, demon);
        }

        private static void MesurerDemon(int pid, Demon demon)
        {
            IntPtr h = Natif.OpenProcess(Natif.PROCESS_QUERY_LIMITED_INFORMATION, false, pid);
            if (h == IntPtr.Zero) return;
            try
            {
                long creation, fin, noyau, utilisateur;
                if (Natif.GetProcessTimes(h, out creation, out fin, out noyau, out utilisateur))
                {
                    long cpu = noyau + utilisateur;
                    DateTime maintenant = DateTime.Now;
                    double intervalleTicks = (maintenant - demon.Releve).Ticks;
                    if (demon.CpuTicks >= 0 && intervalleTicks > 0 && (cpu - demon.CpuTicks) / intervalleTicks > SEUIL_ACTIVITE)
                        demon.DerniereActivite = maintenant;
                    demon.CpuTicks = cpu;
                    demon.Releve = maintenant;
                }
                Natif.PROCESS_MEMORY_COUNTERS_EX compteurs;
                if (Natif.GetProcessMemoryInfo(h, out compteurs, (uint)Marshal.SizeOf(typeof(Natif.PROCESS_MEMORY_COUNTERS_EX))))
                    demon.PriveeOctets = (long)compteurs.PrivateUsage.ToUInt64();
            }
            finally { Natif.CloseHandle(h); }
        }

        private static string TypeDeDemon(string ligne)
        {
            if (string.IsNullOrEmpty(ligne)) return null;
            foreach (KeyValuePair<string, string> d in Demons)
                if (ligne.IndexOf(d.Key, StringComparison.Ordinal) >= 0) return d.Value;
            return null;
        }

        private static bool Arreter(int pid)
        {
            IntPtr h = Natif.OpenProcess(Natif.PROCESS_TERMINATE, false, pid);
            if (h == IntPtr.Zero) return false;
            try { return Natif.TerminateProcess(h, 1); }
            finally { Natif.CloseHandle(h); }
        }

        /// <summary>Ligne de commande d'un processus, ou null si Windows la refuse.</summary>
        public static string LireLigneDeCommande(int pid)
        {
            IntPtr h = Natif.OpenProcess(Natif.PROCESS_QUERY_LIMITED_INFORMATION, false, pid);
            if (h == IntPtr.Zero) return null;
            IntPtr tampon = Marshal.AllocHGlobal(TAILLE_LIGNE_MAX_OCTETS);
            try
            {
                int requise;
                if (Natif.NtQueryInformationProcess(h, Natif.PROCESS_COMMAND_LINE_INFORMATION, tampon, TAILLE_LIGNE_MAX_OCTETS, out requise) != 0)
                    return null;
                // Le tampon commence par une UNICODE_STRING : longueur en octets, puis pointeur vers le texte.
                int longueur = (ushort)Marshal.ReadInt16(tampon);
                IntPtr texte = Marshal.ReadIntPtr(tampon, IntPtr.Size);
                return Marshal.PtrToStringUni(texte, longueur / 2);
            }
            finally
            {
                Marshal.FreeHGlobal(tampon);
                Natif.CloseHandle(h);
            }
        }
    }
}
