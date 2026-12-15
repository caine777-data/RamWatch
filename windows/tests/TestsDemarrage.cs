// Tests de la page Démarrage (cahier § 5.14) : état d'approbation de Windows, ligne de commande,
// protections, mesure du démarrage (calme, abandon, coûts), gain « depuis que », applis dormantes.
// Les lectures du registre elles-mêmes ne sont pas testées ici : elles dépendent du PC.

using System;
using System.Collections.Generic;
using System.IO;

namespace RamWatch.Tests
{
    internal static class DemarrageTests
    {
        public static void L_octet_d_approbation_pair_est_actif_et_impair_desactive()
        {
            Verifier.Vrai(EntreesDemarrage.EstApprouve(null), "sans valeur : actif");
            Verifier.Vrai(EntreesDemarrage.EstApprouve(new byte[] { 2, 0, 0, 0 }), "02 : actif");
            Verifier.Vrai(EntreesDemarrage.EstApprouve(new byte[] { 6 }), "06 : actif");
            Verifier.Faux(EntreesDemarrage.EstApprouve(new byte[] { 3 }), "03 : désactivé");
            Verifier.Faux(EntreesDemarrage.EstApprouve(new byte[] { 7 }), "07 : désactivé");
        }

        public static void La_valeur_ecrite_suit_le_format_du_gestionnaire_des_taches()
        {
            DateTime t = new DateTime(2026, 12, 14, 9, 0, 0);
            byte[] coupe = EntreesDemarrage.ValeurApprobation(false, t);
            Verifier.Egal(12, coupe.Length, "12 octets");
            Verifier.Egal((byte)3, coupe[0], "désactivé : 03");
            Verifier.Egal(t.ToFileTimeUtc(), BitConverter.ToInt64(coupe, 4), "date de désactivation à l'octet 4");
            byte[] remis = EntreesDemarrage.ValeurApprobation(true, t);
            Verifier.Egal((byte)2, remis[0], "actif : 02");
            Verifier.Egal(0L, BitConverter.ToInt64(remis, 4), "pas de date pour une entrée active");
        }

        public static void L_exe_se_lit_entre_guillemets_ou_jusqu_a_point_exe()
        {
            Verifier.Egal(@"C:\Program Files\Razer\RazerAppEngine.exe",
                EntreesDemarrage.ExeDeCommande("\"C:\\Program Files\\Razer\\RazerAppEngine.exe\" --url-params=apps"), "guillemets");
            Verifier.Egal(@"C:\Program Files\Microsoft OneDrive\OneDrive.Sync.Service.exe",
                EntreesDemarrage.ExeDeCommande(@"C:\Program Files\Microsoft OneDrive\OneDrive.Sync.Service.exe"), "espaces sans guillemets");
            Verifier.Egal(@"C:\Outils\a.exe", EntreesDemarrage.ExeDeCommande(@"C:\Outils\a.exe /tray"), "arguments coupés");
            Verifier.Egal("", EntreesDemarrage.ExeDeCommande("  "), "vide");
        }

        public static void Pilotes_securite_composants_et_RamWatch_sont_proteges()
        {
            Verifier.Vrai(EntreesDemarrage.Protection("RtkAudUService", @"C:\WINDOWS\System32\DriverStore\x\RtkAudUService64.exe", "Realtek Semiconductor") != null, "pilote Realtek");
            Verifier.Vrai(EntreesDemarrage.Protection("SecurityHealth", @"C:\WINDOWS\system32\SecurityHealthSystray.exe", "Microsoft Corporation") != null, "sécurité Windows");
            Verifier.Vrai(EntreesDemarrage.Protection("AVP", @"C:\Program Files\Kaspersky Lab\avpui.exe", "AO Kaspersky Lab") != null, "antivirus");
            Verifier.Vrai(EntreesDemarrage.Protection("RamWatch", @"C:\x\RamWatch.exe", "Icare & Dédale") != null, "RamWatch lui-même");
            Verifier.Egal(null, EntreesDemarrage.Protection("RazerAppEngine", @"C:\Program Files\Razer\RazerAppEngine.exe", "Razer Inc."), "Razer : libre");
            Verifier.Egal(null, EntreesDemarrage.Protection("OneDrive", @"C:\Program Files\Microsoft OneDrive\OneDrive.exe", "Microsoft Corporation"), "OneDrive : libre");
        }

