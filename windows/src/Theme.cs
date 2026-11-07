// Couleurs de RamWatch : niveaux d'alerte et palettes claire et sombre.
// Le panneau et les avis suivent le mode des applications choisi dans Windows
// (Paramètres > Personnalisation > Couleurs). L'icône, blanche sur sa pastille, n'en dépend pas.

using System.Drawing;
using Microsoft.Win32;

namespace RamWatch
{
    internal static class Theme
    {
        public static readonly Color Vert = Color.FromArgb(0x1D, 0x9E, 0x75);
        public static readonly Color Orange = Color.FromArgb(0xEF, 0x9F, 0x27);
        public static readonly Color Rouge = Color.FromArgb(0xE2, 0x4B, 0x4A);

        private const string CLE_THEME = @"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize";

        public sealed class Palette
        {
            public Color Fond;
            public Color Texte;
            public Color TexteSecondaire;
            public Color Bordure;
            public Color Piste;
            public Color Survol;
        }

        /// <summary>Couleur d'un niveau d'alerte : 0 vert, 1 orange, 2 rouge (voir EtatMemoire.Niveau).</summary>
        public static Color CouleurNiveau(int niveau)
        {
            if (niveau >= 2) return Rouge;
            if (niveau == 1) return Orange;
            return Vert;
        }

        public static Palette Courante()
        {
            // Teintes des menus volants de Windows 11, pour que le panneau ait l'air natif.
            if (LireReglage("AppsUseLightTheme") == 0)
                return new Palette
                {
                    Fond = Color.FromArgb(0x2B, 0x2B, 0x2B),
                    Texte = Color.FromArgb(0xF3, 0xF3, 0xF3),
                    TexteSecondaire = Color.FromArgb(0xB4, 0xB2, 0xA9),
                    Bordure = Color.FromArgb(0x45, 0x45, 0x45),
                    Piste = Color.FromArgb(0x45, 0x45, 0x45),
                    Survol = Color.FromArgb(0x3A, 0x3A, 0x3A)
                };
            return new Palette
            {
                Fond = Color.FromArgb(0xF9, 0xF9, 0xF9),
                Texte = Color.FromArgb(0x1A, 0x1A, 0x1A),
                TexteSecondaire = Color.FromArgb(0x5F, 0x5E, 0x5A),
                Bordure = Color.FromArgb(0xDD, 0xDD, 0xDD),
                Piste = Color.FromArgb(0xE3, 0xE3, 0xE3),
                Survol = Color.FromArgb(0xEC, 0xEC, 0xEC)
            };
        }

        // Valeur absente (vieux Windows) : on considère le thème clair, celui par défaut.
        private static int LireReglage(string nom)
        {
            using (RegistryKey cle = Registry.CurrentUser.OpenSubKey(CLE_THEME))
            {
                object valeur = cle == null ? null : cle.GetValue(nom);
                return valeur is int ? (int)valeur : 1;
            }
        }
    }
}
