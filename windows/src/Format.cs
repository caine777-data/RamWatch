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

        /// <summary>« 410 Mo » sous le gigaoctet, « 1,8 Go » au-delà : la page Démarrage parle de petites tailles.</summary>
        public static string Taille(long octets)
        {
            if (octets < GO) return Math.Max(1, (long)Math.Round(octets / 1048576.0)) + " Mo";
            return Go(octets);
        }

        public static string Duree(TimeSpan duree)
        {
            if (duree.TotalHours < 1) return (int)duree.TotalMinutes + " min";
            return (int)duree.TotalHours + " h " + duree.Minutes.ToString("00");
        }

        /// <summary>« A, B, C et 4 autres » : une liste qui tient sur une ligne du journal.</summary>
        public static string Enumeration(System.Collections.Generic.IList<string> elements, int maximum)
        {
            if (elements.Count <= maximum) return string.Join(", ", elements);
            int reste = elements.Count - maximum;
            return string.Join(", ", System.Linq.Enumerable.Take(elements, maximum))
                + " et " + reste + (reste > 1 ? " autres" : " autre");
        }

        public static string Inactivite(GroupeProcessus groupe)
        {
            if (groupe.Inactivite.TotalMinutes < 1) return "actif";
            return "inactif depuis " + Duree(groupe.Inactivite);
        }
    }
}