        public static void Une_entree_de_la_machine_ou_protegee_n_est_pas_modifiable()
        {
            Verifier.Vrai(new EntreeDemarrage { Source = SourceDemarrage.RunUtilisateur }.Modifiable, "Run de l'utilisateur");
            Verifier.Vrai(new EntreeDemarrage { Source = SourceDemarrage.DossierUtilisateur }.Modifiable, "dossier Démarrage de l'utilisateur");
            Verifier.Faux(new EntreeDemarrage { Source = SourceDemarrage.RunMachine }.Modifiable, "Run de la machine");
            Verifier.Faux(new EntreeDemarrage { Source = SourceDemarrage.Store }.Modifiable, "Store");
            Verifier.Faux(new EntreeDemarrage { Source = SourceDemarrage.RunUtilisateur, Protection = "pilote" }.Modifiable, "protégée");
        }

        // Démarrage simulé : ouverture à l'heure fixe de l'horloge, un relevé toutes les 5 s.
        private static SuiviDemarrage Suivi(out DateTime ouverture)
        {
            ouverture = Horloge.Maintenant();
            return new SuiviDemarrage(ouverture, ouverture.AddSeconds(20));
        }

        private static void Relevés(SuiviDemarrage s, int nombre, int processeur, double disque, List<GroupeProcessus> groupes)
        {
            for (int i = 0; i < nombre; i++)
            {
                HorlogeTest.AvancerSecondes(5);
                s.Relever(processeur, disque, groupes, true);
            }
        }

        public static void Le_demarrage_dure_jusqu_au_premier_calme_tenu_dix_secondes()
        {
            DateTime ouverture;
            SuiviDemarrage s = Suivi(out ouverture);
            List<GroupeProcessus> groupes = new List<GroupeProcessus> { Fictif.Groupe("Razer", 600) };
            Relevés(s, 8, 70, 60, groupes);     // 40 s de PC occupé
            Relevés(s, 1, 30, 10, groupes);     // processeur encore trop haut
            Relevés(s, 3, 5, 10, groupes);      // calme dès 50 s, tenu 10 s
            Relevés(s, 15, 5, 10, groupes);     // on dépasse les 2 minutes de coûts
            Verifier.Faux(s.MesureEnCours, "mesure terminée");
            Verifier.Egal(1, s.Donnees.Demarrages.Count, "un démarrage noté");
            Verifier.Egal(50, s.Donnees.Demarrages[0].Secondes, "PC utilisable à 50 s");
            Verifier.Vrai(s.Donnees.Couts.ContainsKey("Razer"), "coût de Razer noté");
        }

        public static void Un_disque_inconnu_ne_retient_pas_la_mesure()
        {
            DateTime ouverture;
            SuiviDemarrage s = Suivi(out ouverture);
            Relevés(s, 30, 5, -1, new List<GroupeProcessus>());
            Verifier.Egal(5, s.Donnees.Demarrages[0].Secondes, "calme dès le premier relevé");
        }

        public static void Pas_calme_en_dix_minutes_donne_moins_un()
        {
            DateTime ouverture;
            SuiviDemarrage s = Suivi(out ouverture);
            Relevés(s, 125, 80, 50, new List<GroupeProcessus>());
            Verifier.Egal(-1, s.Donnees.Demarrages[0].Secondes, "abandon après 10 min");
        }

        public static void RamWatch_lance_longtemps_apres_la_session_ne_mesure_rien()
        {
            DateTime maintenant = Horloge.Maintenant();
            SuiviDemarrage s = new SuiviDemarrage(maintenant.AddMinutes(-30), maintenant);
            Verifier.Faux(s.MesureEnCours, "lancé à la main 30 min après");
            Verifier.Faux(new SuiviDemarrage(DateTime.MinValue, maintenant).MesureEnCours, "ouverture inconnue");
        }

