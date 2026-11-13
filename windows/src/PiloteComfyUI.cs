// Pilote de ComfyUI (génération d'images en local, API HTTP sur la machine).
//
// ComfyUI garde ses modèles en mémoire entre deux générations : 25 Go mesurés le 2026-11-12
// sur le PC de Cédric, file d'attente vide. Son API sait les décharger (POST /free), et la
// prochaine génération les recharge en quelques secondes. Dégonfler le processus, au
// contraire, enverrait 25 Go de modèles dans le fichier d'échange.
// L'activité se lit dans sa file d'attente (GET /queue), interrogée sur le pool de threads :
// un ComfyUI figé ne doit jamais bloquer l'icône.

using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Web.Script.Serialization;

namespace RamWatch
{
    internal sealed class PiloteComfyUI : IPilote
    {
        // ComfyUI portable écoute sur 8188, ComfyUI Desktop sur 8000.
        private static readonly int[] Ports = { 8188, 8000 };
        // ComfyUI portable tourne dans le python.exe qu'il embarque : son groupe porte ce nom.
        private const string NOM_PROCESSUS = "python";
        private const int INTERVALLE_PRESENT_S = 15;   // assez fin pour voir une génération démarrer
        private const int INTERVALLE_ABSENT_S = 60;    // absent : une connexion refusée par minute suffit

        private volatile bool _present, _occupe, _interrogationEnCours;
        private volatile int _port = Ports[0];
        private long _derniereActiviteTicks = DateTime.Now.Ticks; // écrit par le pool, lu par l'icône
        private DateTime _prochaineInterrogation = DateTime.MinValue; // fil de l'icône seulement

        public string Nom { get { return "ComfyUI"; } }
        public string Explication { get { return "modèles déchargés après " + Seuils.InactiviteMin + " min sans génération"; } }
        public string ProtectionSiOccupe { get { return "ComfyUI génère des images"; } }
        public bool UneLiberationParRepos { get { return true; } }
        public long TailleMinOctets { get { return Seuils.TAILLE_MIN_FERMETURE_OCTETS; } }

        public bool EstPresent { get { return _present; } }
        public bool EstOccupe { get { return _occupe; } }
        // Présent et processeur calme : une génération lancée hors de la file (rare) se voit aussi.
        public bool PeutLiberer { get { return _present && _auCalme; } }
        private bool _auCalme;

        /// <summary>Dernière génération vue, ou apparition de ComfyUI.</summary>
        public DateTime DerniereActivite { get { return new DateTime(Interlocked.Read(ref _derniereActiviteTicks)); } }

        public bool EstConcerne(GroupeProcessus g)
        {
            return _present && string.Equals(g.Nom, NOM_PROCESSUS, StringComparison.OrdinalIgnoreCase);
        }

        public long OctetsGeres(List<GroupeProcessus> groupes)
        {
            return groupes.Where(EstConcerne).Sum(g => g.PriveeOctets);
        }

        public void Actualiser(List<GroupeProcessus> groupes, bool groupesFrais)
        {
            if (groupesFrais) _auCalme = groupes.Where(EstConcerne).All(g => g.Inactivite.TotalMinutes >= Seuils.InactiviteMin);
            if (_interrogationEnCours || DateTime.Now < _prochaineInterrogation) return;
            _prochaineInterrogation = DateTime.Now.AddSeconds(_present ? INTERVALLE_PRESENT_S : INTERVALLE_ABSENT_S);
            _interrogationEnCours = true;
            ThreadPool.QueueUserWorkItem(delegate { Interroger(); });
        }

        /// <summary>Décharge les modèles et vide le cache de résultats. Sans attente :
        /// la mémoire rendue se mesure au relevé suivant.</summary>
        public void Liberer(List<GroupeProcessus> groupes)
        {
            int port = _port;
            ThreadPool.QueueUserWorkItem(delegate
            {
                ClientLocal.Requete(port, "POST", "/free", "{\"unload_models\":true,\"free_memory\":true}");
            });
        }

        private void Interroger()
        {
            try
            {
                foreach (int port in Ports)
                {
                    string reponse = ClientLocal.Requete(port, "GET", "/queue", null);
                    if (reponse == null) continue;

                    bool occupe = FileNonVide(reponse);
                    // ComfyUI qui apparaît : on ignore ce qu'il a fait avant, l'inactivité part de maintenant.
                    if (occupe || !_present) Interlocked.Exchange(ref _derniereActiviteTicks, DateTime.Now.Ticks);
                    _port = port;
                    _occupe = occupe;
                    _present = true;
                    return;
                }
                _present = false;
                _occupe = false;
            }
            finally { _interrogationEnCours = false; }
        }

        // Réponse de /queue : {"queue_running": [...], "queue_pending": [...]}.
        private static bool FileNonVide(string json)
        {
            try
            {
                Dictionary<string, object> file = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(json);
                return Compter(file, "queue_running") + Compter(file, "queue_pending") > 0;
            }
            catch (ArgumentException) { return false; }      // réponse inattendue : on ne conclut rien
            catch (InvalidOperationException) { return false; }
        }

        private static int Compter(Dictionary<string, object> file, string cle)
        {
            object valeur;
            ICollection liste = file.TryGetValue(cle, out valeur) ? valeur as ICollection : null;
            return liste == null ? 0 : liste.Count;
        }
    }
}
