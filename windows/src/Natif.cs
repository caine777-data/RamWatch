// Appels directs aux API Windows (kernel32, psapi, user32, dwmapi).
// Regroupés ici pour que le reste du code ne manipule que des types .NET.
// Toutes ces fonctions existent depuis Windows 7 ; DwmSetWindowAttribute
// avec l'attribut 33 (coins arrondis) n'a d'effet que sous Windows 11.

using System;
using System.Runtime.InteropServices;

namespace RamWatch
{
    internal static class Natif
    {
        // Droits minimaux pour vider la mémoire de travail d'un autre processus.
        public const uint PROCESS_QUERY_LIMITED_INFORMATION = 0x1000;
        public const uint PROCESS_SET_QUOTA = 0x0100;

        public const int DWMWA_WINDOW_CORNER_PREFERENCE = 33;
        public const int DWMWCP_ROUND = 2;

        // Les compteurs sont exprimés en pages : multiplier par PageSize pour obtenir des octets.
        [StructLayout(LayoutKind.Sequential)]
        public struct PERFORMANCE_INFORMATION
        {
            public uint cb;
            public UIntPtr CommitTotal;
            public UIntPtr CommitLimit;
            public UIntPtr CommitPeak;
            public UIntPtr PhysicalTotal;
            public UIntPtr PhysicalAvailable;
            public UIntPtr SystemCache;
            public UIntPtr KernelTotal;
            public UIntPtr KernelPaged;
            public UIntPtr KernelNonpaged;
            public UIntPtr PageSize;
            public uint HandleCount;
            public uint ProcessCount;
            public uint ThreadCount;
        }

        [DllImport("psapi.dll", SetLastError = true)]
        public static extern bool GetPerformanceInfo(out PERFORMANCE_INFORMATION info, uint taille);

        [DllImport("psapi.dll", SetLastError = true)]
        public static extern bool EmptyWorkingSet(IntPtr processus);

        // Processus d'une seule session en un appel (nom, mémoire privée, temps processeur), sans
        // ouvrir aucun d'eux. Mesures du 2026-11-12 sur le PC de Cédric (580 processus, 13 000 threads) :
        // Process.GetProcesses 170 ms, liste globale (classe 5) 170 ms, liste de la session (classe 53) 13 ms.
        // La classe 53 attend une SYSTEM_SESSION_PROCESS_INFORMATION qui pointe vers le tampon,
        // et y écrit des SYSTEM_PROCESS_INFORMATION comme la classe 5.
        public const int SYSTEM_SESSION_PROCESS_INFORMATION_CLASSE = 53;
        public const uint STATUS_INFO_LENGTH_MISMATCH = 0xC0000004;

        [StructLayout(LayoutKind.Sequential)]
        public struct SYSTEM_SESSION_PROCESS_INFORMATION
        {
            public uint SessionId;
            public uint TailleTampon;
            public IntPtr Tampon;
        }

        // Disposition documentée de SYSTEM_PROCESS_INFORMATION (winternl.h) ; l'alignement séquentiel
        // des IntPtr donne les bons décalages en 32 comme en 64 bits. Les champs non lus restent
        // déclarés : ils fixent la position des suivants.
        [StructLayout(LayoutKind.Sequential)]
        public struct SYSTEM_PROCESS_INFORMATION
        {
            public uint NextEntryOffset;
            public uint NumberOfThreads;
            public long WorkingSetPrivateSize;
            public uint HardFaultCount;
            public uint NumberOfThreadsHighWatermark;
            public ulong CycleTime;
            public long CreateTime;
            public long UserTime;          // unités de 100 ns
            public long KernelTime;        // unités de 100 ns
            public ushort NomLongueur;     // ImageName (UNICODE_STRING), en octets
            public ushort NomLongueurMax;
            public IntPtr NomTampon;
            public int BasePriority;
            public IntPtr UniqueProcessId;
            public IntPtr InheritedFromUniqueProcessId;
            public uint HandleCount;
            public uint SessionId;
            public IntPtr UniqueProcessKey;
            public IntPtr PeakVirtualSize;
            public IntPtr VirtualSize;
            public uint PageFaultCount;
            public IntPtr PeakWorkingSetSize;
            public IntPtr WorkingSetSize;
            public IntPtr QuotaPeakPagedPoolUsage;
            public IntPtr QuotaPagedPoolUsage;
            public IntPtr QuotaPeakNonPagedPoolUsage;
            public IntPtr QuotaNonPagedPoolUsage;
            public IntPtr PagefileUsage;
            public IntPtr PeakPagefileUsage;
            public IntPtr PrivatePageCount; // en octets, malgré son nom : c'est Process.PrivateMemorySize64
        }

        [DllImport("ntdll.dll")]
        public static extern uint NtQuerySystemInformation(int classe, ref SYSTEM_SESSION_PROCESS_INFORMATION demande, int taille, out int tailleRequise);

