// Tests du veilleur du disque (cahier § 5.15) : seuil d'alerte, prédiction « plein dans N jours »,
// dossiers qui ont grossi, parcours du profil, ménage des fichiers anciens.
// Les API du Shell (corbeille, dossier Téléchargements) ne sont pas testées : elles dépendent du PC.

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace RamWatch.Tests
{
    internal static class DisqueTests
    {
        private const long GO = 1L << 30, MO = 1L << 20;

        public static void L_alerte_tombe_sous_dix_pour_cent_ou_vingt_go_le_plus_bas_des_deux()
        {
            Verifier.Vrai(VeilleurDisque.SousLeSeuil(18 * GO, 953 * GO), "18 Go sur 953 : sous 20 Go");
            Verifier.Faux(VeilleurDisque.SousLeSeuil(60 * GO, 953 * GO), "60 Go sur 953 : pas d'alerte, même sous 10 %");
            Verifier.Vrai(VeilleurDisque.SousLeSeuil(6 * GO, 64 * GO), "6 Go sur 64 : sous 10 %");
            Verifier.Faux(VeilleurDisque.SousLeSeuil(15 * GO, 64 * GO), "15 Go sur 64 : au-dessus de 10 %");
            Verifier.Faux(VeilleurDisque.SousLeSeuil(0, 0), "disque inconnu");
        }

        private static List<KeyValuePair<DateTime, long>> Serie(DateTime fin, int jours, Func<int, long> libre)
        {
            List<KeyValuePair<DateTime, long>> points = new List<KeyValuePair<DateTime, long>>();
            for (int h = jours * 24; h >= 0; h -= 6) points.Add(new KeyValuePair<DateTime, long>(fin.AddHours(-h), libre(h)));
            return points;
        }

        public static void Une_baisse_reguliere_predit_le_jour_ou_le_disque_sera_plein()
        {
            DateTime maintenant = Horloge.Maintenant();
            // 2 Go perdus par jour, 18 Go libres aujourd'hui : plein dans 9 jours.
            List<KeyValuePair<DateTime, long>> serie = Serie(maintenant, 14, h => 18 * GO + (long)(h / 24.0 * 2 * GO));
            Verifier.Egal(9, VeilleurDisque.JoursAvantPlein(serie, maintenant), "2 Go par jour");
        }

        public static void Pas_de_prediction_si_la_place_est_stable_bruitee_ou_trop_recente()
        {
            DateTime maintenant = Horloge.Maintenant();
            Verifier.Egal(-1, VeilleurDisque.JoursAvantPlein(Serie(maintenant, 14, h => 870 * GO + (h % 12 == 0 ? GO : 0)), maintenant), "stable");
            Verifier.Egal(-1, VeilleurDisque.JoursAvantPlein(Serie(maintenant, 14, h => 100 * GO + ((h * 7919) % 41) * GO), maintenant), "bruit");
            Verifier.Egal(-1, VeilleurDisque.JoursAvantPlein(Serie(maintenant, 3, h => 18 * GO + h * GO), maintenant), "3 jours seulement");
            Verifier.Egal(-1, VeilleurDisque.JoursAvantPlein(Serie(maintenant, 14, h => 18 * GO - h * MO), maintenant), "la place augmente");
            // 2 Go par jour sur 200 Go libres : plein dans 100 jours, au-delà de la limite du cahier.
            Verifier.Egal(-1, VeilleurDisque.JoursAvantPlein(Serie(maintenant, 14, h => 200 * GO + (long)(h / 24.0 * 2 * GO)), maintenant), "plus de 90 jours");
        }

        public static void Le_sous_dossier_qui_explique_la_hausse_est_prefere_a_son_parent()
        {
            Dictionary<string, long> avant = new Dictionary<string, long> { { "Videos", 50 * GO }, { "Videos\\Montages", 43 * GO }, { "Downloads", 100 * GO } };
            Dictionary<string, long> apres = new Dictionary<string, long> { { "Videos", 71 * GO }, { "Videos\\Montages", 64 * GO }, { "Downloads", 109 * GO } };
            List<Croissance> g = VeilleurDisque.Grossis(avant, apres, 5);
            Verifier.Egal(2, g.Count, "deux lignes, sans doublon parent-enfant");
            Verifier.Egal("Videos\\Montages", g[0].Dossier, "l'enfant plutôt que le parent");
            Verifier.Egal(21 * GO, g[0].Gain, "+ 21 Go");
            Verifier.Egal("Downloads", g[1].Dossier, "puis Téléchargements");
        }

        public static void Un_parent_dont_la_hausse_est_eparpillee_reste_affiche()
        {
            Dictionary<string, long> avant = new Dictionary<string, long> { { "AppData", 10 * GO }, { "AppData\\Local", 8 * GO }, { "AppData\\Local\\A", GO } };
            Dictionary<string, long> apres = new Dictionary<string, long> { { "AppData", 14 * GO }, { "AppData\\Local", 12 * GO }, { "AppData\\Local\\A", 2 * GO } };
            List<Croissance> g = VeilleurDisque.Grossis(avant, apres, 5);
            Verifier.Egal(1, g.Count, "une seule ligne");
            Verifier.Egal("AppData\\Local", g[0].Dossier, "Local explique toute la hausse d'AppData, A seulement le quart");
        }

        public static void Un_nouveau_dossier_compte_et_les_petites_hausses_non()
        {
            Dictionary<string, long> avant = new Dictionary<string, long> { { "Documents", 5 * GO } };
            Dictionary<string, long> apres = new Dictionary<string, long> { { "Documents", 5 * GO + 100 * MO }, { "ComfyUI", 12 * GO } };
            List<Croissance> g = VeilleurDisque.Grossis(avant, apres, 5);
            Verifier.Egal(1, g.Count, "seul le nouveau dossier");
            Verifier.Egal("ComfyUI", g[0].Dossier, "nouveau dossier de 12 Go");
        }

        public static void Les_cles_vont_jusqu_a_trois_niveaux()
        {
            Verifier.Egal("a|a\\b|a\\b\\c", string.Join("|", VeilleurDisque.Ancetres("a\\b\\c\\d\\e")), "trois niveaux au plus");
            Verifier.Egal("", string.Join("|", VeilleurDisque.Ancetres("")), "racine : aucune clé");
        }

        private static string DossierEssai()
        {
            string d = Path.Combine(Path.GetTempPath(), "RamWatch-essai-disque-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(d);
            return d;
        }

        private static void Fichier(string chemin, int octets, DateTime date)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(chemin));
            File.WriteAllBytes(chemin, new byte[octets]);
            File.SetCreationTime(chemin, date);
            File.SetLastWriteTime(chemin, date);
        }

        public static void Le_parcours_additionne_chaque_dossier_dans_ses_ancetres()
        {
            string racine = DossierEssai();
            try
            {
                DateTime t = DateTime.Now;
                Fichier(Path.Combine(racine, "a\\un.bin"), 100, t);
                Fichier(Path.Combine(racine, "a\\b\\deux.bin"), 50, t);
                Fichier(Path.Combine(racine, "a\\b\\c\\d\\trois.bin"), 7, t);
                Fichier(Path.Combine(racine, "racine.bin"), 1000, t);
                Dictionary<string, long> tailles = VeilleurDisque.Mesurer(racine, null);
                Verifier.Egal(157L, tailles["a"], "a contient tout");
                Verifier.Egal(57L, tailles["a\\b"], "a\\b");
                Verifier.Egal(7L, tailles["a\\b\\c"], "a\\b\\c reçoit ce qui est plus profond");
                Verifier.Faux(tailles.ContainsKey("a\\b\\c\\d"), "pas de quatrième niveau");

            }
            finally { Directory.Delete(racine, true); }
        }

        public static void Le_menage_ne_supprime_que_les_fichiers_anciens()
        {
            string racine = DossierEssai();
            try
            {
                DateTime vieux = DateTime.Now.AddDays(-30), recent = DateTime.Now.AddDays(-1);
                Fichier(Path.Combine(racine, "vieux.tmp"), 300, vieux);
                Fichier(Path.Combine(racine, "recent.tmp"), 20, recent);
                Fichier(Path.Combine(racine, "sous\\vieux2.tmp"), 40, vieux);
                Directory.SetCreationTime(Path.Combine(racine, "sous"), vieux);
                DateTime limite = DateTime.Now.AddDays(-7);
                Verifier.Egal(340L, MenageDisque.Taille(racine, limite), "mesure : les deux vieux");
                Verifier.Egal(340L, MenageDisque.SupprimerAnciens(racine, limite), "octets réellement supprimés");
                Verifier.Vrai(File.Exists(Path.Combine(racine, "recent.tmp")), "le récent reste");
                Verifier.Faux(Directory.Exists(Path.Combine(racine, "sous")), "le sous-dossier vide et ancien part");
                Verifier.Vrai(Directory.Exists(racine), "le dossier racine reste");
            }
            finally { Directory.Delete(racine, true); }
        }

        public static void Un_fichier_ouvert_est_laisse_en_place()
        {
            string racine = DossierEssai();
            try
            {
                string chemin = Path.Combine(racine, "ouvert.tmp");
                Fichier(chemin, 10, DateTime.Now.AddDays(-30));
                using (new FileStream(chemin, FileMode.Open, FileAccess.Read, FileShare.None))
                    Verifier.Egal(0L, MenageDisque.SupprimerAnciens(racine, DateTime.Now.AddDays(-7)), "rien de supprimé");
                Verifier.Vrai(File.Exists(chemin), "toujours là");
            }
            finally { Directory.Delete(racine, true); }
        }
    }
}