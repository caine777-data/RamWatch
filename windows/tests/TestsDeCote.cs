// Tests de « Mettre de côté » et « Reprendre » (DeCote.cs, ModeJeu.cs). Mêmes cas que la fin de
// mac/tests/test_arbitre.py, plus le découpage des arguments, propre à Windows.
//
// Fermer, relancer, analyser les protections et lire la ligne de commande sont remplacés par des
// doublures : aucun vrai processus n'est touché, et les écritures vont dans le dossier de test.

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace RamWatch.Tests
{
    /// <summary>Le « système » des tests : note ce qu'on lui demande de fermer et de rouvrir.</summary>
    internal sealed class FauxSysteme
    {
        public readonly List<string> Fermees = new List<string>();
        public readonly List<string> Relances = new List<string>();                 // « exe|arguments »
        public readonly HashSet<string> Sonores = new HashSet<string>();            // noms d'applis qui jouent du son
        public readonly Dictionary<int, string> LignesDeCommande = new Dictionary<int, string>();

        public void Analyser(List<GroupeProcessus> groupes)
        {
            foreach (GroupeProcessus g in groupes)
            {
                g.AUneFenetre = true;
                g.Protection = Sonores.Contains(g.Nom) ? "joue du son" : null;
            }
        }

        public bool Fermer(GroupeProcessus g)
        {
            Fermees.Add(g.Nom);
            return true;
        }

        public string Relancer(string exe, string arguments)
        {
            Relances.Add(exe + "|" + arguments);
            return null;
        }

        public string LireLigne(int pid)
        {
            string ligne;
            return LignesDeCommande.TryGetValue(pid, out ligne) ? ligne : null;
        }

        public MiseDeCote Creer(Reglages reglages)
        {
            return new MiseDeCote(reglages, Analyser, Fermer, Relancer, LireLigne);
        }
    }

    internal static class DeCoteTests
    {
        private static GroupeProcessus Appli(string nom, long mo, string chemin = null)
        {
            GroupeProcessus g = Fictif.Groupe(nom, mo);
            g.Chemin = chemin ?? @"C:\Apps\" + nom + @"\" + nom + ".exe";
            return g;
        }

        private static Reglages ReglagesAvec(params string[] noms)
        {
            Reglages r = Reglages.Charger();
            foreach (string nom in noms) r.BasculerAvantDeJouer(nom);
            return r;
        }

        private static string DerniereLigne() { return Journal.DernieresLignes(1)[0]; }

        public static void Mettre_de_cote_puis_reprendre_survit_a_un_redemarrage_de_ramwatch()
        {
            Reglages r = ReglagesAvec("Teams", "Musique");
            FauxSysteme s = new FauxSysteme();
            GroupeProcessus teams = Appli("Teams", 2000), musique = Appli("Musique", 1000);
            s.Sonores.Add("Musique");
            // Teams avait un document ouvert par double-clic : Windows ne le restaurera pas, RamWatch le rouvre.
            string document = Path.Combine(Reglages.Dossier, "notes.txt");
            File.WriteAllText(document, "x");
            s.LignesDeCommande[teams.Ids[0]] = "\"" + teams.Chemin + "\" \"" + document + "\"";
            List<GroupeProcessus> groupes = new List<GroupeProcessus> { teams, musique };

            MiseDeCote dc = s.Creer(r);
            Verifier.Egal("Teams", string.Join(",", dc.Candidates(groupes).Select(g => g.Nom).ToArray()), "le compte du menu exclut les protégées");
            Verifier.Egal("Teams", string.Join(",", dc.MettreDeCote(groupes, MiseDeCote.A_LA_MAIN).ToArray()), "jamais une appli qui joue du son");
            Verifier.Vrai(DerniereLigne().Contains("De côté"), DerniereLigne());

            // RamWatch quitté puis relancé : la liste est relue dans de-cote.json.
            MiseDeCote relu = s.Creer(r);
            Verifier.Egal("Teams", string.Join(",", relu.Applis.Select(a => a.Nom).ToArray()), "liste relue");
            Verifier.Egal("Teams", string.Join(",", relu.Reprendre(new List<GroupeProcessus> { musique }, "reprise").ToArray()), "reprise");
            Verifier.Egal(teams.Chemin + "|\"" + document + "\"", string.Join(";", s.Relances.ToArray()), "exe et document rouverts");
            Verifier.Egal(0, s.Creer(r).Applis.Count, "la reprise vide le fichier");
            Verifier.Faux(File.Exists(Path.Combine(Reglages.Dossier, MiseDeCote.FICHIER)), "fichier supprimé");
        }

        public static void Reprendre_ne_double_pas_une_appli_deja_rouverte()
        {
            Reglages r = ReglagesAvec("Teams");
            FauxSysteme s = new FauxSysteme();
            GroupeProcessus teams = Appli("Teams", 2000);
            MiseDeCote dc = s.Creer(r);
            dc.MettreDeCote(new List<GroupeProcessus> { teams }, MiseDeCote.A_LA_MAIN);
            Verifier.Egal(0, dc.Reprendre(new List<GroupeProcessus> { teams }, "reprise").Count, "rien de relancé");
            Verifier.Egal(0, s.Relances.Count, "aucun lancement");
        }

        public static void Une_mise_de_cote_a_la_main_n_est_pas_reprise_a_la_fin_de_la_partie()
        {
            Reglages r = ReglagesAvec("Teams", "Chrome");
            FauxSysteme s = new FauxSysteme();
            GroupeProcessus teams = Appli("Teams", 2000), chrome = Appli("Chrome", 3000);
            MiseDeCote dc = s.Creer(r);
            List<string> infos = new List<string>();
            ModeJeu mj = new ModeJeu(dc, infos.Add);
            dc.MettreDeCote(new List<GroupeProcessus> { teams }, MiseDeCote.A_LA_MAIN);
            GroupeProcessus jeu = Appli("Hades", 4000, @"C:\Program Files (x86)\Steam\steamapps\common\Hades\Hades.exe");
            mj.Suivre(new List<GroupeProcessus> { chrome });
            mj.Suivre(new List<GroupeProcessus> { chrome, jeu });
            mj.Suivre(new List<GroupeProcessus>());
            Verifier.Vrai(s.Relances.Count == 0 && infos.Count == 0, "l'utilisateur garde la main sur la reprise");
            Verifier.Egal("Chrome,Teams", string.Join(",", dc.Applis.Select(a => a.Nom).OrderBy(n => n).ToArray()), "les deux restent de côté");
        }

        public static void Une_mise_de_cote_du_mode_jeu_est_reprise_a_la_fin_de_la_partie()
        {
            Reglages r = ReglagesAvec("Chrome");
            FauxSysteme s = new FauxSysteme();
            GroupeProcessus chrome = Appli("Chrome", 3000);
            List<string> infos = new List<string>();
            ModeJeu mj = new ModeJeu(s.Creer(r), infos.Add);
            GroupeProcessus jeu = Appli("Hades", 4000, @"C:\Program Files (x86)\Steam\steamapps\common\Hades\Hades.exe");
            mj.Suivre(new List<GroupeProcessus> { chrome });
            mj.Suivre(new List<GroupeProcessus> { chrome, jeu });
            Verifier.Vrai(DerniereLigne().Contains("Avant jeu"), DerniereLigne());
            mj.Suivre(new List<GroupeProcessus>());
            Verifier.Egal(chrome.Chemin + "|", string.Join(";", s.Relances.ToArray()), "Chrome rouvert, sans document");
            Verifier.Egal("Partie terminée. Relancé : Chrome.", string.Join("", infos.ToArray()), "notification");
        }

        public static void Un_fichier_de_cote_abime_est_oublie_et_signale()
        {
            File.WriteAllText(Path.Combine(Reglages.Dossier, MiseDeCote.FICHIER), "{pas du json");
            MiseDeCote dc = new FauxSysteme().Creer(ReglagesAvec());
            Verifier.Egal(0, dc.Applis.Count, "liste oubliée");
            Verifier.Vrai(DerniereLigne().Contains("illisible"), DerniereLigne());
        }

        // --- Découpage des arguments (pur : aucun disque) ---------------------------------

        private static bool Existe(string chemin) { return chemin == @"C:\Docs\mon fichier.txt" || chemin == @"C:\Docs\note.txt"; }

        public static void Arguments_exe_entre_guillemets_et_document_entre_guillemets()
        {
            Verifier.Egal("\"C:\\Docs\\mon fichier.txt\"",
                MiseDeCote.DocumentUnique("\"C:\\Program Files\\App\\app.exe\" \"C:\\Docs\\mon fichier.txt\"", Existe), "document gardé");
        }

        public static void Arguments_exe_sans_guillemets_et_document_avec_ou_sans_guillemets()
        {
            Verifier.Egal("\"C:\\Docs\\note.txt\"", MiseDeCote.DocumentUnique(@"C:\App\app.exe C:\Docs\note.txt", Existe), "sans guillemets");
            Verifier.Egal("\"C:\\Docs\\mon fichier.txt\"", MiseDeCote.DocumentUnique(@"C:\App\app.exe C:\Docs\mon fichier.txt", Existe), "espaces sans guillemets");
            Verifier.Egal("\"C:\\Docs\\note.txt\"", MiseDeCote.DocumentUnique("C:\\App\\app.exe \"C:\\Docs\\note.txt\"", Existe), "exe nu, document entre guillemets");
        }

        public static void Arguments_options_seules_ou_sans_argument_donnent_vide()
        {
            Verifier.Egal("", MiseDeCote.DocumentUnique("\"C:\\App\\app.exe\" --type=renderer --lang=fr", Existe), "options internes");
            Verifier.Egal("", MiseDeCote.DocumentUnique("\"C:\\App\\app.exe\"", Existe), "exe seul");
            Verifier.Egal("", MiseDeCote.DocumentUnique(@"C:\App\app.exe", Existe), "exe nu seul");
            Verifier.Egal("", MiseDeCote.DocumentUnique("\"C:\\App\\app.exe\" \"C:\\Docs\\note.txt\" \"C:\\Docs\\mon fichier.txt\"", Existe), "plusieurs fichiers : pas un document unique");
            Verifier.Egal("", MiseDeCote.DocumentUnique(null, Existe), "ligne illisible");
        }

        public static void Arguments_document_inexistant_donne_vide()
        {
            Verifier.Egal("", MiseDeCote.DocumentUnique("\"C:\\App\\app.exe\" \"C:\\Docs\\absent.txt\"", Existe), "document inexistant");
        }
    }
}
