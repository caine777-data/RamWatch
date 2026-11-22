// Mode jeu (cahier § 5.5) : quand un jeu démarre, met de côté les applis de la liste
// « applis à mettre de côté » ; quand il se termine, rouvre celles qu'il a fermées.
//
// La liste elle-même vaut consentement : le mode jeu marche même si le mode
// automatique est coupé. Seul un jeu reconnu par son dossier d'installation
// le déclenche (pas un simple plein écran). Fermer et rouvrir passent par MiseDeCote
// (DeCote.cs) : jamais un lanceur ni une appli protégée, jamais de forçage, et la liste
// à rouvrir est écrite sur disque : elle survit à RamWatch quitté pendant la partie.

using System;
using System.Collections.Generic;
using System.Linq;

namespace RamWatch
{
    internal sealed class ModeJeu
    {
        private readonly MiseDeCote _deCote;
        private readonly Action<List<GroupeProcessus>> _avantPartie;
        private readonly Action<string> _notifier;
        private bool _jeuPrecedent;

        public ModeJeu(MiseDeCote deCote, Action<string> notifier) : this(deCote, notifier, null) { }

        /// <param name="avantPartie">Appelé au début d'une partie après la mise de côté : libère la carte
        /// graphique (§ 5.12). null dans les tests qui n'en ont pas besoin.</param>
        public ModeJeu(MiseDeCote deCote, Action<string> notifier, Action<List<GroupeProcessus>> avantPartie)
        {
            _deCote = deCote;
            _notifier = notifier;
            _avantPartie = avantPartie;
        }

        /// <summary>À appeler à chaque relevé frais des processus.</summary>
        public void Suivre(List<GroupeProcessus> groupes)
        {
            GroupeProcessus jeu = groupes.FirstOrDefault(Protections.EstUnJeu);
            if (jeu != null && !_jeuPrecedent)
            {
                Journal.Ecrire("Partie", jeu.Libelle, "jeu détecté");
                _deCote.MettreDeCote(groupes, MiseDeCote.AVANT_JEU);
                if (_avantPartie != null) _avantPartie(groupes);
            }
            if (jeu == null && _jeuPrecedent)
            {
                Journal.Ecrire("Partie", "jeu", "terminée");
                // Mis de côté à la main avant ou pendant la partie : c'est l'utilisateur qui reprendra.
                if (_deCote.Origine != MiseDeCote.A_LA_MAIN)
                {
                    List<string> relancees = _deCote.Reprendre(groupes, "après la partie");
                    if (relancees.Count > 0) _notifier("Partie terminée. Relancé : " + string.Join(", ", relancees) + ".");
                }
            }
            _jeuPrecedent = jeu != null;
        }
    }
}
