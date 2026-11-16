// Cache des polices de dessin (0.9.2, audit « RamWatch ne doit pas être ce qu'il chasse »).
// Les pages créaient et détruisaient leurs polices à chaque dessin : une soixantaine par
// seconde fenêtre ouverte, et trente fois plus pendant une animation. Il n'existe qu'une
// douzaine de couples famille + taille : on crée chacun une fois et on le garde jusqu'à la
// sortie de RamWatch.
//
// Règle : une police prise ici ne se libère JAMAIS (pas de using, pas de Dispose), sinon la
// page suivante dessinerait avec une police détruite.

using System.Collections.Generic;
using System.Drawing;

namespace RamWatch
{
    internal static class Polices
    {
        private static readonly Dictionary<string, Font> _cache = new Dictionary<string, Font>();
        private static readonly object _verrou = new object(); // par prudence : un avis peut naître hors du dessin

        /// <summary>Texte courant de la charte (Segoe UI Variable Text), taille en points.</summary>
        public static Font Normale(float taille) { return Prendre(Charte.POLICE, taille); }

        /// <summary>Titres et chiffres de la charte (Segoe UI Variable Text Semibold), taille en points.</summary>
        public static Font Grasse(float taille) { return Prendre(Charte.POLICE_GRASSE, taille); }

        /// <summary>Glyphes des boutons et du menu (Segoe Fluent Icons ou MDL2), taille en points.</summary>
        public static Font Icones(float taille) { return Prendre(Glyphes.NomPolice(), taille); }

        private static Font Prendre(string famille, float taille)
        {
            // Taille en points : Windows la convertit selon l'échelle de l'écran, la même police
            // vaut donc pour toutes les fenêtres.
            string cle = famille + "|" + taille.ToString(System.Globalization.CultureInfo.InvariantCulture);
            lock (_verrou)
            {
                Font police;
                if (!_cache.TryGetValue(cle, out police))
                {
                    police = new Font(famille, taille);
                    _cache[cle] = police;
                }
                return police;
            }
        }
    }
}
