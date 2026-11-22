// « Mettre de côté » et « Reprendre » (cahier § 5.11), pendant de mac/ramwatch/decote.py.
//
// Mettre de côté ferme d'un coup les applis de la liste « applis à mettre de côté »
// (Reglages.AvantDeJouer : une seule liste, déjà consentie, sert au bouton et au mode jeu) ;
// Reprendre rouvre celles qui ont été fermées. Le mode jeu s'en sert aussi : il met de côté
// au début d'une partie et reprend à la fin, sauf si l'utilisateur avait lui-même mis de côté
// (il garde alors la main sur la reprise).
//
// Les applis de côté sont écrites dans de-cote.json : on peut reprendre après avoir quitté
// RamWatch ou redémarré le PC. Windows ne restaure pas les documents : si l'appli avait un
// unique fichier ouvert (double-clic), on le garde et on le rouvre avec elle.
//
// Fermer, relancer, analyser les protections et lire la ligne de commande sont injectés :
// les tests n'approchent ni de vrais processus ni de vraies applis.

using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Web.Script.Serialization;

namespace RamWatch
{
    /// <summary>Une appli mise de côté ; sérialisée telle quelle (mêmes champs que sur Mac).</summary>
    internal sealed class AppliDeCote
    {
        public string Nom { get; set; }
        public string Libelle { get; set; }
        public string Chemin { get; set; }      // exe à rouvrir
        public long Octets { get; set; }
        public string Arguments { get; set; }   // l'unique document qu'elle avait ouvert, ou vide

        public AppliDeCote() { Arguments = ""; }
    }

    /// <summary>Contenu de de-cote.json.</summary>
    internal sealed class DonneesDeCote
    {
        public string Origine { get; set; }
        public List<AppliDeCote> Applis { get; set; }
    }

    internal sealed class MiseDeCote
    {
        public const string FICHIER = "de-cote.json";
        public const string A_LA_MAIN = "main";   // qui a mis de côté : l'utilisateur...
        public const string AVANT_JEU = "jeu";    // ... ou le mode jeu

        private readonly Reglages _reglages;
        private readonly Action<List<GroupeProcessus>> _analyser;
        private readonly Func<GroupeProcessus, bool> _fermer;
        private readonly Func<string, string, string> _relancer;   // (exe, arguments) → null si lancée, sinon le message d'échec
        private readonly Func<int, string> _ligneDeCommande;
        private readonly List<AppliDeCote> _applis = new List<AppliDeCote>();
        private string _origine = A_LA_MAIN;

        public MiseDeCote(Reglages reglages, Action<List<GroupeProcessus>> analyser, Func<GroupeProcessus, bool> fermer,
            Func<string, string, string> relancer, Func<int, string> ligneDeCommande)
        {
            _reglages = reglages;
            _analyser = analyser;
            _fermer = fermer;
            _relancer = relancer;
            _ligneDeCommande = ligneDeCommande;
            Charger();
        }

        /// <summary>La version réelle : vraies protections, vraies fenêtres, vrais processus.</summary>
        public MiseDeCote(Reglages reglages)
            : this(reglages, delegate(List<GroupeProcessus> groupes) { Protections.Analyser(groupes, reglages); },
                  delegate(GroupeProcessus g) { return Actions.DemanderFermeture(g) > 0; }, Lancer, PiloteDemons.LireLigneDeCommande)
        {
        }

        // --- État ---------------------------------------------------------------------

        public List<AppliDeCote> Applis { get { return new List<AppliDeCote>(_applis); } }

        public string Origine { get { return _origine; } }

        /// <summary>« 4 applis », « 1 appli » : le compte du menu, des notifications et du journal.</summary>
        public static string Compte(int n) { return n + (n > 1 ? " applis" : " appli"); }

        /// <summary>Applis ouvertes de la liste que « Mettre de côté » fermerait (compte affiché dans le menu).
        /// Analyser coûte environ 150 ms : à n'appeler qu'à l'ouverture du menu, pas à chaque relevé.</summary>
        public List<GroupeProcessus> Candidates(List<GroupeProcessus> groupes)
        {
            _analyser(groupes);
            return groupes.Where(g => _reglages.EstAvantDeJouer(g.Nom) && !Protections.EstLanceur(g)
                && g.Protection == null && g.AUneFenetre && !string.IsNullOrEmpty(g.Chemin)).ToList();
        }

