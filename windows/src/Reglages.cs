// Réglages persistants : mode automatique et listes « jamais » / « sacrifiable ».
// Stockés en JSON dans %APPDATA%\RamWatch\reglages.json.
// Les noms de processus sont comparés sans tenir compte de la casse (msedge = MSEdge).

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Web.Script.Serialization;

namespace RamWatch
{
    internal sealed class Reglages
    {
        // RAMWATCH_DOSSIER sert aux tests : ils écrivent dans un dossier temporaire, jamais dans
        // le journal, l'historique ou les réglages réels de l'utilisateur.
        public static readonly string Dossier = Environment.GetEnvironmentVariable("RAMWATCH_DOSSIER") ?? Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "RamWatch");
        private static readonly string Chemin = Path.Combine(Dossier, "reglages.json");

        // Désactivé à la première installation : l'utilisateur l'active quand il a confiance.
        public bool ModeAuto { get; set; }
        public List<string> Jamais { get; set; }
        public List<string> Sacrifiables { get; set; }
        // Applis fermées au lancement d'un jeu, puis relancées à la fin de la partie.
        public List<string> AvantDeJouer { get; set; }
        // Apprentissage : fermetures faites à la main, et propositions déjà refusées.
        public Dictionary<string, int> FermeturesManuelles { get; set; }
        public List<string> PropositionsRefusees { get; set; }
        // Chemin de l'exe dont l'icône a déjà été épinglée près de l'horloge. On n'épingle
        // qu'une fois par emplacement : si l'utilisateur la range ensuite, son choix est respecté.
        public string IconeEpingleePour { get; set; }
        public ValeursSeuils Seuils { get; set; }
        // Mode efficacité des applis inactives pendant un jeu ou une tâche lourde (Efficacite.cs).
        // Actif par défaut : il ne joue qu'en mode automatique, que l'utilisateur a déjà choisi d'activer.
        // Un fichier d'avant la 0.9.0 n'a pas ce champ : la valeur du constructeur reste.
        public bool ModeEfficacite { get; set; }

        // Au début d'une partie, demander à ComfyUI et Ollama de rendre la mémoire de la carte graphique
        // qu'ils tiennent sans calculer (0.12.0, cahier § 5.12). Actif par défaut, comme le mode efficacité.
        public bool LibererCartePourJouer { get; set; }

        // « Automatique » (suit Windows), « Clair » ou « Sombre » (0.9.1) ; voir Charte.Appliquer.
        public string Theme { get; set; }

        public Reglages()
        {
            ModeEfficacite = true;
            LibererCartePourJouer = true;
            Theme = Charte.THEME_AUTO;
            Seuils = new ValeursSeuils();
            Jamais = new List<string>();
            Sacrifiables = new List<string>();
            AvantDeJouer = new List<string>();
            FermeturesManuelles = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            PropositionsRefusees = new List<string>();
        }

        // Un fichier d'une version antérieure n'a pas les listes récentes : on les crée vides.
        private void CompleterListes()
        {
            if (Jamais == null) Jamais = new List<string>();
            if (Sacrifiables == null) Sacrifiables = new List<string>();
            if (AvantDeJouer == null) AvantDeJouer = new List<string>();
            if (PropositionsRefusees == null) PropositionsRefusees = new List<string>();
            if (Seuils == null) Seuils = new ValeursSeuils();
            Seuils.Corriger(); // un fichier modifié à la main ne doit pas casser l'ordre des seuils
            FermeturesManuelles = FermeturesManuelles == null
                ? new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase)
                : new Dictionary<string, int>(FermeturesManuelles, StringComparer.OrdinalIgnoreCase);
        }

        /// <summary>Charge les réglages. Un fichier illisible est mis de côté
        /// (reglages.illisible.json) et remplacé par les valeurs par défaut.</summary>
        public static Reglages Charger()
        {
            if (!File.Exists(Chemin)) return new Reglages();
            try
            {
                Reglages r = new JavaScriptSerializer().Deserialize<Reglages>(File.ReadAllText(Chemin, Encoding.UTF8));
                r.CompleterListes();
                return r;
            }
            catch (ArgumentException)
            {
                File.Copy(Chemin, Path.Combine(Dossier, "reglages.illisible.json"), true);
                return new Reglages();
            }
            catch (InvalidOperationException)
            {
                File.Copy(Chemin, Path.Combine(Dossier, "reglages.illisible.json"), true);
                return new Reglages();
            }
        }

        public void Enregistrer()
        {
            Directory.CreateDirectory(Dossier);
            // Écriture dans un fichier temporaire puis remplacement : une coupure
            // pendant l'écriture ne laisse jamais un réglage à moitié écrit.
            string temporaire = Chemin + ".tmp";
            File.WriteAllText(temporaire, new JavaScriptSerializer().Serialize(this), new UTF8Encoding(false));
            if (File.Exists(Chemin)) File.Replace(temporaire, Chemin, null);
            else File.Move(temporaire, Chemin);
        }

        public bool EstJamais(string nom) { return Contient(Jamais, nom); }

        public bool EstSacrifiable(string nom) { return Contient(Sacrifiables, nom); }

        // Une appli ne peut être dans les deux listes : la dernière décision l'emporte.
        public void AjouterJamais(string nom)
        {
            Sacrifiables.RemoveAll(n => Egal(n, nom));
            if (!EstJamais(nom)) Jamais.Add(nom);
            Enregistrer();
        }

        public void AjouterSacrifiable(string nom)
        {
            Jamais.RemoveAll(n => Egal(n, nom));
            if (!EstSacrifiable(nom)) Sacrifiables.Add(nom);
            Enregistrer();
        }

        public bool EstAvantDeJouer(string nom) { return Contient(AvantDeJouer, nom); }

        public void Retirer(List<string> liste, string nom)
        {
            liste.RemoveAll(n => Egal(n, nom));
            Enregistrer();
        }

        public void Ajouter(List<string> liste, string nom)
        {
            // Les listes « jamais » et « sacrifiable » s'excluent : on passe par leurs méthodes dédiées.
            if (liste == Jamais) { AjouterJamais(nom); return; }
            if (liste == Sacrifiables) { AjouterSacrifiable(nom); return; }
            if (!Contient(liste, nom)) liste.Add(nom);
            Enregistrer();
        }

        public void BasculerAvantDeJouer(string nom)
        {
            if (EstAvantDeJouer(nom)) AvantDeJouer.RemoveAll(n => Egal(n, nom));
            else AvantDeJouer.Add(nom);
            Enregistrer();
        }

        /// <summary>Compte une fermeture faite à la main et renvoie le total pour cette appli.</summary>
        public int CompterFermetureManuelle(string nom)
        {
            int total;
            FermeturesManuelles.TryGetValue(nom, out total);
            FermeturesManuelles[nom] = ++total;
            Enregistrer();
            return total;
        }

        public bool PropositionRefusee(string nom) { return Contient(PropositionsRefusees, nom); }

        public void RefuserProposition(string nom)
        {
            if (!PropositionRefusee(nom)) PropositionsRefusees.Add(nom);
            Enregistrer();
        }

        private static bool Contient(List<string> liste, string nom) { return liste.Any(n => Egal(n, nom)); }

        private static bool Egal(string a, string b) { return string.Equals(a, b, StringComparison.OrdinalIgnoreCase); }
    }
}
