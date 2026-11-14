// Tests du mode efficacité (pendant un jeu ou une tâche lourde). Les appels à Windows sont
// remplacés par des faux qui notent ce qui aurait été ralenti ou rétabli.

using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace RamWatch.Tests
{
    internal static class EfficaciteTests
    {
        // Faux appels à Windows : chaque ralentissement réussit et baisse la priorité.
        private sealed class Faux
        {
            public readonly HashSet<int> Ralentis = new HashSet<int>();
            public readonly List<int> Rendus = new List<int>();
            public string PremierPlan = "jeu";

            public ModeEfficacite Creer()
            {
                return new ModeEfficacite(
                    delegate(int pid, out bool prioriteBaissee) { prioriteBaissee = true; return Ralentis.Add(pid); },
                    (pid, prioriteBaissee) => { Ralentis.Remove(pid); Rendus.Add(pid); },
                    () => PremierPlan);
            }
        }

        private static void RienAProteger(List<GroupeProcessus> groupes) { }

        private static bool EstRalenti(Faux f, GroupeProcessus g) { return f.Ralentis.Contains(g.Ids[0]); }

        public static void Ralentit_seulement_les_applis_inactives_assez_grosses_et_libres()
        {
            Faux f = new Faux();
            ModeEfficacite mode = f.Creer();
            GroupeProcessus endormie = Fictif.Groupe("discord", mo: 300, inactifMin: 10);
            GroupeProcessus active = Fictif.Groupe("musique", mo: 300, inactifMin: 2);
            GroupeProcessus petite = Fictif.Groupe("petite", mo: 30, inactifMin: 10);
            GroupeProcessus lanceur = Fictif.Groupe("steam", mo: 300, inactifMin: 10);
            GroupeProcessus miseAJour = Fictif.Groupe("OneDriveUpdater", mo: 300, inactifMin: 10);
            GroupeProcessus jeu = Fictif.Groupe("jeu", mo: 3000, inactifMin: 10);
            GroupeProcessus protegee = Fictif.Groupe("obs", mo: 300, inactifMin: 10);
            List<GroupeProcessus> groupes = new List<GroupeProcessus> { endormie, active, petite, lanceur, miseAJour, jeu, protegee };

            mode.Suivre(true, "Jeu", groupes, gs => protegee.Protection = "joue du son");

            Verifier.Vrai(EstRalenti(f, endormie), "appli inactive depuis 10 min : ralentie");
            Verifier.Faux(EstRalenti(f, active), "inactive depuis 2 min seulement : épargnée");
            Verifier.Faux(EstRalenti(f, petite), "30 Mo : épargnée");
            Verifier.Faux(EstRalenti(f, lanceur), "lanceur de jeux : épargné");
            Verifier.Faux(EstRalenti(f, miseAJour), "outil de mise à jour : épargné");
            Verifier.Faux(EstRalenti(f, jeu), "appli au premier plan : épargnée");
            Verifier.Faux(EstRalenti(f, protegee), "appli protégée : épargnée");
            Verifier.Vrai(mode.Concerne("DISCORD"), "Concerne compare les noms sans la casse");
        }

        public static void Une_seule_revue_par_minute()
        {
            Faux f = new Faux();
            ModeEfficacite mode = f.Creer();
            List<GroupeProcessus> groupes = new List<GroupeProcessus> { Fictif.Groupe("discord", inactifMin: 10) };
            mode.Suivre(true, "Jeu", groupes, RienAProteger);

            GroupeProcessus arrivee = Fictif.Groupe("slack", inactifMin: 10);
            groupes.Add(arrivee);
            HorlogeTest.AvancerSecondes(30);
            mode.Suivre(true, "Jeu", groupes, RienAProteger);
            Verifier.Faux(EstRalenti(f, arrivee), "30 s après la revue : pas encore");
            HorlogeTest.AvancerSecondes(30);
            mode.Suivre(true, "Jeu", groupes, RienAProteger);
            Verifier.Vrai(EstRalenti(f, arrivee), "60 s après : ralentie");
        }

        public static void Une_appli_qui_se_reveille_retrouve_sa_vitesse_aussitot()
        {
            Faux f = new Faux();
            ModeEfficacite mode = f.Creer();
            GroupeProcessus g = Fictif.Groupe("discord", inactifMin: 10);
            GroupeProcessus autre = Fictif.Groupe("slack", inactifMin: 10);
            List<GroupeProcessus> groupes = new List<GroupeProcessus> { g, autre };
            mode.Suivre(true, "Jeu", groupes, RienAProteger);

            HorlogeTest.AvancerSecondes(5);
            g.DerniereActivite = HorlogeTest.Maintenant;    // un message arrive
            mode.Suivre(true, "Jeu", groupes, RienAProteger);
            Verifier.Faux(EstRalenti(f, g), "réveillée : vitesse rendue sans attendre la revue");
            Verifier.Vrai(EstRalenti(f, autre), "l'autre reste ralentie");

            HorlogeTest.AvancerSecondes(5);
            f.PremierPlan = "slack";                        // ramenée au premier plan
            mode.Suivre(true, "Jeu", groupes, RienAProteger);
            Verifier.Faux(EstRalenti(f, autre), "au premier plan : vitesse rendue");
        }

        public static void Fin_du_profil_tout_est_retabli_et_journalise()
        {
            Faux f = new Faux();
            ModeEfficacite mode = f.Creer();
            List<GroupeProcessus> groupes = new List<GroupeProcessus>
            {
                Fictif.Groupe("discord", inactifMin: 10), Fictif.Groupe("slack", inactifMin: 10)
            };
            mode.Suivre(true, "Jeu", groupes, RienAProteger);
            Verifier.Egal(2, f.Ralentis.Count, "deux applis ralenties");
            Verifier.Vrai(File.Exists(Path.Combine(Reglages.Dossier, "efficacite.txt")), "filet de sécurité écrit");

            mode.Suivre(false, "Bureau", groupes, RienAProteger);
            Verifier.Egal(0, f.Ralentis.Count, "toutes rétablies");
            Verifier.Egal(0, mode.Libelles.Count, "plus rien dans la liste affichée");
            Verifier.Faux(File.Exists(Path.Combine(Reglages.Dossier, "efficacite.txt")), "filet de sécurité effacé");

            string[] journal = File.ReadAllLines(Journal.Chemin);
            Verifier.Egal(2, journal.Length, "une ligne pour l'entrée, une pour la sortie");
            Verifier.Vrai(journal[0].Contains("2 applis en arrière-plan"), "entrée groupée : " + journal[0]);
            Verifier.Vrai(journal[1].Contains("vitesse normale rendue, fin du profil Jeu"), "sortie : " + journal[1]);
        }

        public static void Une_appli_n_est_annoncee_qu_une_fois_par_profil()
        {
            Faux f = new Faux();
            ModeEfficacite mode = f.Creer();
            GroupeProcessus g = Fictif.Groupe("discord", inactifMin: 10);
            List<GroupeProcessus> groupes = new List<GroupeProcessus> { g };
            mode.Suivre(true, "Jeu", groupes, RienAProteger);

            // Elle se réveille, se rendort, et repasse en mode efficacité à la revue suivante.
            HorlogeTest.AvancerSecondes(5);
            g.DerniereActivite = HorlogeTest.Maintenant;
            mode.Suivre(true, "Jeu", groupes, RienAProteger);
            HorlogeTest.AvancerMinutes(6);
            mode.Suivre(true, "Jeu", groupes, RienAProteger);
            Verifier.Vrai(EstRalenti(f, g), "de nouveau ralentie après 5 min d'inactivité");
            Verifier.Egal(1, File.ReadAllLines(Journal.Chemin).Length, "le journal ne la répète pas");
        }

        public static void Le_filet_de_securite_ignore_un_processus_disparu()
        {
            // Un RamWatch arrêté de force a laissé une ligne ; le processus n'existe plus
            // (date de création introuvable) : on ne touche pas au pid, que Windows a pu redonner.
            File.WriteAllText(Path.Combine(Reglages.Dossier, "efficacite.txt"), "900999;132000000000000000;1\r\n");
            Faux f = new Faux();
            f.Creer();
            Verifier.Egal(0, f.Rendus.Count, "aucun processus touché");
            Verifier.Faux(File.Exists(Path.Combine(Reglages.Dossier, "efficacite.txt")), "fichier traité puis effacé");
        }
    }
}