        public static void La_mesure_est_relue_au_lancement_suivant()
        {
            DateTime ouverture;
            SuiviDemarrage s = Suivi(out ouverture);
            Relevés(s, 30, 5, 5, new List<GroupeProcessus>());
            SuiviDemarrage relu = new SuiviDemarrage(DateTime.MinValue, Horloge.Maintenant());
            Verifier.Egal(1, relu.Donnees.Demarrages.Count, "démarrage relu");
            Verifier.Egal(ouverture, relu.Donnees.Demarrages[0].Date, "date relue à l'heure locale");
        }

        public static void Le_gain_compare_les_demarrages_d_avant_et_d_apres_la_coupure()
        {
            DateTime t = new DateTime(2026, 12, 1, 8, 0, 0);
            DonneesDemarrage d = new DonneesDemarrage();
            foreach (int s in new[] { 60, 58, 62 }) { d.Demarrages.Add(new MesureDemarrage { Date = t, Secondes = s }); t = t.AddDays(1); }
            d.Desactivations.Add(new Desactivation { Cle = "k", Libelle = "Razer Synapse", Date = t, Octets = 610L << 20 });
            Verifier.Egal<GainDemarrage>(null, SuiviDemarrage.Gain(d), "pas encore redémarré : rien de constaté");
            t = t.AddHours(12);
            d.Demarrages.Add(new MesureDemarrage { Date = t, Secondes = 46 });
            GainDemarrage gain = SuiviDemarrage.Gain(d);
            Verifier.Egal(14, gain.Secondes, "60 de moyenne avant, 46 après");
            Verifier.Egal(610L << 20, gain.Octets, "mémoire rendue");
            d.Demarrages.Add(new MesureDemarrage { Date = t.AddDays(1), Secondes = 90 });
            Verifier.Egal(0, SuiviDemarrage.Gain(d).Secondes, "démarrage plus lent après : pas de gain en secondes affiché");
        }

        public static void Le_niveau_de_processeur_a_trois_paliers()
        {
            Verifier.Egal("faible", SuiviDemarrage.NiveauProcesseur(1), "1 %");
            Verifier.Egal("moyen", SuiviDemarrage.NiveauProcesseur(4), "4 %");
            Verifier.Egal("élevé", SuiviDemarrage.NiveauProcesseur(12), "12 %");
        }

        public static void Une_appli_est_dormante_apres_quatre_vingt_dix_jours_sans_ouverture()
        {
            DateTime maintenant = Horloge.Maintenant(), unAn = maintenant.AddYears(-1), hier = maintenant.AddDays(-120);
            Verifier.Vrai(AppliDormantes.EstDormante(new AppliInstallee { Installation = unAn, DerniereOuverture = maintenant.AddDays(-200) }, maintenant, hier), "ouverte il y a 200 jours");
            Verifier.Faux(AppliDormantes.EstDormante(new AppliInstallee { Installation = unAn, DerniereOuverture = maintenant.AddDays(-10) }, maintenant, hier), "ouverte il y a 10 jours");
            Verifier.Faux(AppliDormantes.EstDormante(new AppliInstallee { Installation = maintenant.AddDays(-20), DerniereOuverture = maintenant.AddDays(-15) }, maintenant, hier), "installée il y a 20 jours");
            Verifier.Vrai(AppliDormantes.EstDormante(new AppliInstallee { Installation = DateTime.MinValue, DerniereOuverture = DateTime.MinValue }, maintenant, unAn), "un an d'observation sans la voir : dormante");
        }

        public static void Sans_ouverture_connue_il_faut_quatre_vingt_dix_jours_d_observation_par_RamWatch()
        {
            DateTime maintenant = Horloge.Maintenant(), unAn = maintenant.AddYears(-1);
            AppliInstallee jamaisVue = new AppliInstallee { Installation = unAn, DerniereOuverture = DateTime.MinValue };
            Verifier.Faux(AppliDormantes.EstDormante(jamaisVue, maintenant, maintenant.AddDays(-1)), "RamWatch observe depuis hier : on ne sait pas");
            Verifier.Faux(AppliDormantes.EstDormante(new AppliInstallee { Installation = unAn, DerniereOuverture = maintenant.AddDays(-200) }, maintenant, maintenant.AddDays(-1)),
                "même vieille dans le compteur de Windows : pas avant 90 jours d'observation");
            Verifier.Vrai(AppliDormantes.EstDormante(jamaisVue, maintenant, maintenant.AddDays(-120)), "120 jours d'observation sans la voir : dormante");
        }

