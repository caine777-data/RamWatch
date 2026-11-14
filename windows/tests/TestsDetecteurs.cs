// Tests des deux détecteurs qui raisonnent sur la durée : applis emballées (processeur)
// et fuites de mémoire. Le temps y est simulé : 10 min de relevés passent en un instant.

using System;
using System.Collections.Generic;

namespace RamWatch.Tests
{
    internal static class EmballesTests
    {
        private const double RELEVE_S = 5; // un relevé toutes les 5 s, comme dans l'appli

        // Fait passer des relevés identiques pendant la durée donnée.
        private static void Relever(DetecteurEmballes d, List<GroupeProcessus> groupes, double minutes)
        {
            for (double s = 0; s < minutes * 60; s += RELEVE_S)
            {
                d.Enregistrer(groupes);
                HorlogeTest.AvancerSecondes(RELEVE_S);
            }
            d.Enregistrer(groupes);
        }

        public static void Signale_apres_10_min_a_un_coeur_en_arriere_plan()
        {
            DetecteurEmballes d = new DetecteurEmballes(() => "explorateur");
            List<GroupeProcessus> groupes = new List<GroupeProcessus> { Fictif.Groupe("boucle", coeurs: 1.0) };

            Relever(d, groupes, 9.5);
            Verifier.Egal(0, d.Emballes(groupes).Count, "à 9 min 30, pas encore emballée");
            Relever(d, groupes, 0.5);
            Verifier.Egal(1, d.Emballes(groupes).Count, "à 10 min, emballée");
        }

        public static void Un_seul_releve_sous_le_seuil_remet_a_zero()
        {
            DetecteurEmballes d = new DetecteurEmballes(() => null);
            GroupeProcessus g = Fictif.Groupe("boucle", coeurs: 1.0);
            List<GroupeProcessus> groupes = new List<GroupeProcessus> { g };

            Relever(d, groupes, 8);
            g.Coeurs = 0.5;                       // un instant de répit : ce n'était pas une boucle sans fin
            d.Enregistrer(groupes);
            g.Coeurs = 1.0;
            Relever(d, groupes, 8);
            Verifier.Egal(0, d.Emballes(groupes).Count, "16 min au total mais interrompues : rien à signaler");
            Verifier.Vrai(d.Duree("boucle").TotalMinutes < 9, "le compteur est reparti de l'interruption");
        }

        public static void L_appli_au_premier_plan_n_est_jamais_emballee()
        {
            DetecteurEmballes d = new DetecteurEmballes(() => "Blender");
            List<GroupeProcessus> groupes = new List<GroupeProcessus> { Fictif.Groupe("blender", coeurs: 4.0) };
            Relever(d, groupes, 30);
            Verifier.Egal(0, d.Emballes(groupes).Count, "un rendu qu'on regarde est voulu (nom comparé sans la casse)");
        }

        public static void Sous_0_9_coeur_rien_n_est_compte()
        {
            DetecteurEmballes d = new DetecteurEmballes(() => null);
            List<GroupeProcessus> groupes = new List<GroupeProcessus> { Fictif.Groupe("sync", coeurs: 0.89) };
            Relever(d, groupes, 30);
            Verifier.Egal(TimeSpan.Zero, d.Duree("sync"), "0,89 cœur reste sous le seuil");
        }

        public static void Un_trou_de_plus_de_2_min_efface_tout()
        {
            DetecteurEmballes d = new DetecteurEmballes(() => null);
            List<GroupeProcessus> groupes = new List<GroupeProcessus> { Fictif.Groupe("boucle", coeurs: 1.0) };
            Relever(d, groupes, 8);
            HorlogeTest.AvancerMinutes(5);        // PC en veille : on ne sait pas ce qui s'est passé
            Relever(d, groupes, 3);
            Verifier.Egal(0, d.Emballes(groupes).Count, "la veille ne compte pas comme du calcul");
        }

        public static void Oublier_repart_de_zero_et_la_plus_ancienne_passe_en_premier()
        {
            DetecteurEmballes d = new DetecteurEmballes(() => null);
            GroupeProcessus ancienne = Fictif.Groupe("ancienne", coeurs: 1.0);
            GroupeProcessus recente = Fictif.Groupe("recente", coeurs: 0);
            List<GroupeProcessus> groupes = new List<GroupeProcessus> { recente, ancienne };

            Relever(d, groupes, 3);
            recente.Coeurs = 1.0;
            Relever(d, groupes, 12);
            List<GroupeProcessus> emballes = d.Emballes(groupes);
            Verifier.Egal(2, emballes.Count, "deux applis emballées");
            Verifier.Egal("ancienne", emballes[0].Nom, "la plus ancienne d'abord");

            d.Oublier("ancienne");                // redémarrée par l'utilisateur
            Verifier.Egal(TimeSpan.Zero, d.Duree("ancienne"), "oubliée après redémarrage");
        }
    }

