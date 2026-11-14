// Tests des petites règles partagées : seuils réglables, mise en forme des chiffres,
// état « tendu » de la mémoire, historique du Bilan.

using System;
using System.Collections.Generic;
using System.IO;

namespace RamWatch.Tests
{
    internal static class SeuilsTests
    {
        public static void Les_valeurs_conseillees_sont_deja_coherentes()
        {
            ValeursSeuils v = new ValeursSeuils();
            v.Corriger();
            Verifier.Egal(70, v.CommitOrange, "orange");
            Verifier.Egal(85, v.CommitRouge, "rouge");
            Verifier.Egal(95, v.CommitCritique, "critique");
            Verifier.Egal(15, v.RamOrange, "RAM orange");
            Verifier.Egal(10, v.RamRouge, "RAM rouge");
        }

        public static void Un_orange_monte_au_dessus_du_rouge_pousse_rouge_et_critique()
        {
            ValeursSeuils v = new ValeursSeuils { CommitOrange = 96 };
            v.Corriger();
            Verifier.Egal(96, v.CommitOrange, "orange gardé");
            Verifier.Egal(97, v.CommitRouge, "rouge poussé juste au-dessus");
            Verifier.Egal(98, v.CommitCritique, "critique poussé juste au-dessus");
        }

        public static void Les_bornes_sont_respectees()
        {
            ValeursSeuils v = new ValeursSeuils { CommitOrange = 5, RamOrange = 2, RamRouge = 40, InactiviteMin = 0 };
            v.Corriger();
            Verifier.Egal(30, v.CommitOrange, "orange au moins 30 %");
            Verifier.Egal(3, v.RamOrange, "RAM orange au moins 3 %");
            Verifier.Egal(2, v.RamRouge, "RAM rouge sous l'orange");
            Verifier.Egal(1, v.InactiviteMin, "inactivité au moins 1 min");
        }
    }

    internal static class FormatTests
    {
        public static void Go_avec_une_decimale_a_la_francaise()
        {
            Verifier.Egal("1,5 Go", Format.Go(1536 * Fictif.MO), "1,5 Go");
            Verifier.Egal("0,0 Go", Format.Go(0), "zéro");
        }

        public static void Durees_en_minutes_puis_en_heures()
        {
            Verifier.Egal("45 min", Format.Duree(TimeSpan.FromMinutes(45.9)), "minutes entières");
            Verifier.Egal("2 h 05", Format.Duree(TimeSpan.FromMinutes(125)), "heures et minutes sur deux chiffres");
        }

        public static void Enumeration_coupee_avec_le_reste()
        {
            List<string> noms = new List<string> { "A", "B", "C", "D", "E" };
            Verifier.Egal("A, B, C et 2 autres", Format.Enumeration(noms, 3), "pluriel");
            Verifier.Egal("A, B, C, D et 1 autre", Format.Enumeration(noms, 4), "singulier");
            Verifier.Egal("A, B, C, D, E", Format.Enumeration(noms, 5), "tout tient");
        }
    }

    internal static class TensionTests
    {
        private static EtatMemoire Etat(int commitPourcent, int disponiblePourcent)
        {
            return new EtatMemoire
            {
                CommitOctets = commitPourcent, LimiteCommitOctets = 100,
                DisponibleOctets = disponiblePourcent, TotalPhysiqueOctets = 100
            };
        }

        public static void Tendu_des_l_orange_d_un_des_deux_signaux()
        {
            Seuils.Utiliser(new ValeursSeuils());
            Verifier.Faux(Arbitre.EstTendu(Etat(69, 16)), "tout va bien");
            Verifier.Vrai(Arbitre.EstTendu(Etat(70, 50)), "commit à l'orange");
            Verifier.Vrai(Arbitre.EstTendu(Etat(40, 14)), "RAM disponible sous l'orange");
        }
    }

    internal static class HistoriqueTests
    {
        public static void Les_gains_et_mesures_se_relisent()
        {
            Historique.Gain("Fermeture", "Chrome; profil 2", 800 * Fictif.MO, true);
            Historique.Gain("Dégonflage", "Teams", 0, false); // gain nul : pas noté
            HorlogeTest.AvancerMinutes(1);
            Historique.Gain("Dégonflage", "Teams", 300 * Fictif.MO, false);

            List<PointHistorique> points;
            List<GainHistorique> gains;
            Historique.Lire(HorlogeTest.Depart, out points, out gains);
            Verifier.Egal(2, gains.Count, "deux gains");
            Verifier.Egal("Chrome, profil 2", gains[0].Appli, "le « ; » est retiré du libellé");
            Verifier.Vrai(gains[0].Durable, "fermeture durable");
            Verifier.Faux(gains[1].Durable, "dégonflage temporaire");
            Verifier.Egal(HorlogeTest.Depart.AddMinutes(1), gains[1].Quand, "date relue à la seconde");
        }

        public static void Une_ligne_abimee_ou_ancienne_est_ignoree()
        {
            File.WriteAllLines(Historique.Chemin, new[]
            {
                "M;2026-11-16T11:00:00;50;40;1;2;Edge;3",          // avant 0.9.0 : sans processeur
                "M;2026-11-16T11:01:00;50;40;1;2;Edge;3;27",
                "M;2026-11-16T11:02",                               // coupée pendant l'écriture
                "G;2026-11-09T11:00:00;1;Fermeture;Vieux;100"       // trop ancienne pour la demande
            });
            List<PointHistorique> points;
            List<GainHistorique> gains;
            Historique.Lire(HorlogeTest.Depart.AddDays(-1), out points, out gains);
            Verifier.Egal(2, points.Count, "la ligne coupée est sautée");
            Verifier.Egal(-1, points[0].Processeur, "ancienne ligne : processeur inconnu");
            Verifier.Egal(27, points[1].Processeur, "processeur relu");
            Verifier.Egal(0, gains.Count, "le gain d'il y a 7 jours est hors période");
        }

        public static void La_purge_garde_7_jours()
        {
            File.WriteAllLines(Historique.Chemin, new[]
            {
                "G;2026-11-09T11:59:00;1;Fermeture;Trop vieux;100",
                "G;2026-11-09T12:01:00;1;Fermeture;Gardé;100"
            });
            Historique.Purger();
            string[] restantes = File.ReadAllLines(Historique.Chemin);
            Verifier.Egal(1, restantes.Length, "une ligne retirée");
            Verifier.Vrai(restantes[0].Contains("Gardé"), "la plus récente reste");
        }
    }
}