        public static void Les_jeux_ne_sont_jamais_proposes()
        {
            Verifier.Vrai(AppliDormantes.EstUnJeu(@"D:\SteamLibrary\steamapps\common\Metaphor", null), "Steam");
            Verifier.Vrai(AppliDormantes.EstUnJeu(@"C:\Program Files\EA Games\Battlefield 6", null), "EA");
            Verifier.Vrai(AppliDormantes.EstUnJeu(@"C:\Jeux\X", "steam://uninstall/123"), "désinstallation par Steam");
            Verifier.Faux(AppliDormantes.EstUnJeu(@"C:\Program Files\Zoom", "C:\\Program Files\\Zoom\\uninstall.exe"), "Zoom");
        }

        public static void Bibliotheques_pilotes_et_dossiers_trop_larges_ne_sont_pas_candidats()
        {
            string pf = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
            Verifier.Vrai(AppliDormantes.EstCandidate("Zoom Workplace", "Zoom Communications", Path.Combine(pf, "Zoom")), "appli ordinaire");
            Verifier.Faux(AppliDormantes.EstCandidate("Microsoft Visual C++ 2015-2022 Redistributable", "Microsoft Corporation", Path.Combine(pf, "x")), "bibliothèque");
            Verifier.Faux(AppliDormantes.EstCandidate("NVIDIA Graphics Driver", "NVIDIA Corporation", Path.Combine(pf, "NVIDIA")), "pilote");
            Verifier.Faux(AppliDormantes.EstCandidate("Outil", "Quelqu'un", pf), "Program Files lui-même");
            Verifier.Faux(AppliDormantes.EstCandidate("Outil", "Quelqu'un", ""), "sans dossier");
        }

        public static void Le_dossier_vient_d_InstallLocation_ou_de_l_icone()
        {
            Verifier.Egal(@"C:\Apps\Zoom", AppliDormantes.DossierAppli(@"C:\Apps\Zoom\", null), "InstallLocation");
            Verifier.Egal(@"C:\Apps\Blender", AppliDormantes.DossierAppli("", "\"C:\\Apps\\Blender\\blender.exe\",0"), "icône avec index");
            Verifier.Egal("", AppliDormantes.DossierAppli("", @"C:\Windows\Installer\{x}\icone.ico"), "icône hors exe : inconnu");
        }

        public static void UserAssist_se_dechiffre_en_rot13()
        {
            Verifier.Egal(@"P:\Cebtenz Svyrf\mbbz.rkr", AppliDormantes.Rot13(@"C:\Program Files\zoom.exe"), "chiffre");
            Verifier.Egal(@"C:\Program Files\zoom.exe", AppliDormantes.Rot13(AppliDormantes.Rot13(@"C:\Program Files\zoom.exe")), "aller-retour");
        }

        public static void La_derniere_ouverture_se_dit_en_mois()
        {
            DateTime maintenant = Horloge.Maintenant();
            Verifier.Egal("il y a 7 mois", AppliDormantes.DepuisQuand(new AppliInstallee { DerniereOuverture = maintenant.AddDays(-215) }, maintenant), "7 mois");
            Verifier.Egal("il y a plus d'un an", AppliDormantes.DepuisQuand(new AppliInstallee { DerniereOuverture = maintenant.AddDays(-400) }, maintenant), "un an");
            Verifier.Egal("aucune ouverture relevée", AppliDormantes.DepuisQuand(new AppliInstallee(), maintenant), "inconnue");
        }

        public static void Les_tailles_se_disent_en_Mo_sous_le_gigaoctet()
        {
            Verifier.Egal("410 Mo", Format.Taille(410L << 20), "Mo");
            Verifier.Egal("1,8 Go", Format.Taille((long)(1.8 * (1L << 30))), "Go");
        }
    }
}
