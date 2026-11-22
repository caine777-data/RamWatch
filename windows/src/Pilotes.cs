// Applis pilotées (cahier § 5.7) : certaines applis gardent en mémoire des données qu'elles
// savent rendre sans être fermées (modèles d'IA chargés, démons de compilation au repos).
// RamWatch passe par leur propre mécanisme plutôt que de les dégonfler ou de les fermer :
// c'est ce qui le distingue des « nettoyeurs de RAM », dont le gain disparaît en une minute.
//
// Contenu : l'interface IPilote, le client HTTP local partagé, et GestionPilotes, qui applique
// à tous les pilotes la même règle (au repos depuis le délai d'inactivité, mémoire tendue,
// une libération par période de repos) et note au journal le gain réellement mesuré.

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Text;

namespace RamWatch
{
    internal interface IPilote
    {
        /// <summary>Nom affiché au journal (« ComfyUI »).</summary>
        string Nom { get; }

        /// <summary>Fin de la ligne de journal après une libération (« modèles déchargés »).</summary>
        string Explication { get; }

        /// <summary>Raison de protection pendant que l'appli travaille.</summary>
        string ProtectionSiOccupe { get; }

        /// <summary>Vrai si une seule libération a un sens jusqu'à la prochaine activité
        /// (des modèles déchargés ne se redéchargent pas). Faux pour des démons qui renaissent.</summary>
        bool UneLiberationParRepos { get; }

        long TailleMinOctets { get; }

        /// <summary>Appelé à chaque relevé, sur le fil de l'icône : doit rester léger
        /// (les appels réseau partent sur le pool de threads).</summary>
        void Actualiser(List<GroupeProcessus> groupes, bool groupesFrais);

        /// <summary>Groupe de processus que ce pilote gère en ce moment : pas de dégonflage,
        /// protection pendant le travail, mémoire comptée pour mesurer le gain.</summary>
        bool EstConcerne(GroupeProcessus g);

        /// <summary>Mémoire privée que ce pilote peut rendre, pour la taille minimale et le gain mesuré.</summary>
        long OctetsGeres(List<GroupeProcessus> groupes);

        bool EstOccupe { get; }

        /// <summary>Présent, avec des données libérables et au repos selon ses propres critères.</summary>
        bool PeutLiberer { get; }

        /// <summary>Dernière activité connue ; DateTime.MinValue si le pilote juge le repos lui-même.</summary>
        DateTime DerniereActivite { get; }

        void Liberer(List<GroupeProcessus> groupes);
    }

    /// <summary>Appels HTTP vers une appli de la machine (127.0.0.1), pour les pilotes.</summary>
    internal static class ClientLocal
    {
        private const int DELAI_REPONSE_MS = 1500; // en local, une réponse arrive en quelques ms

        /// <summary>Corps de la réponse, ou null si l'appli ne répond pas (absente, port pris par autre chose).
        /// Bloquant : à appeler depuis le pool de threads, jamais depuis le fil de l'icône.</summary>
        public static string Requete(int port, string methode, string chemin, string corps)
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

    /// <summary>Applique la même règle de libération à tous les pilotes. Utilisé par l'Arbitre.</summary>
    internal sealed class GestionPilotes
    {
        private const int MESURE_LIBERATION_S = 20;    // déchargement et ramasse-miettes terminés
        // Au-delà de 1 Go repris depuis la libération, les données ont été rechargées : on pourra relibérer.
        private const long RECHARGEMENT_OCTETS = 1024L * 1024 * 1024;
        // En dessous, décharger des modèles pour une partie ne changerait rien à la carte graphique.
        private const long CARTE_MIN_OCTETS = 500L * 1024 * 1024;

        private sealed class Etat
        {
            public IPilote Pilote;
            public bool Libere;                         // libéré et pas réutilisé depuis
            public long AvantOctets, ApresOctets;
            public DateTime Mesure = DateTime.MaxValue; // quand mesurer la mémoire rendue
            public DateTime RepriseVue = DateTime.MinValue;
        }

        private readonly List<Etat> _etats;

        public GestionPilotes(params IPilote[] pilotes)
        {
            _etats = pilotes.Select(p => new Etat { Pilote = p }).ToList();
        }

