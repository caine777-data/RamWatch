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
        public const int PROCESS_MEMORY_PRIORITY = 0;   // classe ProcessMemoryPriority
        public const uint MEMORY_PRIORITY_LOW = 2;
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
    }
}
