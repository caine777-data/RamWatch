// Couleurs du panneau, des avis et de la fenêtre À propos.
// Depuis la 0.9.1, ils prennent le bleu nuit de la charte « Veilleur de nuit », comme la grande
// fenêtre : avant, ils suivaient le mode clair ou sombre de Windows (gris ou noir) et ne
// ressemblaient plus à la fenêtre qu'ils ouvrent. Un thème clair viendra pour tout à la fois
// (CHARTE_GRAPHIQUE.md, § 9). L'icône près de l'horloge, blanche sur sa pastille, n'en dépend pas.

using System.Drawing;

namespace RamWatch
{
    internal static class Theme
    {
        public static readonly Color Vert = Charte.Vert;
        public static readonly Color Orange = Charte.Ambre;
        public static readonly Color Rouge = Charte.Rouge;

        public sealed class Palette
        {
            public Color Fond;
            public Color Texte;
            public Color TexteSecondaire;
            public Color Bordure;
            public Color Piste;
            public Color Survol;   // sert aussi de fond aux cartes du panneau
        }

        /// <summary>Couleur d'un niveau d'alerte : 0 vert, 1 orange, 2 rouge (voir EtatMemoire.Niveau).</summary>
        public static Color CouleurNiveau(int niveau) { return Charte.Niveau(niveau); }

        public static Palette Courante()
        {
            return new Palette
            {
                Fond = Charte.Nuit900,
                Texte = Charte.Texte,
                TexteSecondaire = Charte.TexteSecond,
                Bordure = Charte.Nuit700,
                Piste = Charte.Nuit700,
                Survol = Charte.Nuit800
            };
        }
    }
}