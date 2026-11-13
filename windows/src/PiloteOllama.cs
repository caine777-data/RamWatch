// Pilote d'Ollama (modèles de langage en local, API HTTP sur le port 11434).
//
// Ollama garde chaque modèle chargé le temps de son « keep_alive » (5 min par défaut, souvent
// réglé à plusieurs heures ou à l'infini pour éviter le rechargement). Une demande de génération
// vide avec keep_alive à 0 décharge le modèle tout de suite : c'est le mécanisme documenté par
// Ollama (FAQ « How do I unload a model ») ; GET /api/ps liste les modèles chargés.
// Ollama n'a pas de file d'attente consultable : son activité se lit au processeur de ses processus.

using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Web.Script.Serialization;

namespace RamWatch
{
    internal sealed class PiloteOllama : IPilote
    {
        private const int PORT = 11434;
        private const int INTERVALLE_PRESENT_S = 15;
        private const int INTERVALLE_ABSENT_S = 60;
        // Le serveur (« ollama ») et, selon la version, ses moteurs (« ollama_llama_server »).
        private static readonly string[] NomsProcessus = { "ollama", "ollama_llama_server" };
        private const double ACTIVITE_RECENTE_MIN = 1;

        private volatile bool _present, _interrogationEnCours;
        private volatile string[] _modeles = new string[0]; // modèles chargés, écrit par le pool
        private DateTime _prochaineInterrogation = DateTime.MinValue;
        private DateTime _derniereActivite = DateTime.Now;
        private bool _occupe;

        public string Nom { get { return "Ollama"; } }
        public string Explication { get { return "modèles déchargés après " + Seuils.InactiviteMin + " min sans requête"; } }
        public string ProtectionSiOccupe { get { return "Ollama répond à une requête"; } }
        public bool UneLiberationParRepos { get { return true; } }
        public long TailleMinOctets { get { return Seuils.TAILLE_MIN_FERMETURE_OCTETS; } }
        public bool EstOccupe { get { return _occupe; } }
        public bool PeutLiberer { get { return _present && _modeles.Length > 0; } }
        public DateTime DerniereActivite { get { return _derniereActivite; } }

        public bool EstConcerne(GroupeProcessus g)
        {
            return _present && NomsProcessus.Contains(g.Nom, StringComparer.OrdinalIgnoreCase);
        }

        public long OctetsGeres(List<GroupeProcessus> groupes)
        {
            return groupes.Where(EstConcerne).Sum(g => g.PriveeOctets);
        }

        public void Actualiser(List<GroupeProcessus> groupes, bool groupesFrais)
        {
            // Occupé = ses processus ont travaillé dans la dernière minute (même règle que le reste de RamWatch).
            if (groupesFrais)
            {
                _occupe = groupes.Any(g => EstConcerne(g) && g.Inactivite.TotalMinutes < ACTIVITE_RECENTE_MIN);
                if (_occupe) _derniereActivite = DateTime.Now;
            }
            if (_interrogationEnCours || DateTime.Now < _prochaineInterrogation) return;
            _prochaineInterrogation = DateTime.Now.AddSeconds(_present ? INTERVALLE_PRESENT_S : INTERVALLE_ABSENT_S);
            _interrogationEnCours = true;
            ThreadPool.QueueUserWorkItem(delegate { Interroger(); });
        }

        public void Liberer(List<GroupeProcessus> groupes)
        {
            string[] modeles = _modeles;
            ThreadPool.QueueUserWorkItem(delegate
            {
                JavaScriptSerializer json = new JavaScriptSerializer();
                foreach (string modele in modeles)
                {
                    string corps = json.Serialize(new Dictionary<string, object> { { "model", modele }, { "keep_alive", 0 } });
                    ClientLocal.Requete(PORT, "POST", "/api/generate", corps);
                }
            });
        }

        private void Interroger()
        {
            try
            {
                string reponse = ClientLocal.Requete(PORT, "GET", "/api/ps", null);
                _present = reponse != null;
                _modeles = reponse == null ? new string[0] : ModelesCharges(reponse);
            }
            finally { _interrogationEnCours = false; }
        }

        // Réponse de /api/ps : {"models": [{"name": "llama3.2:latest", "size": ..., ...}]}.
        private static string[] ModelesCharges(string json)
        {
            try
            {
                Dictionary<string, object> ps = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(json);
                object valeur;
                IEnumerable liste = ps.TryGetValue("models", out valeur) ? valeur as IEnumerable : null;
                if (liste == null) return new string[0];
                return liste.OfType<Dictionary<string, object>>()
                    .Select(m => { object nom; return m.TryGetValue("name", out nom) ? nom as string : null; })
                    .Where(n => !string.IsNullOrEmpty(n)).ToArray();
            }
            catch (ArgumentException) { return new string[0]; }
            catch (InvalidOperationException) { return new string[0]; }
        }
    }
}
