// Récit des ralentissements (« Ce qui s'est passé », page Bilan), pendant de recits.py côté Mac.
//
// Un ralentissement est un passage à l'orange ou au rouge d'au moins 2 minutes ; deux alertes
// séparées de moins de 10 minutes n'en font qu'un. Chacun se raconte en deux ou trois phrases
// tirées de l'historique (une mesure par minute) et du journal : quand, jusqu'où, quelle appli
// pesait, ce que RamWatch ou l'utilisateur a fait. Logique pure, sans fenêtre : testable.
//
// Le niveau d'une mesure passée suit la règle de EtatMemoire (mémoire engagée ou RAM disponible,
// le pire des deux), appliquée aux seuils réglés par l'utilisateur.
//
// Depuis la 0.12.0 (cahier § 5.12), un ralentissement peut aussi venir d'ailleurs, mémoire au vert :
// disque saturé, processeur bridé ou saturé, carte graphique pleine. Ces minutes forment leurs
// propres épisodes (EpisodesAutres), racontés par « la mémoire allait bien : … ».

using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;

namespace RamWatch
{
    /// <summary>Une ligne de journal.txt découpée : « 2026-11-20 14:12:03  Fermé         Teams : 1,8 Go libérés ».</summary>
    internal sealed class LigneJournal
    {
        public DateTime Quand;
        public string Action, Appli, Detail;
    }

    internal sealed class Episode
    {
        public DateTime Debut;
        public DateTime Fin;               // début de la dernière minute en alerte
        public PointHistorique Pic;        // mesure où la mémoire engagée était la plus haute
        public int NiveauMax;              // 1 orange, 2 rouge
        public bool EnCours;
        public string Cause = "";          // vide : épisode de mémoire ; sinon Diagnostic.DISQUE, CARTE…
        public string AppliCause = "";

        public TimeSpan Duree { get { return Fin - Debut + Recits.INTERVALLE; } }
    }

    internal static class Recits
    {
        private static readonly TimeSpan DUREE_MIN = TimeSpan.FromMinutes(2);      // en dessous, un simple à-coup : rien à raconter
        private static readonly TimeSpan FUSION_MAX = TimeSpan.FromMinutes(10);   // deux alertes plus proches forment un seul épisode
        public static readonly TimeSpan INTERVALLE = TimeSpan.FromMinutes(1);      // une mesure couvre la minute qui la suit
        private static readonly TimeSpan EN_COURS_MAX = TimeSpan.FromMinutes(3);   // dernière mesure plus ancienne : RamWatch ne tournait plus
        private static readonly TimeSpan AVANT_EPISODE = TimeSpan.FromMinutes(10); // fenêtre où l'on cherche la taille de départ de l'appli
        private static readonly TimeSpan MARGE_JOURNAL = TimeSpan.FromMinutes(2);  // une fermeture juste avant l'alerte (anticipation) en fait partie
        private const long CROISSANCE_MIN = 500L * 1024 * 1024;                    // en dessous, « est passé de 2,0 à 2,3 Go » n'apprend rien
        private const int NB_NOMS_MAX = 3;

        // Actions du journal Windows qui rendent de la mémoire (Journal.Ecrire dans Arbitre, Panneau, PageApplis, Pilotes).
        private static readonly string[] ACTIONS_GAIN = { "Fermé", "Forcé", "Redémarré", "Libéré", "Dégonflé", "De côté", "Avant jeu" };
        // Une action précédée de l'une de ces lignes vient de RamWatch ; sinon, de l'utilisateur.
        private static readonly string[] DECISIONS_RAMWATCH = { "Fermeture", "Forcé", "Redémarrage", "Libéré", "Dégonflé", "Avant jeu" };

        // --- Lecture du journal --------------------------------------------------

