// Tests des animations du hibou (AnimationHibou.cs) : clignement planifié, sauté quand il dort,
// sursaut seulement au passage au rouge, rien quand les animations sont réduites.
// Horloge de test et hasard à graine fixe : aucun test n'attend.

using System;

namespace RamWatch.Tests
{
    internal static class AnimationTests
    {
        // Avance l'horloge par images de 33 ms (30 images/s) et renvoie la plus forte fermeture vue.
        private static float Derouler(AnimationHibou a, double secondes, bool endormi = false, bool reduire = false)
        {
            float maximum = 0;
            for (double t = 0; t < secondes; t += 0.033)
            {
                HorlogeTest.AvancerSecondes(0.033);
                a.Avancer(endormi, reduire);
                maximum = Math.Max(maximum, a.Clignement);
            }
            return maximum;
        }

        public static void Le_hibou_cligne_entre_4_et_9_secondes_puis_rouvre_les_yeux()
        {
            HorlogeTest.Remettre();
            AnimationHibou a = new AnimationHibou(new Random(7));
            a.Avancer(false, false);
            Verifier.Egal(0f, Derouler(a, 3.9), "pas avant 4 s");
            Verifier.Vrai(Derouler(a, 5.2) > 0.8f, "un clignement avant 9 s, yeux presque fermés au milieu");
            HorlogeTest.AvancerSecondes(0.6);
            Verifier.Egal(0f, a.Clignement, "rouverts après le clignement");
        }

        public static void Endormi_ou_animations_reduites_il_ne_cligne_pas()
        {
            HorlogeTest.Remettre();
            AnimationHibou a = new AnimationHibou(new Random(7));
            Verifier.Egal(0f, Derouler(a, 30, endormi: true), "endormi");
            Verifier.Egal(0f, Derouler(a, 30, reduire: true), "animations réduites");
        }

        public static void Le_sursaut_ne_vient_qu_au_passage_au_rouge()
        {
            HorlogeTest.Remettre();
            AnimationHibou a = new AnimationHibou(new Random(7));
            a.Suivre(2, false);
            HorlogeTest.AvancerSecondes(0.02);
            Verifier.Egal(0f, a.Sursaut, "ouverture en plein rouge : pas de sursaut");
            a.Suivre(1, false);
            a.Suivre(2, false);
            HorlogeTest.AvancerSecondes(0.02);
            Verifier.Vrai(Math.Abs(a.Sursaut) > 0.5f, "passage orange → rouge : il sursaute");
            HorlogeTest.AvancerSecondes(0.6);
            Verifier.Egal(0f, a.Sursaut, "une demi-seconde, puis immobile");
            a.Suivre(2, false);
            HorlogeTest.AvancerSecondes(0.02);
            Verifier.Egal(0f, a.Sursaut, "toujours rouge : pas de second sursaut");
            a.Suivre(1, true);
            a.Suivre(2, true);
            HorlogeTest.AvancerSecondes(0.02);
            Verifier.Egal(0f, a.Sursaut, "animations réduites");
        }
    }
}
