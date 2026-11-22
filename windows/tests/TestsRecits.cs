// Tests des récits de ralentissement (Recits.cs) et du résumé quotidien avec l'avis « Assez de mémoire ? »
// (Resume.cs). Mêmes cas que mac/tests/test_recits.py, adaptés aux seuils (mémoire engagée ou RAM
// disponible), aux textes et aux noms d'actions du journal Windows.
//
// Les points sont fabriqués minute par minute à partir d'une heure fixe : aucun test n'attend
// et aucun ne dépend de l'heure réelle.

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace RamWatch.Tests
{
    /// <summary>Fabrique de mesures et de lignes de journal partagée par les deux classes de tests.</summary>
    internal static class FabriqueRecits
    {
        public const long GO = 1024L * 1024 * 1024;
        public static readonly DateTime T0 = new DateTime(2026, 11, 16, 14, 0, 0);
        public static readonly ValeursSeuils SEUILS = new ValeursSeuils();   // engagée : orange 70, rouge 85 ; RAM libre : orange 15, rouge 10

        public static PointHistorique Point(double minute, int commit = 50, int disponible = 60, string appli = "Google Chrome", long octets = 2 * GO, long commitOctets = 8 * GO)
        {
            return new PointHistorique
            {
                Quand = T0.AddMinutes(minute), Commit = commit, Disponible = disponible, CommitOctets = commitOctets,
                LimiteOctets = 24 * GO, PlusGrosse = appli, PlusGrosseOctets = octets, Processeur = 20
            };
        }

        public static LigneJournal Ligne(double minute, string action, string appli, string detail = "")
        {
            return new LigneJournal { Quand = T0.AddMinutes(minute), Action = action, Appli = appli, Detail = detail };
        }

        /// <summary>Une mesure par minute ; alerte : {minute : mémoire engagée %}, le reste à 50 %.</summary>
        public static List<PointHistorique> Journee(Dictionary<int, int> alerte, int fin = 60, Func<int, long> octets = null)
        {
            List<PointHistorique> points = new List<PointHistorique>();
            for (int m = 0; m < fin; m++)
                points.Add(Point(m, alerte.ContainsKey(m) ? alerte[m] : 50, octets: octets == null ? 2 * GO : octets(m)));
            return points;
        }

        public static Dictionary<int, int> Alerte(params int[] minuteEtCommit)
        {
            Dictionary<int, int> d = new Dictionary<int, int>();
            for (int i = 0; i < minuteEtCommit.Length; i += 2) d[minuteEtCommit[i]] = minuteEtCommit[i + 1];
            return d;
        }

        public static Episode UnEpisode(List<PointHistorique> points, DateTime? maintenant = null)
        {
            List<Episode> trouves = Recits.Episodes(points, SEUILS, maintenant ?? T0.AddHours(2));
            Verifier.Egal(1, trouves.Count, "un seul épisode attendu");
            return trouves[0];
        }

        public static string Raconter(List<PointHistorique> points, List<LigneJournal> lignes = null, List<GainHistorique> gains = null, bool modeAuto = true)
        {
            return Recits.Raconter(UnEpisode(points), points, lignes ?? new List<LigneJournal>(), gains ?? new List<GainHistorique>(), modeAuto, T0.AddHours(2));
        }
    }

    internal static class RecitsTests
    {
        private static readonly DateTime T0 = FabriqueRecits.T0;
        private const long GO = FabriqueRecits.GO;

        // --- Niveau d'une mesure -------------------------------------------------

        public static void Le_niveau_d_une_mesure_suit_la_regle_de_EtatMemoire()
        {
            ValeursSeuils s = FabriqueRecits.SEUILS;
            Verifier.Egal(0, Recits.NiveauPoint(FabriqueRecits.Point(0, commit: 69, disponible: 15), s), "calme");
            Verifier.Egal(1, Recits.NiveauPoint(FabriqueRecits.Point(0, commit: 70), s), "engagée au seuil orange (au moins)");
            Verifier.Egal(2, Recits.NiveauPoint(FabriqueRecits.Point(0, commit: 85), s), "engagée au seuil rouge (au moins)");
            Verifier.Egal(1, Recits.NiveauPoint(FabriqueRecits.Point(0, disponible: 14), s), "RAM libre sous le seuil orange");
            Verifier.Egal(1, Recits.NiveauPoint(FabriqueRecits.Point(0, disponible: 10), s), "RAM libre égale au seuil rouge : encore orange (sous le seuil)");
            Verifier.Egal(2, Recits.NiveauPoint(FabriqueRecits.Point(0, disponible: 9), s), "RAM libre sous le seuil rouge");
            Verifier.Egal(2, Recits.NiveauPoint(FabriqueRecits.Point(0, commit: 72, disponible: 5), s), "le pire des deux signaux");
        }

        // --- Épisodes ------------------------------------------------------------

        public static void Un_episode_est_detecte_avec_son_pic_et_son_niveau()
        {
            Episode e = FabriqueRecits.UnEpisode(FabriqueRecits.Journee(FabriqueRecits.Alerte(10, 88, 11, 92, 12, 94, 13, 88)));
            Verifier.Egal(T0.AddMinutes(10), e.Debut, "début");
            Verifier.Egal(T0.AddMinutes(13), e.Fin, "fin");
            Verifier.Egal(94, e.Pic.Commit, "pic");
            Verifier.Egal(2, e.NiveauMax, "rouge");
            Verifier.Faux(e.EnCours, "terminé");
            Verifier.Egal(TimeSpan.FromMinutes(4), e.Duree, "durée");
        }

        public static void Un_episode_orange_garde_le_niveau_orange()
        {
            Episode e = FabriqueRecits.UnEpisode(FabriqueRecits.Journee(FabriqueRecits.Alerte(10, 75, 11, 78)));
            Verifier.Egal(1, e.NiveauMax, "orange");
        }

        public static void Un_a_coup_d_une_minute_est_ignore()
        {
            Verifier.Egal(0, Recits.Episodes(FabriqueRecits.Journee(FabriqueRecits.Alerte(10, 92)), FabriqueRecits.SEUILS, T0.AddHours(2)).Count, "à-coup ignoré");
        }

        public static void Des_alertes_proches_sont_fusionnees_et_des_alertes_eloignees_separees()
        {
            List<PointHistorique> proches = FabriqueRecits.Journee(FabriqueRecits.Alerte(10, 88, 11, 88, 19, 88, 20, 88));   // 8 min d'écart
            Verifier.Egal(1, Recits.Episodes(proches, FabriqueRecits.SEUILS, T0.AddHours(2)).Count, "écart de 8 min : un seul épisode");
            List<PointHistorique> loin = FabriqueRecits.Journee(FabriqueRecits.Alerte(10, 88, 11, 88, 30, 88, 31, 88));     // 19 min d'écart
            Verifier.Egal(2, Recits.Episodes(loin, FabriqueRecits.SEUILS, T0.AddHours(2)).Count, "écart de 19 min : deux épisodes");
        }

        public static void Un_episode_en_cours_se_raconte_au_present()
        {
            List<PointHistorique> pts = FabriqueRecits.Journee(FabriqueRecits.Alerte(57, 88, 58, 88, 59, 88));
            DateTime maintenant = T0.AddMinutes(60);
            Episode e = FabriqueRecits.UnEpisode(pts, maintenant);
            Verifier.Vrai(e.EnCours, "en cours");
            string texte = Recits.Raconter(e, pts, new List<LigneJournal>(), new List<GainHistorique>(), true, maintenant);
            Verifier.Vrai(texte.StartsWith("Depuis 14 h 57 (3 min), la mémoire engagée est montée jusqu'à 88 %."), "début du récit : " + texte);
        }

        // --- Récit ---------------------------------------------------------------

        public static void Recit_complet_avec_fermeture_par_RamWatch()
        {
            // Chrome grossit d'1 Go toutes les 10 min.
            List<PointHistorique> pts = FabriqueRecits.Journee(FabriqueRecits.Alerte(20, 88, 21, 92, 22, 88), octets: m => (2 + m / 10) * GO);
            List<LigneJournal> lignes = new List<LigneJournal>
            {
                FabriqueRecits.Ligne(21, "Fermeture", "Microsoft Teams", "1,8 Go, mémoire engagée élevée (92 %), après préavis"),
                FabriqueRecits.Ligne(21.2, "Fermé", "Microsoft Teams", "1,8 Go libérés")
            };
            List<GainHistorique> gains = new List<GainHistorique>
            {
                new GainHistorique { Quand = T0.AddMinutes(21.2), Durable = true, Type = "Fermeture", Appli = "Microsoft Teams", Octets = (long)(1.8 * GO) }
            };
            Verifier.Egal(
                "De 14 h 20 à 14 h 23 (3 min), la mémoire engagée est montée jusqu'à 92 %. "
                + "Google Chrome, l'appli la plus lourde, est passé de 3,0 à 4,0 Go. "
                + "RamWatch a fermé Microsoft Teams : 1,8 Go rendus.",
                FabriqueRecits.Raconter(pts, lignes, gains), "récit complet");
        }

        public static void Fermeture_a_la_main_et_appli_stable()
        {
            List<PointHistorique> pts = FabriqueRecits.Journee(FabriqueRecits.Alerte(20, 88, 21, 88));
            string texte = FabriqueRecits.Raconter(pts, new List<LigneJournal> { FabriqueRecits.Ligne(21, "Fermé", "Mail", "0,6 Go libérés") });
            Verifier.Vrai(texte.Contains("L'appli la plus lourde était Google Chrome (2,0 Go)."), "appli stable : " + texte);
            Verifier.Vrai(texte.EndsWith("Vous avez fermé Mail."), "fermeture sans décision de RamWatch : " + texte);
        }

        public static void Une_fermeture_annoncee_a_la_main_depuis_le_panneau_reste_celle_de_l_utilisateur()
        {
            // PageApplis et Panneau écrivent « Fermeture … à la main » puis « Fermé » : les deux sont à l'utilisateur.
            List<PointHistorique> pts = FabriqueRecits.Journee(FabriqueRecits.Alerte(20, 88, 21, 88));
            List<LigneJournal> lignes = new List<LigneJournal>
            {
                FabriqueRecits.Ligne(21, "Fermeture", "Mail", "0,6 Go, à la main"),
                FabriqueRecits.Ligne(21.1, "Fermé", "Mail", "0,6 Go libérés")
            };
            Verifier.Vrai(FabriqueRecits.Raconter(pts, lignes).EndsWith("Vous avez fermé Mail."), "à la main");
        }

        public static void Un_force_a_la_main_compte_pour_l_utilisateur()
        {
            List<PointHistorique> pts = FabriqueRecits.Journee(FabriqueRecits.Alerte(20, 88, 21, 88));
            string texte = FabriqueRecits.Raconter(pts, new List<LigneJournal> { FabriqueRecits.Ligne(21, "Forcé", "Steam", "fermeture forcée à la main") });
            Verifier.Vrai(texte.EndsWith("Vous avez fermé de force Steam."), texte);
            string auto = FabriqueRecits.Raconter(pts, new List<LigneJournal>
                { FabriqueRecits.Ligne(21, "Forcé", "Steam", "1,0 Go, lanceur sans fenêtre, mémoire engagée 88 %") });
            Verifier.Vrai(auto.EndsWith("RamWatch a fermé de force Steam."), auto);
        }

        public static void Le_degonflage_se_dit_degonfle_et_ne_compte_pas_dans_les_Go_rendus()
        {
            List<PointHistorique> pts = FabriqueRecits.Journee(FabriqueRecits.Alerte(20, 88, 21, 88));
            // Gain temporaire : noté dans l'historique mais jamais additionné aux Go rendus.
            List<GainHistorique> temporaire = new List<GainHistorique>
                { new GainHistorique { Quand = T0.AddMinutes(20), Durable = false, Type = "Dégonflage", Appli = "Teams", Octets = 300L * 1024 * 1024 } };
            string auto = FabriqueRecits.Raconter(pts, new List<LigneJournal> { FabriqueRecits.Ligne(20, "Dégonflé", "2 applis", "Teams 0,3 Go, Mail 0,1 Go rendus à la RAM") }, temporaire);
            Verifier.Vrai(auto.EndsWith("RamWatch a dégonflé 2 applis."), auto);
            string main = FabriqueRecits.Raconter(pts, new List<LigneJournal> { FabriqueRecits.Ligne(20, "Dégonflé", "Teams", "0,3 Go rendus à la RAM, à la main") }, temporaire);
            Verifier.Vrai(main.EndsWith("Vous avez dégonflé Teams."), main);
        }

        public static void Plusieurs_verbes_s_enchainent_avec_puis()
        {
            List<PointHistorique> pts = FabriqueRecits.Journee(FabriqueRecits.Alerte(20, 88, 21, 88));
            List<LigneJournal> lignes = new List<LigneJournal>
            {
                FabriqueRecits.Ligne(20, "Fermeture", "Teams"), FabriqueRecits.Ligne(20.1, "Fermé", "Teams"),
                FabriqueRecits.Ligne(21, "Redémarrage", "Chrome"), FabriqueRecits.Ligne(21.1, "Redémarré", "Chrome")
            };
            Verifier.Vrai(FabriqueRecits.Raconter(pts, lignes).EndsWith("RamWatch a fermé Teams puis redémarré Chrome."), "enchaînement");
        }

        public static void La_mise_de_cote_a_la_main_et_avant_jeu_se_racontent()
        {
            List<PointHistorique> pts = FabriqueRecits.Journee(FabriqueRecits.Alerte(20, 88, 21, 88));
            List<LigneJournal> aLaMain = new List<LigneJournal>
                { FabriqueRecits.Ligne(20, "De côté", "2 applis", "3,0 Go, fermeture demandée : Teams et Mail") };
            Verifier.Vrai(FabriqueRecits.Raconter(pts, aLaMain).EndsWith("Vous avez mis de côté 2 applis."), "à la main");
            // Même compte « 2 applis » pour le mode jeu : il ne doit pas faire passer le clic pour une décision de RamWatch.
            List<LigneJournal> lesDeux = new List<LigneJournal> { FabriqueRecits.Ligne(20, "Avant jeu", "2 applis", "2,0 Go") };
            lesDeux.AddRange(aLaMain);
            Verifier.Vrai(FabriqueRecits.Raconter(pts, lesDeux).EndsWith("RamWatch a mis de côté 2 applis et vous avez mis de côté 2 applis."), "les deux");
        }

        public static void Refus_puis_mode_auto_coupe_puis_partie_puis_rien()
        {
            List<PointHistorique> pts = FabriqueRecits.Journee(FabriqueRecits.Alerte(20, 88, 21, 88));
            Verifier.Vrai(FabriqueRecits.Raconter(pts, new List<LigneJournal> { FabriqueRecits.Ligne(20, "Annulé", "Teams", "fermeture annulée") })
                .EndsWith("Vous avez annulé la fermeture de Teams."), "annulé");
            Verifier.Vrai(FabriqueRecits.Raconter(pts, new List<LigneJournal> { FabriqueRecits.Ligne(20, "Jamais", "Teams", "ajouté à la liste « jamais »") })
                .EndsWith("Vous avez gardé Teams, désormais jamais fermé."), "jamais");
            Verifier.Vrai(FabriqueRecits.Raconter(pts, new List<LigneJournal> { FabriqueRecits.Ligne(20, "Sans réponse", "Teams", "rien n'est fermé") })
                .EndsWith("RamWatch a proposé de fermer Teams, sans réponse."), "sans réponse");

            // Windows note la bascule : « Réglage  Mode automatique : désactivé ».
            List<LigneJournal> coupe = new List<LigneJournal> { FabriqueRecits.Ligne(-30, "Réglage", "Mode automatique", "désactivé") };
            Verifier.Vrai(FabriqueRecits.Raconter(pts, coupe, modeAuto: true).EndsWith("le mode automatique était coupé."), "bascule notée");
            // Sans bascule notée, l'état actuel fait foi.
            Verifier.Vrai(FabriqueRecits.Raconter(pts, modeAuto: false).EndsWith("le mode automatique était coupé."), "état actuel");
            // Une bascule notée prime sur l'état actuel : coupé, puis réactivé avant l'épisode.
            List<LigneJournal> reactive = new List<LigneJournal>
                { FabriqueRecits.Ligne(-30, "Réglage", "Mode automatique", "désactivé"), FabriqueRecits.Ligne(-10, "Réglage", "Mode automatique", "activé") };
            Verifier.Vrai(FabriqueRecits.Raconter(pts, reactive, modeAuto: false).EndsWith("Tout est rentré dans l'ordre sans intervention."), "réactivé");
            // Un autre réglage (liste « jamais ») n'est pas une bascule du mode automatique.
            List<LigneJournal> autreReglage = new List<LigneJournal> { FabriqueRecits.Ligne(-30, "Réglage", "Teams", "retiré de la liste « jamais »") };
            Verifier.Vrai(FabriqueRecits.Raconter(pts, autreReglage, modeAuto: true).EndsWith("Tout est rentré dans l'ordre sans intervention."), "autre réglage ignoré");

            List<LigneJournal> partie = new List<LigneJournal> { FabriqueRecits.Ligne(-5, "Partie", "Baldur's Gate 3", "jeu détecté") };
            Verifier.Vrai(FabriqueRecits.Raconter(pts, partie).EndsWith("une partie était en cours."), "partie en cours");
            List<LigneJournal> finie = new List<LigneJournal>(partie) { FabriqueRecits.Ligne(-2, "Partie", "jeu", "terminée") };
            Verifier.Vrai(FabriqueRecits.Raconter(pts, finie).EndsWith("Tout est rentré dans l'ordre sans intervention."), "partie finie");
        }

        public static void Une_ligne_du_journal_ecrite_par_Journal_se_relit()
        {
            Journal.Ecrire("Fermé", "Microsoft Teams", "1,8 Go libérés");
            Journal.Ecrire("Réglage", "Mode automatique", "désactivé");
            string[] lignes = File.ReadAllLines(Journal.Chemin, System.Text.Encoding.UTF8);
            LigneJournal li = Recits.LireLigne(lignes[0]);
            Verifier.Egal(HorlogeTest.Depart, li.Quand, "date");
            Verifier.Egal("Fermé", li.Action, "action");
            Verifier.Egal("Microsoft Teams", li.Appli, "appli");
            Verifier.Egal("1,8 Go libérés", li.Detail, "détail");
            LigneJournal bascule = Recits.LireLigne(lignes[1]);
            Verifier.Egal("Réglage", bascule.Action, "action du réglage");
            Verifier.Egal("Mode automatique", bascule.Appli, "appli du réglage");
            Verifier.Vrai(Recits.LireLigne("ligne écrite à la main") == null, "ligne hors format ignorée");
        }
    }

    internal static class ResumeTests
    {
        private static readonly DateTime T0 = FabriqueRecits.T0;
        private const long GO = FabriqueRecits.GO;
        private const string APPAREIL = "ce PC", ACHAT = "Au prochain achat ou ajout de mémoire";

        private static JourResume Jour(int n, int rouge = 0, long besoin = 10 * GO, long installee = 16 * GO, int minutes = 600)
        {
            return new JourResume { Jour = new DateTime(2026, 11, 1).AddDays(n), Minutes = minutes, MinutesRouge = rouge, BesoinOctets = besoin, InstalleeOctets = installee };
        }

        private static List<JourResume> Jours(int nombre, int rouge = 0, long besoin = 10 * GO, int minutes = 600)
        {
            return Enumerable.Range(0, nombre).Select(n => Jour(n, rouge, besoin, minutes: minutes)).ToList();
        }

        public static void Resumer_une_journee()
        {
            // 100 mesures : 5 au rouge (RAM libre à 8 %, mémoire engagée de 14 Go), 10 à l'orange, le reste calme à 7 Go.
            List<PointHistorique> pts = new List<PointHistorique>();
            for (int m = 0; m < 100; m++)
                pts.Add(m < 5 ? FabriqueRecits.Point(m, disponible: 8, commitOctets: 14 * GO)
                    : m < 15 ? FabriqueRecits.Point(m, commit: 75, commitOctets: 7 * GO)
                    : FabriqueRecits.Point(m, commitOctets: 7 * GO));
            JourResume j = Resume.Resumer(T0, pts, FabriqueRecits.SEUILS, 16 * GO);
            Verifier.Egal(100, j.Minutes, "minutes");
            Verifier.Egal(5, j.MinutesRouge, "seul le rouge compte");
            Verifier.Egal(16 * GO, j.InstalleeOctets, "RAM installée");
            // Le centile 95 ignore les 5 pics : le besoin est la mémoire engagée du quotidien.
            Verifier.Egal(7 * GO, j.BesoinOctets, "besoin");
        }

        public static void La_taille_conseillee_est_une_taille_du_commerce()
        {
            Verifier.Egal(16, Resume.TailleConseillee(13 * GO), "15,6 Go avec la marge");
            Verifier.Egal(32, Resume.TailleConseillee(21 * GO), "25,2 Go");
            Verifier.Egal(128, Resume.TailleConseillee(500 * GO), "au-delà du catalogue");
        }

        public static void L_avis_est_absent_avant_sept_jours()
        {
            Verifier.Vrai(Resume.AvisDeMemoire(Jours(6), APPAREIL, ACHAT) == null, "6 jours");
            // Un jour avec moins d'une heure de mesures ne compte pas.
            Verifier.Vrai(Resume.AvisDeMemoire(Jours(10, minutes: 30), APPAREIL, ACHAT) == null, "jours trop courts");
            // RAM installée inconnue : rien de chiffré à dire.
            List<JourResume> sansRam = Enumerable.Range(0, 7).Select(n => Jour(n, installee: 0)).ToList();
            Verifier.Vrai(Resume.AvisDeMemoire(sansRam, APPAREIL, ACHAT) == null, "RAM inconnue");
        }

        public static void L_avis_dit_que_tout_va_bien()
        {
            AvisMemoire avis = Resume.AvisDeMemoire(Jours(7), APPAREIL, ACHAT);
            Verifier.Egal("Sur les 7 derniers jours, la mémoire n'a jamais manqué. 16 Go suffisent pour votre usage.", avis.Texte, "texte");
            Verifier.Faux(avis.Recommande, "pas de recommandation");
            AvisMemoire peu = Resume.AvisDeMemoire(Jours(7, rouge: 3), APPAREIL, ACHAT);
            Verifier.Vrai(peu.Texte.StartsWith("Sur les 7 derniers jours, la mémoire n'a manqué que 3 min par jour."), peu.Texte);
        }

        public static void L_avis_recommande_plus_de_memoire()
        {
            List<JourResume> jours = Enumerable.Range(0, 10).Select(n => Jour(n, rouge: 130, besoin: (n == 3 ? 21 : 18) * GO)).ToList();
            AvisMemoire avis = Resume.AvisDeMemoire(jours, APPAREIL, ACHAT);
            Verifier.Egal(
                "Sur les 10 derniers jours, ce PC a manqué de mémoire 2 h 10 par jour en moyenne. "
                + "Vos applis demandent jusqu'à 21,0 Go pour 16 Go installés. Au prochain achat ou ajout de mémoire, visez 32 Go.",
                avis.Texte, "texte");
            Verifier.Vrai(avis.Recommande, "recommande");
        }

        public static void Des_pics_courts_ne_font_pas_acheter()
        {
            AvisMemoire avis = Resume.AvisDeMemoire(Jours(7, rouge: 20, besoin: 12 * GO), APPAREIL, ACHAT);
            Verifier.Faux(avis.Recommande, "pas d'achat");
            Verifier.Vrai(avis.Texte.Contains("Ce sont des pics courts : 16 Go suffisent"), avis.Texte);
        }

        // Une mesure d'historique à l'heure donnée : « M;date;engagée %;libre %;engagée octets;limite;appli;octets;processeur ».
        private static string LigneMesure(DateTime quand, long commitOctets)
        {
            return "M;" + quand.ToString("yyyy-MM-ddTHH:mm:ss") + ";50;50;" + commitOctets + ";" + (24 * GO) + ";Safari;" + GO + ";10";
        }

        public static void Mettre_a_jour_resume_les_jours_finis_une_seule_fois()
        {
            DateTime maintenant = Horloge.Maintenant();     // lundi 16/11 à midi
            List<string> lignes = new List<string>();
            for (int j = 3; j >= 0; j--)                    // le 13, le 14, le 15 et aujourd'hui (pas encore résumé)
                for (int m = 0; m < 90; m++)
                    lignes.Add(LigneMesure(maintenant.Date.AddHours(8).AddDays(-j).AddMinutes(m), 5 * GO));
            // Le plus vieux jour de l'historique est entamé par la purge : il ne doit pas être résumé à moitié.
            lignes.Insert(0, LigneMesure(maintenant.AddDays(-7).AddHours(1), 5 * GO));
            File.WriteAllLines(Historique.Chemin, lignes.ToArray());

            Resume.MettreAJour(FabriqueRecits.SEUILS, maintenant, 16 * GO);
            string premier = File.ReadAllText(Resume.Chemin);
            Resume.MettreAJour(FabriqueRecits.SEUILS, maintenant, 16 * GO);
            Verifier.Egal(premier, File.ReadAllText(Resume.Chemin), "second passage : rien de changé");

            List<JourResume> jours = Resume.Lire();
            Verifier.Egal("13,14,15", string.Join(",", jours.Select(j => j.Jour.Day.ToString()).ToArray()), "jours résumés");
            Verifier.Vrai(jours.All(j => j.Minutes == 90 && j.BesoinOctets == 5 * GO && j.InstalleeOctets == 16 * GO), "valeurs");
        }

        public static void Mettre_a_jour_oublie_les_jours_de_plus_de_90_jours()
        {
            DateTime maintenant = Horloge.Maintenant();
            File.WriteAllLines(Resume.Chemin, new[]
            {
                "J;2026-08-01;600;0;" + (5 * GO) + ";" + (16 * GO),     // 107 jours : hors délai
                "J;2026-09-01;600;0;" + (5 * GO) + ";" + (16 * GO),     // 76 jours : gardé
                "ligne abîmée"
            });
            File.WriteAllLines(Historique.Chemin, new[] { LigneMesure(maintenant.Date.AddDays(-1).AddHours(9), 5 * GO) });
            Resume.MettreAJour(FabriqueRecits.SEUILS, maintenant, 16 * GO);
            Verifier.Egal("1/9,15/11", string.Join(",", Resume.Lire().Select(j => j.Jour.Day + "/" + j.Jour.Month).ToArray()), "jours gardés");
        }
    }
}