        // --- Actions ------------------------------------------------------------------

        /// <summary>Ferme poliment les applis de la liste, retient celles qu'on saura rouvrir. Renvoie leurs noms.</summary>
        public List<string> MettreDeCote(List<GroupeProcessus> groupes, string origine)
        {
            List<string> fermees = new List<string>();
            if (_reglages.AvantDeJouer.Count == 0) return fermees;

            _analyser(groupes); // son, document non enregistré, premier plan
            bool etaitVide = _applis.Count == 0;
            long total = 0;
            foreach (GroupeProcessus g in groupes.Where(g => _reglages.EstAvantDeJouer(g.Nom)))
            {
                if (Protections.EstLanceur(g)) continue;
                if (g.Protection != null)
                {
                    Journal.Ecrire("Gardé", g.Libelle, "mise de côté : protégé (" + g.Protection + ")");
                    continue;
                }
                // Lue avant la fermeture : une fois l'appli quittée, Windows ne livre plus sa ligne de commande.
                string arguments = ArgumentsDuGroupe(g);
                if (!_fermer(g))
                {
                    Journal.Ecrire("Non fermé", g.Libelle, "mise de côté : aucune fenêtre à fermer");
                    continue;
                }
                fermees.Add(g.Libelle);
                total += g.PriveeOctets;
                if (!string.IsNullOrEmpty(g.Chemin) && !_applis.Any(a => string.Equals(a.Nom, g.Nom, StringComparison.OrdinalIgnoreCase)))
                    _applis.Add(new AppliDeCote { Nom = g.Nom, Libelle = g.Libelle, Chemin = g.Chemin, Octets = g.PriveeOctets, Arguments = arguments });
            }
            if (fermees.Count == 0) return fermees;

            // Une mise de côté à la main garde la main sur la reprise, même si une partie suit.
            if (etaitVide || origine == A_LA_MAIN) _origine = origine;
            Enregistrer();
            // Une ligne pour toutes les fermetures demandées, comme pour le dégonflage.
            Journal.Ecrire(origine == AVANT_JEU ? "Avant jeu" : "De côté", Compte(fermees.Count),
                Format.Go(total) + ", fermeture demandée : " + Format.Enumeration(fermees, 3));
            return fermees;
        }

        /// <summary>Rouvre les applis de côté qui ne l'ont pas déjà été, puis oublie la liste. Renvoie leurs noms.</summary>
        public List<string> Reprendre(List<GroupeProcessus> groupes, string motif)
        {
            HashSet<string> ouvertes = new HashSet<string>(groupes.Select(g => g.Nom), StringComparer.OrdinalIgnoreCase);
            List<string> relancees = new List<string>();
            foreach (AppliDeCote a in _applis)
            {
                // Déjà rouverte par l'utilisateur entre-temps : on ne la double pas.
                if (ouvertes.Contains(a.Nom)) continue;
                string echec = _relancer(a.Chemin, a.Arguments ?? "");
                if (echec == null)
                {
                    relancees.Add(a.Libelle);
                    Journal.Ecrire("Relancé", a.Libelle, motif);
                }
                // Applis du Microsoft Store : leur exe ne se lance pas directement.
                else Journal.Ecrire("Non relancé", a.Libelle, echec);
            }
            _applis.Clear();
            _origine = A_LA_MAIN;
            Enregistrer();
            return relancees;
        }

        private static string Lancer(string chemin, string arguments)
        {
            try
            {
                using (Process.Start(new ProcessStartInfo(chemin, arguments) { UseShellExecute = true })) { }
                return null;
            }
            catch (Win32Exception ex) { return ex.Message; }
        }

        // --- Documents ouverts --------------------------------------------------------

