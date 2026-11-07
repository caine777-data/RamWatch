// Mise en forme des valeurs affichées (Go, durées), partagée par le panneau,
// les avis et le journal pour que les mêmes chiffres s'écrivent partout pareil.

using System;

namespace RamWatch
{
    internal static class Format
    {
        private const double GO = 1024.0 * 1024 * 1024;

        public static string Go(long octets)
        {
            return (octets / GO).ToString("0.0") + " Go";
        }

        public static string Duree(TimeSpan duree)
        {
            if (duree.TotalHours < 1) return (int)duree.TotalMinutes + " min";
            return (int)duree.TotalHours + " h " + duree.Minutes.ToString("00");
        }

        public static string Inactivite(GroupeProcessus groupe)
        {
            if (groupe.Inactivite.TotalMinutes < 1) return "actif";
            return "inactif depuis " + Duree(groupe.Inactivite);
        }
    }
}
