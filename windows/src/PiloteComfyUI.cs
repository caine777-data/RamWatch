// Pilote de ComfyUI (génération d'images en local, API HTTP sur la machine).
//
// ComfyUI garde ses modèles en mémoire entre deux générations : 25 Go mesurés le 2026-11-12
// sur le PC de Cédric, file d'attente vide. Son API sait les décharger (POST /free) : c'est la
// seule façon de rendre cette mémoire sans fermer l'appli, et la prochaine génération les
// recharge en quelques secondes. Dégonfler le processus, au contraire, enverrait 25 Go de
// modèles dans le fichier d'échange.
//
// Les appels HTTP partent sur le pool de threads : un ComfyUI figé ne doit jamais bloquer
// l'icône. L'Arbitre ne lit que le dernier état connu (EstPresent, EstOccupe, DerniereActivite).

using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

namespace RamWatch
{
    internal sealed class PiloteComfyUI
    {
        // ComfyUI portable écoute sur 8188, ComfyUI Desktop sur 8000.
        private static readonly int[] Ports = { 8188, 8000 };
        private const int DELAI_REPONSE_MS = 1500;     // en local, une réponse arrive en quelques ms
        private const int INTERVALLE_PRESENT_S = 15;   // assez fin pour voir une génération démarrer
        private const int INTERVALLE_ABSENT_S = 60;    // absent : une connexion refusée par minute suffit

        private volatile bool _present, _occupe, _interrogationEnCours;
        private volatile int _port = Ports[0];
        private long _derniereActiviteTicks = DateTime.Now.Ticks; // écrit par le pool, lu par l'icône
        private DateTime _prochaineInterrogation = DateTime.MinValue; // fil de l'icône seulement

        public bool EstPresent { get { return _present; } }

        /// <summary>Une génération tourne ou attend dans la file.</summary>
        public bool EstOccupe { get { return _occupe; } }

        /// <summary>Dernière fois qu'une génération a été vue (ou que ComfyUI est apparu).</summary>
        public DateTime DerniereActivite { get { return new DateTime(Interlocked.Read(ref _derniereActiviteTicks)); } }

        /// <summary>Lance une interrogation en arrière-plan si c'est l'heure. Appelé à chaque relevé.</summary>
        public void Actualiser()
        {
            if (_interrogationEnCours || DateTime.Now < _prochaineInterrogation) return;
            _prochaineInterrogation = DateTime.Now.AddSeconds(_present ? INTERVALLE_PRESENT_S : INTERVALLE_ABSENT_S);
            _interrogationEnCours = true;
            ThreadPool.QueueUserWorkItem(delegate { Interroger(); });
        }

        /// <summary>Demande à ComfyUI de décharger ses modèles et de vider son cache de résultats.
        /// Sans attente : la mémoire rendue se mesure au relevé suivant.</summary>
        public void Liberer()
        {
            int port = _port;
            ThreadPool.QueueUserWorkItem(delegate
            {
                Requete(port, "POST", "/free", "{\"unload_models\":true,\"free_memory\":true}");
            });
        }

        private void Interroger()
        {
            try
            {
                foreach (int port in Ports)
                {
                    string reponse = Requete(port, "GET", "/queue", null);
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

        // Renvoie le corps de la réponse, ou null si ComfyUI ne répond pas (absent, port pris par autre chose).
        private static string Requete(int port, string methode, string chemin, string corps)
        {
            try
            {
                HttpWebRequest requete = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + port + chemin);
                requete.Method = methode;
                requete.Timeout = DELAI_REPONSE_MS;
                requete.ReadWriteTimeout = DELAI_REPONSE_MS;
                // Sans cela, .NET cherche d'abord le proxy du système : plusieurs secondes perdues pour un appel local.
                requete.Proxy = null;
                if (corps != null)
                {
                    byte[] octets = Encoding.UTF8.GetBytes(corps);
                    requete.ContentType = "application/json";
                    requete.ContentLength = octets.Length;
                    using (Stream flux = requete.GetRequestStream()) flux.Write(octets, 0, octets.Length);
                }
                using (HttpWebResponse reponse = (HttpWebResponse)requete.GetResponse())
                using (StreamReader lecteur = new StreamReader(reponse.GetResponseStream(), Encoding.UTF8))
                    return lecteur.ReadToEnd();
            }
            catch (WebException) { return null; }
            catch (IOException) { return null; }
        }
    }
}
