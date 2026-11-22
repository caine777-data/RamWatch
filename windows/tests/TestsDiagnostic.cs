// Tests du diagnostic « ce n'est pas la mémoire » (Diagnostic.cs, cahier § 5.12) : choix de la
// cause, résumé d'une minute, annonce de l'Accueil, épisodes et récits hors mémoire, relecture
// des nouvelles colonnes de l'historique. Les relevés PDH eux-mêmes (SondesSysteme) ne sont pas
// testés ici : ils dépendent du matériel.

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace RamWatch.Tests
{
    /// <summary>Pilote fictif : au repos, libérable, et compte ses libérations.</summary>
    internal sealed class FauxPilote : IPilote
    {
        public string NomGroupe;
        public bool Occupe;
        public int Liberations;
        public string Nom { get { return NomGroupe; } }
        public string Explication { get { return "modèles déchargés"; } }
        public string ProtectionSiOccupe { get { return "travaille"; } }
        public bool UneLiberationParRepos { get { return true; } }
        public long TailleMinOctets { get { return 0; } }
        public void Actualiser(List<GroupeProcessus> groupes, bool groupesFrais) { }
        public bool EstConcerne(GroupeProcessus g) { return g.Nom == NomGroupe; }
        public long OctetsGeres(List<GroupeProcessus> groupes) { return 0; }
        public bool EstOccupe { get { return Occupe; } }
        public bool PeutLiberer { get { return true; } }
        public DateTime DerniereActivite { get { return DateTime.Now; } }   // actif à l'instant : LibererAuRepos refuserait
        public void Liberer(List<GroupeProcessus> groupes) { Liberations++; }
    }

    internal static class DiagnosticTests
    {
        public static void Au_debut_d_une_partie_seuls_les_pilotes_au_repos_qui_tiennent_la_carte_sont_liberes()
        {
            FauxPilote comfy = new FauxPilote { NomGroupe = "python" }, ollama = new FauxPilote { NomGroupe = "ollama", Occupe = true },
                demons = new FauxPilote { NomGroupe = "java" };
            GestionPilotes pilotes = new GestionPilotes(comfy, ollama, demons);
            List<GroupeProcessus> groupes = new[] { "python", "ollama", "java" }.Select(n => new GroupeProcessus { Nom = n, Libelle = n }).ToList();
            Dictionary<string, long> carte = new Dictionary<string, long> { { "python", 6 * FabriqueRecits.GO }, { "ollama", 4 * FabriqueRecits.GO }, { "java", 0 } };
            List<string> liberes = pilotes.LibererCarte(groupes, g => carte[g.Nom]);
            Verifier.Egal("python", string.Join(",", liberes.ToArray()), "ni celui qui calcule ni celui sans carte");
            Verifier.Egal(1, comfy.Liberations, "une libération, sans attendre l'inactivité");
            Verifier.Egal(0, pilotes.LibererCarte(groupes, g => carte[g.Nom]).Count, "déjà libéré : pas deux fois");
        }

        private static MesureInstant Calme() { return new MesureInstant { Disque = 5, Limite = 100, Processeur = 10, Carte = 30 }; }

        private static MesureInstant DisqueSature(string appli = "svchost")
        {
            MesureInstant m = Calme();
            m.Disque = 97;
            m.AppliDisque = appli;
            return m;
        }

        public static void La_carte_pleine_qui_deborde_passe_avant_le_disque()
        {
            MesureInstant m = DisqueSature();
            m.Carte = 98;
            m.DebordementOctets = 2 * FabriqueRecits.GO;
            m.AppliCarte = "Jeu";
            Verifier.Egal(Diagnostic.CARTE, Diagnostic.Cause(m), "carte d'abord");
            m.DebordementOctets = 300L * 1024 * 1024;
            Verifier.Egal(Diagnostic.DISQUE, Diagnostic.Cause(m), "pleine sans déborder : pas un ralentissement");
        }

        public static void Le_bridage_dit_chaleur_ou_batterie()
        {
            MesureInstant m = Calme();
            m.Limite = 60;
            Verifier.Egal(Diagnostic.BRIDE_SECTEUR, Diagnostic.Cause(m), "secteur");
            m.SurBatterie = true;
            Verifier.Egal("le processeur était bridé, sans doute par l'économie d'énergie sur batterie",
                Diagnostic.Phrase(Diagnostic.Cause(m), "", false), "phrase batterie");
            m.Limite = -1;
            Verifier.Egal("", Diagnostic.Cause(m), "compteur absent : rien");
        }

        public static void Une_minute_retient_la_cause_majoritaire_seulement()
        {
            SuiviCauses suivi = new SuiviCauses();
            for (int i = 0; i < 7; i++) suivi.Enregistrer(DisqueSature(i == 0 ? "avp" : "svchost"), 0);
            for (int i = 0; i < 5; i++) suivi.Enregistrer(Calme(), 0);
            MinuteDiagnostic d = suivi.ResumerMinute();
            Verifier.Egal(Diagnostic.DISQUE, d.Cause, "7 relevés sur 12");
            Verifier.Egal("svchost", d.Appli, "l'appli la plus fréquente");
            for (int i = 0; i < 5; i++) suivi.Enregistrer(DisqueSature(), 0);
            for (int i = 0; i < 7; i++) suivi.Enregistrer(Calme(), 0);
            Verifier.Egal("", suivi.ResumerMinute().Cause, "un pic minoritaire n'est pas une cause");
        }

        public static void L_accueil_n_annonce_qu_apres_deux_minutes_et_memoire_au_vert()
        {
            HorlogeTest.Remettre();
            SuiviCauses suivi = new SuiviCauses();
            suivi.Enregistrer(DisqueSature(), 0);
            Verifier.Vrai(suivi.AnnonceEnCours == null, "trop tôt");
            HorlogeTest.AvancerMinutes(2);
            suivi.Enregistrer(DisqueSature(), 0);
            Verifier.Egal("Ce n'est pas la mémoire : disque saturé (svchost).", suivi.AnnonceEnCours, "annonce");
            suivi.Enregistrer(DisqueSature(), 1);
            Verifier.Vrai(suivi.AnnonceEnCours == null, "mémoire en alerte : le disque en est la conséquence");
        }

        private static List<PointHistorique> AvecCause(int debut, int fin, string cause, string appli, int commit = 50)
        {
            List<PointHistorique> points = FabriqueRecits.Journee(new Dictionary<int, int>());
            foreach (PointHistorique p in points.Where(p => p.Quand >= FabriqueRecits.T0.AddMinutes(debut) && p.Quand < FabriqueRecits.T0.AddMinutes(fin)))
            {
                p.Cause = cause;
                p.AppliCause = appli;
                p.Commit = commit;
            }
            return points;
        }

        public static void Un_disque_sature_memoire_au_vert_se_raconte()
        {
            List<PointHistorique> points = AvecCause(20, 40, Diagnostic.DISQUE, "svchost");
            List<Episode> autres = Recits.EpisodesAutres(points, FabriqueRecits.SEUILS, FabriqueRecits.T0.AddHours(2));
            Verifier.Egal(1, autres.Count, "un épisode");
            Verifier.Egal("De 14 h 20 à 14 h 40 (20 min), la mémoire allait bien : le disque était saturé, surtout par svchost.",
                Recits.Raconter(autres[0], points, new List<LigneJournal>(), new List<GainHistorique>(), true, FabriqueRecits.T0.AddHours(2)), "récit");
        }

        public static void Une_cause_memoire_en_alerte_n_est_pas_un_episode_autre()
        {
            List<PointHistorique> points = AvecCause(20, 40, Diagnostic.DISQUE, "svchost", 90);
            Verifier.Egal(0, Recits.EpisodesAutres(points, FabriqueRecits.SEUILS, FabriqueRecits.T0.AddHours(2)).Count, "c'est la mémoire");
            Verifier.Egal(1, Recits.Episodes(points, FabriqueRecits.SEUILS, FabriqueRecits.T0.AddHours(2)).Count, "raconté comme mémoire");
            Verifier.Egal(0, Recits.EpisodesAutres(AvecCause(20, 21, Diagnostic.DISQUE, ""), FabriqueRecits.SEUILS,
                FabriqueRecits.T0.AddHours(2)).Count, "une minute : un à-coup");
        }

        public static void Les_colonnes_du_diagnostic_se_relisent_et_les_anciennes_lignes_aussi()
        {
            HorlogeTest.Remettre();
            File.WriteAllLines(Historique.Chemin, new[] {
                "M;2026-11-16T11:50:00;50;60;1;2;Chrome;3;20",
                "M;2026-11-16T11:51:00;50;60;1;2;Chrome;3;20;97;100;-1;disque;svchost" });
            List<PointHistorique> points;
            List<GainHistorique> gains;
            Historique.Lire(HorlogeTest.Depart.AddHours(-1), out points, out gains);
            Verifier.Egal(2, points.Count, "deux mesures");
            Verifier.Egal(-1, points[0].Disque, "ligne d'avant la 0.12.0 : inconnu");
            Verifier.Egal("", points[0].Cause, "pas de cause");
            Verifier.Egal(97, points[1].Disque, "disque");
            Verifier.Egal(-1, points[1].Carte, "carte inconnue");
            Verifier.Egal("svchost", points[1].AppliCause, "appli");
        }
    }
}