        [DllImport("kernel32.dll", SetLastError = true)]
        public static extern IntPtr OpenProcess(uint acces, bool heritable, int pid);

        [DllImport("kernel32.dll")]
        public static extern bool CloseHandle(IntPtr handle);

        [DllImport("user32.dll")]
        public static extern bool DestroyIcon(IntPtr icone);

        [DllImport("user32.dll")]
        public static extern bool SetProcessDPIAware();

        [DllImport("user32.dll")]
        public static extern bool SetForegroundWindow(IntPtr fenetre);

        [DllImport("user32.dll")]
        public static extern IntPtr GetForegroundWindow();

        [DllImport("user32.dll")]
        public static extern uint GetWindowThreadProcessId(IntPtr fenetre, out uint pid);

        public const uint PROCESS_SET_INFORMATION = 0x0200;
        public const uint PROCESS_TERMINATE = 0x0001;

        // Ligne de commande d'un autre processus avec le seul droit de lecture limité
        // (ProcessCommandLineInformation, Windows 8.1 et suivants). Le tampon reçoit une
        // UNICODE_STRING suivie du texte. Bien moins coûteux qu'une requête WMI.
        public const int PROCESS_COMMAND_LINE_INFORMATION = 60;

        [DllImport("ntdll.dll")]
        public static extern int NtQueryInformationProcess(IntPtr processus, int classe, IntPtr tampon, int taille, out int tailleRequise);

        [DllImport("kernel32.dll", SetLastError = true)]
        public static extern bool GetProcessTimes(IntPtr processus, out long creation, out long fin, out long noyau, out long utilisateur);

        [DllImport("kernel32.dll", SetLastError = true)]
        public static extern bool TerminateProcess(IntPtr processus, uint codeSortie);

        // Temps cumulés de tous les processeurs (inactif, noyau, utilisateur), en unités de 100 ns.
        // Le temps noyau inclut le temps inactif : occupation = 1 - Δinactif / (Δnoyau + Δutilisateur).
        [DllImport("kernel32.dll", SetLastError = true)]
        public static extern bool GetSystemTimes(out long inactif, out long noyau, out long utilisateur);

        // Mémoire d'un seul processus (PrivateUsage = mémoire privée engagée, comme Process.PrivateMemorySize64).
        [StructLayout(LayoutKind.Sequential)]
        public struct PROCESS_MEMORY_COUNTERS_EX
        {
            public uint cb;
            public uint PageFaultCount;
            public UIntPtr PeakWorkingSetSize;
            public UIntPtr WorkingSetSize;
            public UIntPtr QuotaPeakPagedPoolUsage;
            public UIntPtr QuotaPagedPoolUsage;
            public UIntPtr QuotaPeakNonPagedPoolUsage;
            public UIntPtr QuotaNonPagedPoolUsage;
            public UIntPtr PagefileUsage;
            public UIntPtr PeakPagefileUsage;
            public UIntPtr PrivateUsage;
        }

        [DllImport("psapi.dll", SetLastError = true)]
        public static extern bool GetProcessMemoryInfo(IntPtr processus, out PROCESS_MEMORY_COUNTERS_EX compteurs, uint taille);
        public const int PROCESS_MEMORY_PRIORITY = 0;   // classe ProcessMemoryPriority
        public const uint MEMORY_PRIORITY_LOW = 2;
        public const uint MEMORY_PRIORITY_BELOW_NORMAL = 4; // un cran sous la normale (cinq crans de 1 à 5)
        public const uint MEMORY_PRIORITY_NORMAL = 5;

        // État renvoyé par SHQueryUserNotificationState quand une appli occupe tout l'écran.
        public const int QUNS_BUSY = 2;
        public const int QUNS_RUNNING_D3D_FULL_SCREEN = 3;

        public const int WS_EX_NOACTIVATE = 0x08000000;

        [StructLayout(LayoutKind.Sequential)]
        public struct MEMORY_PRIORITY_INFORMATION
        {
            public uint MemoryPriority;
        }

        [DllImport("kernel32.dll", SetLastError = true)]
        public static extern bool SetProcessInformation(IntPtr processus, int classe,
            ref MEMORY_PRIORITY_INFORMATION info, int taille);

        // Mode efficacité de Windows 11 (EcoQoS) : le processus tourne sur les cœurs économes, à
        // fréquence réduite. ControlMask dit ce que l'on impose, StateMask s'il est actif ;
        // les deux à 0 rendent la décision à Windows, comme avant notre passage.
        public const int PROCESS_POWER_THROTTLING = 4;   // classe ProcessPowerThrottling
        public const uint PROCESS_POWER_THROTTLING_CURRENT_VERSION = 1;
        public const uint PROCESS_POWER_THROTTLING_EXECUTION_SPEED = 1;

        [StructLayout(LayoutKind.Sequential)]
        public struct PROCESS_POWER_THROTTLING_STATE
        {
            public uint Version;
            public uint ControlMask;
            public uint StateMask;
        }