        // Le premier processus du groupe dont la ligne de commande désigne un document.
        private string ArgumentsDuGroupe(GroupeProcessus g)
        {
            foreach (int pid in g.Ids)
            {
                string document = DocumentUnique(_ligneDeCommande(pid), File.Exists);
                if (document.Length > 0) return document;
            }
            return "";
        }

        /// <summary>Ce qui suit l'exécutable dans une ligne de commande, entre guillemets, SEULEMENT si cela désigne
        /// un unique fichier existant (document ouvert par double-clic) ; sinon une chaîne vide.
        /// Les options (--type=renderer, --flag...) sont internes à l'appli : les rejouer la lancerait de travers.</summary>
        public static string DocumentUnique(string ligneDeCommande, Func<string, bool> fichierExiste)
        {
            if (string.IsNullOrWhiteSpace(ligneDeCommande)) return "";
            string reste = ligneDeCommande.TrimStart();
            // L'exe est entre guillemets quand son chemin a des espaces, nu sinon.
            int finExe = reste[0] == '"' ? reste.IndexOf('"', 1) : reste.IndexOfAny(new[] { ' ', '\t' });
            if (finExe < 0) return "";
            reste = reste.Substring(reste[0] == '"' ? finExe + 1 : finExe).Trim();
            if (reste.Length == 0) return "";

            string chemin = reste;
            if (reste[0] == '"')
            {
                if (reste.Length < 2 || reste[reste.Length - 1] != '"') return "";
                chemin = reste.Substring(1, reste.Length - 2);
                if (chemin.IndexOf('"') >= 0) return ""; // plusieurs arguments entre guillemets
            }
            if (chemin.Length == 0 || !fichierExiste(chemin)) return "";
            // Toujours entre guillemets : le chemin d'un document sans guillemets d'origine peut avoir des espaces.
            return "\"" + chemin + "\"";
        }

        // --- Fichier ------------------------------------------------------------------

        private static string CheminFichier { get { return Path.Combine(Reglages.Dossier, FICHIER); } }

        private void Charger()
        {
            try
            {
                if (!File.Exists(CheminFichier)) return;
                DonneesDeCote lues = new JavaScriptSerializer().Deserialize<DonneesDeCote>(File.ReadAllText(CheminFichier, Encoding.UTF8));
                if (lues == null) return;
                if (lues.Applis != null) _applis.AddRange(lues.Applis);
                _origine = lues.Origine == AVANT_JEU ? AVANT_JEU : A_LA_MAIN;
            }
            catch (ArgumentException ex) { Oublier(ex); }
            catch (InvalidOperationException ex) { Oublier(ex); }
            catch (IOException ex) { Oublier(ex); }
            catch (UnauthorizedAccessException ex) { Oublier(ex); }
        }

        // Fichier abîmé : on repart à vide plutôt que de bloquer RamWatch, et on le dit.
        private void Oublier(Exception ex)
        {
            _applis.Clear();
            _origine = A_LA_MAIN;
            Journal.Ecrire("Échec", "Mise de côté", FICHIER + " illisible (" + ex.GetType().Name + "), liste oubliée");
        }

        private void Enregistrer()
        {
            try
            {
                if (_applis.Count == 0)
                {
                    File.Delete(CheminFichier);
                    return;
                }
                Directory.CreateDirectory(Reglages.Dossier);
                string json = new JavaScriptSerializer().Serialize(new DonneesDeCote { Origine = _origine, Applis = _applis });
                // Fichier temporaire puis remplacement : une coupure en pleine écriture ne laisse pas un fichier tronqué.
                string temporaire = CheminFichier + ".tmp";
                File.WriteAllText(temporaire, json, new UTF8Encoding(false));
                if (File.Exists(CheminFichier)) File.Replace(temporaire, CheminFichier, null);
                else File.Move(temporaire, CheminFichier);
            }
            catch (IOException ex) { Journal.Ecrire("Échec", "Mise de côté", FICHIER + " non écrit (" + ex.GetType().Name + ")"); }
            catch (UnauthorizedAccessException ex) { Journal.Ecrire("Échec", "Mise de côté", FICHIER + " non écrit (" + ex.GetType().Name + ")"); }
        }
    }
}