        /// <summary>À chaque relevé : actualiser les pilotes, repérer une reprise d'activité,
        /// et noter au journal le gain mesuré après une libération.</summary>
        public void Suivre(List<GroupeProcessus> groupes, bool groupesFrais)
        {
            foreach (Etat e in _etats)
            {
                e.Pilote.Actualiser(groupes, groupesFrais);
                if (!groupesFrais) continue;

                // Données rechargées : une activité a eu lieu, même si le pilote ne l'a pas vue passer.
                // Elle compte comme telle, sinon on relibérerait aussitôt.
                if (e.Libere && (e.Pilote.EstOccupe || Octets(e.Pilote, groupes) > e.ApresOctets + RECHARGEMENT_OCTETS))
                {
                    e.Libere = false;
                    e.RepriseVue = DateTime.Now;
                }

                if (DateTime.Now < e.Mesure) continue;
                e.Mesure = DateTime.MaxValue;
                e.ApresOctets = Octets(e.Pilote, groupes);
                long rendus = Math.Max(0, e.AvantOctets - e.ApresOctets);
                Journal.Ecrire("Libéré", e.Pilote.Nom, Format.Go(rendus) + " rendus, " + e.Pilote.Explication);
                Historique.Gain("Pilote", e.Pilote.Nom, rendus, true);
            }
        }

        /// <summary>Libère chaque pilote au repos. À n'appeler que si la mémoire est tendue.</summary>
        public void LibererAuRepos(List<GroupeProcessus> groupes)
        {
            foreach (Etat e in _etats.Where(e => EstAuRepos(e, groupes)))
            {
                e.AvantOctets = Octets(e.Pilote, groupes);
                e.Pilote.Liberer(groupes);
                e.Libere = e.Pilote.UneLiberationParRepos;
                e.Mesure = DateTime.Now.AddSeconds(MESURE_LIBERATION_S);
            }
        }

        /// <summary>Au début d'une partie (§ 5.12) : libère, sans attendre le délai d'inactivité, chaque pilote
        /// au repos qui tient au moins 500 Mo de la carte graphique. Jamais un pilote qui calcule.
        /// octetsCarte : mémoire de la carte tenue par un groupe. Renvoie les noms des pilotes libérés.</summary>
        public List<string> LibererCarte(List<GroupeProcessus> groupes, Func<GroupeProcessus, long> octetsCarte)
        {
            List<string> liberes = new List<string>();
            foreach (Etat e in _etats)
            {
                IPilote p = e.Pilote;
                if (!p.PeutLiberer || p.EstOccupe || e.Libere || e.Mesure != DateTime.MaxValue) continue;
                long carte = groupes.Where(p.EstConcerne).Sum(octetsCarte);
                if (carte < CARTE_MIN_OCTETS) continue;
                e.AvantOctets = Octets(p, groupes);
                p.Liberer(groupes);
                e.Libere = p.UneLiberationParRepos;
                e.Mesure = DateTime.Now.AddSeconds(MESURE_LIBERATION_S);
                Journal.Ecrire("Carte libérée", p.Nom, Format.Go(carte) + " de carte graphique, pour la partie");
                liberes.Add(p.Nom);
            }
            return liberes;
        }

        /// <summary>Nom d'une appli pilotée qui travaille en ce moment, ou null (profil Création).</summary>
        public string Travailleur
        {
            get
            {
                Etat e = _etats.FirstOrDefault(x => x.Pilote.EstOccupe);
                return e == null ? null : e.Pilote.Nom;
            }
        }

        /// <summary>Une appli pilotée qui travaille compte comme un jeu : on n'y touche pas.</summary>
        public void Proteger(List<GroupeProcessus> groupes)
        {
            foreach (Etat e in _etats.Where(e => e.Pilote.EstOccupe))
                foreach (GroupeProcessus g in groupes.Where(e.Pilote.EstConcerne))
                    g.Protection = e.Pilote.ProtectionSiOccupe;
        }

        /// <summary>Vrai si un pilote gère ce groupe : on ne le dégonfle pas, ses données
        /// partiraient dans le fichier d'échange au lieu d'être rendues.</summary>
        public bool Gere(GroupeProcessus g)
        {
            return _etats.Any(e => e.Pilote.EstConcerne(g));
        }

        private static bool EstAuRepos(Etat e, List<GroupeProcessus> groupes)
        {
            IPilote p = e.Pilote;
            if (!p.PeutLiberer || p.EstOccupe || e.Libere || e.Mesure != DateTime.MaxValue) return false;
            DateTime derniere = p.DerniereActivite > e.RepriseVue ? p.DerniereActivite : e.RepriseVue;
            if ((DateTime.Now - derniere).TotalMinutes < Seuils.InactiviteMin) return false;
            return Octets(p, groupes) >= p.TailleMinOctets;
        }

        private static long Octets(IPilote p, List<GroupeProcessus> groupes)
        {
            return p.OctetsGeres(groupes);
        }
    }
}