        [DllImport("kernel32.dll", SetLastError = true)]
        public static extern bool SetProcessInformation(IntPtr processus, int classe,
            ref PROCESS_POWER_THROTTLING_STATE info, int taille);

        public const uint NORMAL_PRIORITY_CLASS = 0x20;
        public const uint BELOW_NORMAL_PRIORITY_CLASS = 0x4000;

        [DllImport("kernel32.dll", SetLastError = true)]
        public static extern uint GetPriorityClass(IntPtr processus);

        [DllImport("kernel32.dll", SetLastError = true)]
        public static extern bool SetPriorityClass(IntPtr processus, uint classe);

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        public static extern bool QueryFullProcessImageName(IntPtr processus, int options,
            System.Text.StringBuilder chemin, ref int taille);

        [DllImport("shell32.dll")]
        public static extern int SHQueryUserNotificationState(out int etat);

        public delegate bool RappelFenetre(IntPtr fenetre, IntPtr parametre);

        [DllImport("user32.dll")]
        public static extern bool EnumWindows(RappelFenetre rappel, IntPtr parametre);

        [DllImport("user32.dll")]
        public static extern bool IsWindowVisible(IntPtr fenetre);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        public static extern int GetWindowText(IntPtr fenetre, System.Text.StringBuilder texte, int taille);

        public const uint WM_CLOSE = 0x0010;

        [DllImport("user32.dll")]
        public static extern bool PostMessage(IntPtr fenetre, uint message, IntPtr wParam, IntPtr lParam);

        [DllImport("user32.dll")]
        public static extern bool EnumChildWindows(IntPtr parent, RappelFenetre rappel, IntPtr parametre);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        public static extern int GetClassName(IntPtr fenetre, System.Text.StringBuilder classe, int taille);

        [DllImport("uxtheme.dll", CharSet = CharSet.Unicode)]
        public static extern int SetWindowTheme(IntPtr fenetre, string theme, string idListe);

        [DllImport("dwmapi.dll")]
        public static extern int DwmSetWindowAttribute(IntPtr fenetre, int attribut, ref int valeur, int taille);

        // Réglage « Effets d'animation » de Windows (Accessibilité > Effets visuels) : coupé, RamWatch
        // ne fait plus cligner ni sursauter le hibou et pose ses jauges sans glissement.
        private const uint SPI_GETCLIENTAREAANIMATION = 0x1042;

        [DllImport("user32.dll")]
        private static extern bool SystemParametersInfo(uint action, uint parametre, out bool valeur, uint inutilise);

        /// <summary>Vrai si l'utilisateur garde les animations (valeur par défaut si Windows ne répond pas).</summary>
        public static bool AnimationsActives()
        {
            bool actives;
            return !SystemParametersInfo(SPI_GETCLIENTAREAANIMATION, 0, out actives, 0) || actives;
        }

        // --- Compteurs de performance (PDH), pour le diagnostic « ce n'est pas la mémoire » ---
        // PdhAddEnglishCounter accepte le nom anglais du compteur sur un Windows français : les noms
        // traduits (« Disque physique », « % d'inactivité ») changeraient d'une langue à l'autre.

        public const uint PDH_FMT_DOUBLE = 0x00000200;

        [StructLayout(LayoutKind.Sequential)]
        public struct PDH_FMT_COUNTERVALUE_ITEM
        {
            public IntPtr Nom;          // nom de l'instance (« 1 C: », « svchost#3 »)
            public uint Statut;
            public uint Bourrage;       // alignement de la valeur double sur 8 octets
            public double Valeur;
        }

        [DllImport("pdh.dll", CharSet = CharSet.Unicode)]
        public static extern uint PdhOpenQuery(string source, IntPtr donnee, out IntPtr requete);

        [DllImport("pdh.dll", CharSet = CharSet.Unicode)]
        public static extern uint PdhAddEnglishCounter(IntPtr requete, string chemin, IntPtr donnee, out IntPtr compteur);

        [DllImport("pdh.dll")]
        public static extern uint PdhCollectQueryData(IntPtr requete);

        [DllImport("pdh.dll", CharSet = CharSet.Unicode)]
        public static extern uint PdhGetFormattedCounterArray(IntPtr compteur, uint format, ref uint taille, out uint nombre, IntPtr tampon);

        // --- Alimentation : un processeur bridé sur batterie l'est le plus souvent par l'économie d'énergie ---

        [StructLayout(LayoutKind.Sequential)]
        public struct SYSTEM_POWER_STATUS
        {
            public byte ACLineStatus;   // 0 sur batterie, 1 sur secteur, 255 inconnu
            public byte BatteryFlag;
            public byte BatteryLifePercent;
            public byte SystemStatusFlag;
            public uint BatteryLifeTime;
            public uint BatteryFullLifeTime;
        }

        [DllImport("kernel32.dll")]
        public static extern bool GetSystemPowerStatus(out SYSTEM_POWER_STATUS etat);
    }
}
