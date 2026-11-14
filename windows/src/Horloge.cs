// Heure courante de RamWatch, remplaçable par les tests (0.9.1).
//
// Les détecteurs raisonnent en durées (10 min d'emballement, 2 h de croissance, 5 min
// d'inactivité) : avec la vraie horloge, un test devrait attendre aussi longtemps. Les tests
// remplacent Maintenant par une horloge qu'ils avancent eux-mêmes ; l'appli ne la touche jamais.

using System;

namespace RamWatch
{
    internal static class Horloge
    {
        /// <summary>Heure locale, comme DateTime.Now. Seuls les tests la remplacent.</summary>
        public static Func<DateTime> Maintenant = () => DateTime.Now;
    }
}
