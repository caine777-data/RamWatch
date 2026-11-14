// Couleurs et polices de la charte « Veilleur de nuit » (CHARTE_GRAPHIQUE.md, validée le 2026-11-14).
// Toute la grande fenêtre les lit ici : une teinte se change à un seul endroit.
// Les contrastes de ces couleurs sont mesurés dans la charte (§ 2) ; en ajouter une demande de les remesurer.

using System;
using System.Drawing;

namespace RamWatch
{
    internal static class Charte
    {
        public static readonly Color Nuit950 = Color.FromArgb(0x0F, 0x15, 0x24);  // menu latéral
        public static readonly Color Nuit900 = Color.FromArgb(0x14, 0x1B, 0x2D);  // fond, celui de l'icône
        public static readonly Color Nuit800 = Color.FromArgb(0x1C, 0x25, 0x40);  // cartes
        public static readonly Color Nuit700 = Color.FromArgb(0x2A, 0x35, 0x56);  // pistes, bordures
        public static readonly Color Nuit600 = Color.FromArgb(0x34, 0x41, 0x6A);  // survol

        public static readonly Color Texte = Color.FromArgb(0xED, 0xEF, 0xF5);
        public static readonly Color TexteSecond = Color.FromArgb(0x9A, 0xA3, 0xB8);
        public static readonly Color TexteDiscret = Color.FromArgb(0x6B, 0x75, 0x90); // 14 px et plus seulement

        public static readonly Color Vert = Color.FromArgb(0x1D, 0x9E, 0x75);
        public static readonly Color VertClair = Color.FromArgb(0x5D, 0xCA, 0xA5);   // texte vert
        public static readonly Color Or = Color.FromArgb(0xE8, 0xC4, 0x68);
        public static readonly Color Ambre = Color.FromArgb(0xEF, 0x9F, 0x27);
        public static readonly Color Rouge = Color.FromArgb(0xE2, 0x4B, 0x4A);       // en aplat seulement
        public static readonly Color RougeClair = Color.FromArgb(0xF0, 0x95, 0x95);  // texte d'alerte

        /// <summary>Couleur d'un niveau d'alerte (0 vert, 1 ambre, 2 rouge), en aplat.</summary>
        public static Color Niveau(int niveau)
        {
            return niveau >= 2 ? Rouge : niveau == 1 ? Ambre : Vert;
        }

        // Segoe UI Variable (Windows 11, charte § 3), en variante « Text » faite pour les petites tailles.
        // GDI ne se rabat PAS seul : une famille absente devient Microsoft Sans Serif. On vérifie donc
        // qu'elle est installée, sinon Segoe UI (Windows 10).
        public static readonly string POLICE = Choisir("Segoe UI Variable Text", "Segoe UI");
        public static readonly string POLICE_GRASSE = Choisir("Segoe UI Variable Text Semibold", "Segoe UI Semibold");

        private static string Choisir(string voulue, string secours)
        {
            using (System.Drawing.Text.InstalledFontCollection installees = new System.Drawing.Text.InstalledFontCollection())
                foreach (FontFamily f in installees.Families)
                    if (string.Equals(f.Name, voulue, StringComparison.OrdinalIgnoreCase)) return voulue;
            return secours;
        }
    }
}
