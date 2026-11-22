// Petites animations du hibou de l'Accueil (0.13.0, validées par Cédric le 2026-11-22) :
// - un clignement toutes les 4 à 9 s, parfois double, sauf quand il dort (yeux déjà mi-clos) ;
// - un sursaut d'une demi-seconde au passage au rouge, une seule fois par passage ;
// - le remplissage des jauges à l'ouverture est dans PageAccueil (Rejouer).
// Tout s'arrête si Windows demande de réduire les animations (réglage d'accessibilité) : un hibou
// qui bouge ne doit jamais gêner quelqu'un que le mouvement incommode.
// Logique pure, horloge et hasard injectés : testable sans fenêtre.

using System;

namespace RamWatch
{
    internal sealed class AnimationHibou
    {
        private const double INTERVALLE_MIN_S = 4, INTERVALLE_MAX_S = 9;   // assez rare pour rester discret
        private const double DUREE_CLIGNEMENT_MS = 150;
        private const double ECART_DOUBLE_MS = 250;                         // début du second clignement
        private const double PART_DOUBLES = 0.2;
        private const double DUREE_SURSAUT_MS = 500;
        private const double FREQUENCE_SURSAUT_HZ = 12;
        public const float AMPLITUDE_SURSAUT = 3f;                          // pixels à l'échelle 1

        private readonly Random _hasard;
        private DateTime _prochain = DateTime.MinValue;
        private DateTime _debutClignement = DateTime.MinValue;
        private bool _double;
        private DateTime _debutSursaut = DateTime.MinValue;
        private int _niveauPrecedent = -1;   // -1 : premier relevé, pas de sursaut à l'ouverture en plein rouge

        public AnimationHibou(Random hasard) { _hasard = hasard; }

        /// <summary>À chaque relevé (une fois par seconde) : repère le passage au rouge.</summary>
        public void Suivre(int niveau, bool reduire)
        {
            if (_niveauPrecedent >= 0 && _niveauPrecedent < 2 && niveau >= 2 && !reduire) _debutSursaut = Horloge.Maintenant();
            _niveauPrecedent = niveau;
        }

        /// <summary>À chaque image : déclenche le clignement prévu. Vrai tant qu'un mouvement est en cours
        /// ou dû, pour que la minuterie d'animation continue de tourner.</summary>
        public bool Avancer(bool endormi, bool reduire)
        {
            DateTime maintenant = Horloge.Maintenant();
            if (_prochain == DateTime.MinValue) Planifier(maintenant);
            if (maintenant >= _prochain)
            {
                // Endormi ou mouvement réduit : on saute ce clignement sans le rattraper.
                if (!endormi && !reduire)
                {
                    _debutClignement = maintenant;
                    _double = _hasard.NextDouble() < PART_DOUBLES;
                }
                Planifier(maintenant);
            }
            return Clignement > 0 || Sursaut != 0 || EnClignement(maintenant);
        }

        /// <summary>Fermeture des paupières due au clignement : 0 ouvertes, 1 fermées.</summary>
        public float Clignement
        {
            get
            {
                double t = (Horloge.Maintenant() - _debutClignement).TotalMilliseconds;
                float premier = Triangle(t, DUREE_CLIGNEMENT_MS);
                float second = _double ? Triangle(t - ECART_DOUBLE_MS, DUREE_CLIGNEMENT_MS) : 0;
                return Math.Max(premier, second);
            }
        }

        /// <summary>Décalage horizontal du hibou pendant le sursaut (pixels à l'échelle 1), qui s'amortit.</summary>
        public float Sursaut
        {
            get
            {
                double t = (Horloge.Maintenant() - _debutSursaut).TotalMilliseconds;
                if (t < 0 || t >= DUREE_SURSAUT_MS) return 0;
                return (float)(AMPLITUDE_SURSAUT * Math.Sin(2 * Math.PI * FREQUENCE_SURSAUT_HZ * t / 1000) * (1 - t / DUREE_SURSAUT_MS));
            }
        }

        private bool EnClignement(DateTime maintenant)
        {
            double t = (maintenant - _debutClignement).TotalMilliseconds;
            return t >= 0 && t < (_double ? ECART_DOUBLE_MS : 0) + DUREE_CLIGNEMENT_MS;
        }

        private void Planifier(DateTime maintenant)
        {
            _prochain = maintenant.AddSeconds(INTERVALLE_MIN_S + _hasard.NextDouble() * (INTERVALLE_MAX_S - INTERVALLE_MIN_S));
        }

        // Ferme puis rouvre : 0 au début, 1 au milieu, 0 à la fin.
        private static float Triangle(double t, double duree)
        {
            if (t < 0 || t >= duree) return 0;
            return (float)(1 - Math.Abs(2 * t / duree - 1));
        }
    }
}