    internal static class FuitesTests
    {
        private const int PALIERS = 25; // 24 intervalles de 5 min = les 2 h exigées

        // Note une série de tailles (en Mo), une toutes les 5 min.
        private static void Noter(DetecteurFuites d, GroupeProcessus g, IList<long> tailles)
        {
            List<GroupeProcessus> groupes = new List<GroupeProcessus> { g };
            foreach (long mo in tailles)
            {
                g.PriveeOctets = mo * Fictif.MO;
                d.Enregistrer(groupes);
                HorlogeTest.AvancerMinutes(5);
            }
        }

        private static List<long> Serie(long depart, Func<int, long> pas)
        {
            List<long> tailles = new List<long> { depart };
            for (int i = 1; i < PALIERS; i++) tailles.Add(tailles[i - 1] + pas(i));
            return tailles;
        }

        public static void Croissance_reguliere_de_480_Mo_en_2_h_est_une_fuite()
        {
            DetecteurFuites d = new DetecteurFuites();
            GroupeProcessus g = Fictif.Groupe("fuyarde");
            Noter(d, g, Serie(500, i => 20));
            List<Fuite> fuites = d.Fuites(new List<GroupeProcessus> { g });
            Verifier.Egal(1, fuites.Count, "fuite repérée");
            Verifier.Egal(480 * Fictif.MO, fuites[0].CroissanceOctets, "croissance mesurée");
        }

        public static void Monter_puis_redescendre_n_est_pas_une_fuite()
        {
            // +60 puis -20 en alternance : +480 Mo au total, mais seulement 12 hausses sur 24.
            DetecteurFuites d = new DetecteurFuites();
            GroupeProcessus g = Fictif.Groupe("cache");
            Noter(d, g, Serie(500, i => i % 2 == 1 ? 60 : -20));
            Verifier.Egal(0, d.Fuites(new List<GroupeProcessus> { g }).Count, "un cache qui respire n'est pas une fuite");
        }

        public static void Moins_de_300_Mo_en_2_h_n_est_pas_une_fuite()
        {
            DetecteurFuites d = new DetecteurFuites();
            GroupeProcessus g = Fictif.Groupe("lente");
            Noter(d, g, Serie(500, i => 12)); // 288 Mo
            Verifier.Egal(0, d.Fuites(new List<GroupeProcessus> { g }).Count, "288 Mo restent sous le seuil");
        }

        public static void Il_faut_2_h_completes_d_observation()
        {
            DetecteurFuites d = new DetecteurFuites();
            GroupeProcessus g = Fictif.Groupe("fuyarde");
            List<long> tailles = Serie(500, i => 40);
            tailles.RemoveAt(tailles.Count - 1);  // 1 h 55 seulement
            Noter(d, g, tailles);
            Verifier.Egal(0, d.Fuites(new List<GroupeProcessus> { g }).Count, "pas de verdict avant 2 h");
        }

        public static void Les_releves_plus_rapproches_que_5_min_sont_ignores()
        {
            // Un relevé toutes les minutes pendant 2 h ne remplit que 24 paliers de 5 min : pas 120.
            DetecteurFuites d = new DetecteurFuites();
            GroupeProcessus g = Fictif.Groupe("fuyarde");
            List<GroupeProcessus> groupes = new List<GroupeProcessus> { g };
            for (int min = 0; min < 119; min++)
            {
                g.PriveeOctets = (500 + 5 * min) * Fictif.MO;
                d.Enregistrer(groupes);
                HorlogeTest.AvancerMinutes(1);
            }
            Verifier.Egal(0, d.Fuites(groupes).Count, "24 paliers notés, il en faut 25");
        }

        public static void Une_appli_fermee_repart_de_zero()
        {
            DetecteurFuites d = new DetecteurFuites();
            GroupeProcessus g = Fictif.Groupe("fuyarde");
            List<long> tailles = Serie(500, i => 20);
            Noter(d, g, tailles.GetRange(0, 20));
            d.Enregistrer(new List<GroupeProcessus>()); // fermée à ce palier
            HorlogeTest.AvancerMinutes(5);
            Noter(d, g, tailles.GetRange(20, 5));
            Verifier.Egal(0, d.Fuites(new List<GroupeProcessus> { g }).Count, "son historique a été effacé à la fermeture");
        }
    }
}
