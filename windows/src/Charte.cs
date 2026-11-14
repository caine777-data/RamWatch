// Couleurs et polices de la charte « Veilleur de nuit » (CHARTE_GRAPHIQUE.md, validée le 2026-11-14).
// Toute l'interface les lit ici : une teinte se change à un seul endroit.
// Les contrastes de ces couleurs sont mesurés dans la charte (§ 2 et § 9) ; en ajouter une demande de les remesurer.
//
// Thème clair (0.9.1) : les couleurs « de rôle » (fond, cartes, textes) sont des propriétés qui
// changent selon Clair ; les noms Nuit… restent ceux du thème sombre d'origine (Nuit 800 = les
// cartes, quel que soit le thème). Les aplats (vert, or, ambre, rouge) ne changent pas. Le hibou
// garde toujours ses couleurs de nuit (Charte.Sombre) : il doit ressembler à l'icône.

using System;
using System.Drawing;
using Microsoft.Win32;

namespace RamWatch
{
    internal static class Charte
    {
        /// <summary>Thème clair en cours. Fixé par Appliquer, lu à chaque dessin.</summary>
        public static bool Clair { get; private set; }

        public const string THEME_AUTO = "Automatique", THEME_CLAIR = "Clair", THEME_SOMBRE = "Sombre";

        /// <summary>Choisit le thème : celui demandé dans les réglages, ou celui de Windows en automatique.
        /// Renvoie vrai si le thème a changé (les fenêtres ouvertes doivent se redessiner).</summary>
        public static bool Appliquer(string choix)
        {
            bool clair = choix == THEME_CLAIR || (choix != THEME_SOMBRE && WindowsEnClair());
            bool change = clair != Clair;
            Clair = clair;
            return change;
        }

        // Mode des applications choisi dans Windows (Paramètres > Personnalisation > Couleurs).
        // Valeur absente (vieux Windows) : sombre, le thème d'origine de RamWatch.
        private static bool WindowsEnClair()
        {
            using (RegistryKey cle = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"))
            {
                object valeur = cle == null ? null : cle.GetValue("AppsUseLightTheme");
                return valeur is int && (int)valeur == 1;
            }
        }

        /// <summary>Couleurs fixes du thème sombre : le hibou, et l'encre posée sur les aplats vert et or.</summary>
        public static class Sombre
        {
            public static readonly Color Nuit950 = Color.FromArgb(0x0F, 0x15, 0x24);
            public static readonly Color Nuit900 = Color.FromArgb(0x14, 0x1B, 0x2D);
            public static readonly Color Nuit800 = Color.FromArgb(0x1C, 0x25, 0x40);
            public static readonly Color Nuit700 = Color.FromArgb(0x2A, 0x35, 0x56);
            public static readonly Color Texte = Color.FromArgb(0xED, 0xEF, 0xF5);
        }

        // --- Couleurs de rôle : sombre / clair --------------------------------------

        public static Color Nuit950 { get { return Choisir(Sombre.Nuit950, 0xEDE6D6); } }  // menu latéral
        public static Color Nuit900 { get { return Choisir(Sombre.Nuit900, 0xF6F1E6); } }  // fond (ivoire en clair)
        public static Color Nuit800 { get { return Choisir(Sombre.Nuit800, 0xFFFDF8); } }  // cartes
        public static Color Nuit700 { get { return Choisir(Sombre.Nuit700, 0xE3D9C5); } }  // pistes, bordures, survol de rangée
        // Survol appuyé : plus clair que 700 en sombre, plus foncé en clair (l'emphase va vers l'encre).
        public static Color Nuit600 { get { return Choisir(Color.FromArgb(0x34, 0x41, 0x6A), 0xD2C6AE); } }

        public static Color Texte { get { return Choisir(Sombre.Texte, 0x141B2D); } }
        public static Color TexteSecond { get { return Choisir(Color.FromArgb(0x9A, 0xA3, 0xB8), 0x4F5A72); } }
        public static Color TexteDiscret { get { return Color.FromArgb(0x6B, 0x75, 0x90); } } // 14 px et plus, sur fond ou carte

        // Textes de couleur : en clair, le vert clair, l'or et l'ambre ne se lisent pas sur l'ivoire
        // (contraste sous 2) ; on prend leur version foncée (5,7 à 6,5 sur fond et cartes).
        public static Color VertClair { get { return Choisir(Color.FromArgb(0x5D, 0xCA, 0xA5), 0x0B6B4E); } }
        public static Color OrTexte { get { return Choisir(Or, 0x785808); } }
        public static Color AmbreTexte { get { return Choisir(Ambre, 0x8F4E00); } }
        public static Color RougeClair { get { return Choisir(Color.FromArgb(0xF0, 0x95, 0x95), 0xB42828); } }

        /// <summary>Encre posée sur un aplat vert ou or (bouton principal, pastille) : toujours Nuit 950.</summary>
        public static readonly Color EncreAplat = Sombre.Nuit950;

        private static Color Choisir(Color sombre, int clair)
        {
            return Clair ? Color.FromArgb(0xFF, (clair >> 16) & 0xFF, (clair >> 8) & 0xFF, clair & 0xFF) : sombre;
        }

        // --- Aplats : identiques dans les deux thèmes ------------------------------

        public static readonly Color Vert = Color.FromArgb(0x1D, 0x9E, 0x75);
        public static readonly Color Or = Color.FromArgb(0xE8, 0xC4, 0x68);
        public static readonly Color Ambre = Color.FromArgb(0xEF, 0x9F, 0x27);
        public static readonly Color Rouge = Color.FromArgb(0xE2, 0x4B, 0x4A);       // en aplat seulement

        /// <summary>Couleur d'un niveau d'alerte (0 vert, 1 ambre, 2 rouge), en aplat.</summary>
        public static Color Niveau(int niveau)
        {
            return niveau >= 2 ? Rouge : niveau == 1 ? Ambre : Vert;
        }

        /// <summary>Même chose pour un texte : version lisible sur le fond du thème.</summary>
        public static Color NiveauTexte(int niveau)
        {
            return niveau >= 2 ? RougeClair : niveau == 1 ? AmbreTexte : VertClair;
        }

        // Segoe UI Variable (Windows 11, charte § 3), en variante « Text » faite pour les petites tailles.
        // GDI ne se rabat PAS seul : une famille absente devient Microsoft Sans Serif. On vérifie donc
        // qu'elle est installée, sinon Segoe UI (Windows 10).
        public static readonly string POLICE = ChoisirPolice("Segoe UI Variable Text", "Segoe UI");
        public static readonly string POLICE_GRASSE = ChoisirPolice("Segoe UI Variable Text Semibold", "Segoe UI Semibold");

        private static string ChoisirPolice(string voulue, string secours)
        {
            using (System.Drawing.Text.InstalledFontCollection installees = new System.Drawing.Text.InstalledFontCollection())
                foreach (FontFamily f in installees.Families)
                    if (string.Equals(f.Name, voulue, StringComparison.OrdinalIgnoreCase)) return voulue;
            return secours;
        }
    }
}