        /// <summary>Découpe une ligne du journal ; null si elle ne suit pas le format de Journal.Ecrire.</summary>
        public static LigneJournal LireLigne(string ligne)
        {
            DateTime quand;
            if (ligne == null || ligne.Length < 21
                || !DateTime.TryParseExact(ligne.Substring(0, 19), "yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture, DateTimeStyles.None, out quand))
                return null;
            // Action sur 14 caractères à partir du 22e (PadRight(14) du journal), puis « Appli : détail ».
            string action = ligne.Substring(21, Math.Min(14, ligne.Length - 21)).Trim();
            string reste = ligne.Length > 35 ? ligne.Substring(35).Trim() : "";
            int coupure = reste.IndexOf(" : ", StringComparison.Ordinal);
            return new LigneJournal
            {
                Quand = quand, Action = action,
                Appli = (coupure < 0 ? reste : reste.Substring(0, coupure)).Trim(),
                Detail = coupure < 0 ? "" : reste.Substring(coupure + 3).Trim()
            };
        }

        // --- Épisodes ------------------------------------------------------------

        /// <summary>Niveau d'une mesure passée : le pire de la mémoire engagée et de la RAM disponible,
        /// avec les mêmes comparaisons que EtatMemoire (engagée : au moins le seuil, RAM libre : sous le seuil).</summary>
        public static int NiveauPoint(PointHistorique p, ValeursSeuils seuils)
        {
            int commit = p.Commit >= seuils.CommitRouge ? 2 : p.Commit >= seuils.CommitOrange ? 1 : 0;
            int ram = p.Disponible < seuils.RamRouge ? 2 : p.Disponible < seuils.RamOrange ? 1 : 0;
            return Math.Max(commit, ram);
        }

        /// <summary>Épisodes d'alerte, du plus ancien au plus récent. points : dans l'ordre chronologique.</summary>
        public static List<Episode> Episodes(List<PointHistorique> points, ValeursSeuils seuils, DateTime maintenant)
        {
            List<Episode> trouves = new List<Episode>();
            Episode courant = null;
            foreach (PointHistorique p in points)
            {
                int niveau = NiveauPoint(p, seuils);
                if (niveau == 0) continue;
                if (courant != null && p.Quand - courant.Fin <= FUSION_MAX)
                {
                    courant.Fin = p.Quand;
                    courant.NiveauMax = Math.Max(courant.NiveauMax, niveau);
                    if (p.Commit > courant.Pic.Commit) courant.Pic = p;
                    continue;
                }
                if (courant != null) trouves.Add(courant);
                courant = new Episode { Debut = p.Quand, Fin = p.Quand, Pic = p, NiveauMax = niveau };
            }
            if (courant != null) trouves.Add(courant);
            List<Episode> gardes = trouves.Where(e => e.Duree >= DUREE_MIN).ToList();
            // En cours : la dernière mesure de l'historique est en alerte et récente.
            if (gardes.Count > 0 && points.Count > 0 && gardes[gardes.Count - 1].Fin == points[points.Count - 1].Quand
                && maintenant - points[points.Count - 1].Quand <= EN_COURS_MAX)
                gardes[gardes.Count - 1].EnCours = true;
            return gardes;
        }

        /// <summary>Épisodes « ce n'est pas la mémoire » : minutes au vert dont l'historique note une cause,
        /// mêmes règles de durée et de fusion. La cause et l'appli retenues sont les plus fréquentes.</summary>
        public static List<Episode> EpisodesAutres(List<PointHistorique> points, ValeursSeuils seuils, DateTime maintenant)
        {
            List<Episode> trouves = new List<Episode>();
            List<PointHistorique> dedans = null;
            Episode courant = null;
            foreach (PointHistorique p in points)
            {
                if (NiveauPoint(p, seuils) > 0 || string.IsNullOrEmpty(p.Cause)) continue;
                if (courant != null && p.Quand - courant.Fin <= FUSION_MAX)
                {
                    courant.Fin = p.Quand;
                    dedans.Add(p);
                    continue;
                }
                if (courant != null) trouves.Add(Conclure(courant, dedans));
                courant = new Episode { Debut = p.Quand, Fin = p.Quand, Pic = p, NiveauMax = 1 };
                dedans = new List<PointHistorique> { p };
            }
            if (courant != null) trouves.Add(Conclure(courant, dedans));
            List<Episode> gardes = trouves.Where(e => e.Duree >= DUREE_MIN).ToList();
            if (gardes.Count > 0 && points.Count > 0 && gardes[gardes.Count - 1].Fin == points[points.Count - 1].Quand
                && maintenant - points[points.Count - 1].Quand <= EN_COURS_MAX)
                gardes[gardes.Count - 1].EnCours = true;
            return gardes;
        }

        private static Episode Conclure(Episode e, List<PointHistorique> dedans)
        {
            e.Cause = dedans.GroupBy(p => p.Cause).OrderByDescending(g => g.Count()).First().Key;
            e.AppliCause = dedans.Where(p => p.Cause == e.Cause && p.AppliCause.Length > 0).GroupBy(p => p.AppliCause)
                .OrderByDescending(g => g.Count()).Select(g => g.Key).FirstOrDefault() ?? "";
            return e;
        }

        // --- Récit ---------------------------------------------------------------

        /// <summary>Le récit complet d'un épisode, en deux à trois phrases.</summary>
        public static string Raconter(Episode e, List<PointHistorique> points, List<LigneJournal> lignes,
            List<GainHistorique> gains, bool modeAutoActuel, DateTime maintenant)
        {
            if (e.Cause.Length > 0) return Debut(e) + ", la mémoire allait bien : " + Diagnostic.Phrase(e.Cause, e.AppliCause, false) + ".";
            string[] morceaux = { PhraseMoment(e), PhraseAppli(e, points), PhraseActions(e, lignes, gains, modeAutoActuel, maintenant) };
            return string.Join(" ", morceaux.Where(m => m.Length > 0).ToArray());
        }

        private static string Heure(DateTime quand) { return quand.Hour + " h " + quand.Minute.ToString("00"); }

        private static string Debut(Episode e)
        {
            return e.EnCours
                ? "Depuis " + Heure(e.Debut) + " (" + Format.Duree(e.Duree) + ")"
                : "De " + Heure(e.Debut) + " à " + Heure(e.Fin + INTERVALLE) + " (" + Format.Duree(e.Duree) + ")";
        }

        private static string PhraseMoment(Episode e)
        {
            return Debut(e) + ", la mémoire engagée est montée jusqu'à " + e.Pic.Commit + " %.";
        }

        // L'appli la plus lourde au sommet, et sa croissance si elle était déjà là juste avant.
        private static string PhraseAppli(Episode e, List<PointHistorique> points)
        {
            string nom = e.Pic.PlusGrosse;
            if (string.IsNullOrEmpty(nom)) return "";
            long depart = e.Pic.PlusGrosseOctets;
            foreach (PointHistorique p in points)
                if (p.Quand >= e.Debut - AVANT_EPISODE && p.Quand <= e.Pic.Quand && p.PlusGrosse == nom)
                    depart = Math.Min(depart, p.PlusGrosseOctets);
            if (e.Pic.PlusGrosseOctets - depart >= CROISSANCE_MIN)
            {
                string sansUnite = Format.Go(depart);
                sansUnite = sansUnite.Substring(0, sansUnite.Length - " Go".Length);
                return nom + ", l'appli la plus lourde, est passé de " + sansUnite + " à " + Format.Go(e.Pic.PlusGrosseOctets) + ".";
            }
            return "L'appli la plus lourde était " + nom + " (" + Format.Go(e.Pic.PlusGrosseOctets) + ").";
        }

        private static bool Dans(Episode e, DateTime quand, DateTime maintenant)
        {
            DateTime fin = e.EnCours ? maintenant : e.Fin + INTERVALLE;
            return e.Debut - MARGE_JOURNAL <= quand && quand <= fin + INTERVALLE;
        }

        // Un verbe et les applis qu'il concerne, dans l'ordre d'apparition.
        private sealed class Groupe
        {
            public string Verbe;
            public List<string> Applis = new List<string>();
        }

        private static void Noter(List<Groupe> groupes, string verbe, string appli)
        {
            Groupe g = groupes.FirstOrDefault(x => x.Verbe == verbe);
            if (g == null) { g = new Groupe { Verbe = verbe }; groupes.Add(g); }
            if (!g.Applis.Contains(appli)) g.Applis.Add(appli);
        }

        // Ce qui a été fait pendant l'épisode, ou pourquoi rien ne l'a été.
        private static string PhraseActions(Episode e, List<LigneJournal> lignes, List<GainHistorique> gains,
            bool modeAutoActuel, DateTime maintenant)
        {
            List<LigneJournal> pendant = lignes.Where(li => Dans(e, li.Quand, maintenant)).ToList();
            List<Groupe> parRamwatch = new List<Groupe>(), aLaMain = new List<Groupe>();
            foreach (LigneJournal li in pendant)
            {
                string verbe = VerbeGain(li.Action);
                if (verbe == null) continue;
                Noter(DecideParRamwatch(li, pendant) ? parRamwatch : aLaMain, verbe, li.Appli);
            }
            // Seuls les gains durables comptent : le dégonflage est repris par l'appli, RamWatch ne le dit jamais « rendu ».
            long rendus = gains.Where(g => g.Durable && Dans(e, g.Quand, maintenant)).Sum(g => g.Octets);
            List<string> phrases = new List<string>();
            if (parRamwatch.Count > 0) phrases.Add("RamWatch a " + Verbes(parRamwatch));
            if (aLaMain.Count > 0) phrases.Add("vous avez " + Verbes(aLaMain));
            if (phrases.Count > 0)
            {
                string texte = string.Join(" et ", phrases.ToArray());
                texte = char.ToUpperInvariant(texte[0]) + texte.Substring(1);
                return rendus > 0 ? texte + " : " + Format.Go(rendus) + " rendus." : texte + ".";
            }

            string refus = Refus(pendant);
            if (refus.Length > 0) return refus;
            if (EtatAvant(lignes, e.Debut, "Partie", "jeu détecté", "terminée"))
                return "Rien n'a été fermé : une partie était en cours.";
            if (!ModeAutoPendant(lignes, e.Debut, modeAutoActuel))
                return "Rien n'a été fermé : le mode automatique était coupé.";
            if (e.EnCours) return "";
            return "Tout est rentré dans l'ordre sans intervention.";
        }

        private static string VerbeGain(string action)
        {
            if (Array.IndexOf(ACTIONS_GAIN, action) < 0) return null;
            switch (action)
            {
                case "Fermé": return "fermé";
                case "Forcé": return "fermé de force";
                case "Redémarré": return "redémarré";
                case "Libéré": return "allégé";
                case "De côté":
                case "Avant jeu": return "mis de côté"; // pas de ligne « Fermé » ensuite : l'appli du journal est un compte (« 4 applis »)
                default: return "dégonflé";
            }
        }

        // Une action vient de RamWatch si elle porte sa marque, ou si RamWatch l'a annoncée juste avant.
        // Les lignes « à la main » (panneau, page Applis) sont celles de l'utilisateur, y compris l'annonce
        // « Fermeture … à la main » qui précède le « Fermé » : sans cette exclusion, elle passerait pour RamWatch.
        private static bool DecideParRamwatch(LigneJournal li, List<LigneJournal> pendant)
        {
            if (li.Detail.Contains("à la main")) return false;
            // « Mettre de côté » cliqué dans le menu : c'est l'utilisateur, même si le détail ne le dit pas.
            if (li.Action == "De côté") return false;
            if (Array.IndexOf(DECISIONS_RAMWATCH, li.Action) >= 0) return true;
            return pendant.Any(a => !object.ReferenceEquals(a, li) && a.Appli == li.Appli
                && Array.IndexOf(DECISIONS_RAMWATCH, a.Action) >= 0 && !a.Detail.Contains("à la main") && a.Quand <= li.Quand);
        }

        // « fermé Teams et Mail puis redémarré Chrome » : un groupe par verbe, sans enchaîner les « et ».
        private static string Verbes(List<Groupe> groupes)
        {
            List<string> textes = groupes.Select(g => g.Verbe + " " + Liste(g.Applis)).ToList();
            if (textes.Count == 1) return textes[0];
            return string.Join(", ", textes.Take(textes.Count - 1).ToArray()) + " puis " + textes[textes.Count - 1];
        }

        private static string Refus(List<LigneJournal> pendant)
        {
            foreach (LigneJournal li in pendant)
            {
                if (li.Action == "Annulé") return "Vous avez annulé la fermeture de " + li.Appli + ".";
                if (li.Action == "Jamais") return "Vous avez gardé " + li.Appli + ", désormais jamais fermé.";
                if (li.Action == "Sans réponse") return "RamWatch a proposé de fermer " + li.Appli + ", sans réponse.";
            }
            return "";
        }

        // Vrai si la dernière ligne « action » avant ce moment commence par « oui » (et non par « non »).
        private static bool EtatAvant(List<LigneJournal> lignes, DateTime quand, string action, string oui, string non)
        {
            for (int i = lignes.Count - 1; i >= 0; i--)
            {
                LigneJournal li = lignes[i];
                if (li.Quand <= quand && li.Action == action
                    && (li.Detail.StartsWith(oui, StringComparison.Ordinal) || li.Detail.StartsWith(non, StringComparison.Ordinal)))
                    return li.Detail.StartsWith(oui, StringComparison.Ordinal);
            }
            return false;
        }

        // État du mode automatique à ce moment : la dernière bascule notée avant (Programme.DefinirModeAuto écrit
        // « Réglage  Mode automatique : activé / désactivé »), sinon l'état actuel.
        private static bool ModeAutoPendant(List<LigneJournal> lignes, DateTime quand, bool actuel)
        {
            for (int i = lignes.Count - 1; i >= 0; i--)
            {
                LigneJournal li = lignes[i];
                if (li.Quand <= quand && li.Action == "Réglage" && li.Appli == "Mode automatique")
                    return li.Detail.StartsWith("activé", StringComparison.Ordinal);
            }
            return actuel;
        }

        private static string Liste(List<string> noms)
        {
            if (noms.Count == 1) return noms[0];
            List<string> tete = noms.Take(NB_NOMS_MAX).ToList();
            int reste = noms.Count - tete.Count;
            if (reste > 0) return string.Join(", ", tete.ToArray()) + " et " + reste + (reste > 1 ? " autres" : " autre");
            return string.Join(", ", tete.Take(tete.Count - 1).ToArray()) + " et " + tete[tete.Count - 1];
        }
    }
}
