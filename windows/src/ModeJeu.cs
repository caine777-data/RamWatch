// Mode jeu (cahier § 5.5) : quand un jeu démarre, ferme les applis de la liste
// « avant de jouer » ; quand il se termine, relance celles qu'il a fermées.
//
// La liste elle-même vaut consentement : le mode jeu marche même si le mode
// automatique est coupé. Seul un jeu reconnu par son dossier d'installation
// le déclenche (pas un simple plein écran), et il ne ferme jamais un lanceur :
// le jeu en a souvent besoin. Pas de forçage : une appli qui n'a pas de fenêtre,
// ou qui demande d'enregistrer, reste ouverte.
// Limite : si RamWatch est quitté pendant la partie, la liste à relancer est perdue.

using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Linq;

namespace RamWatch
{
    internal sealed class ModeJeu
    {
        private sealed class AppliFermee
        {
            public string Nom;
            public string Libelle;
            public string Chemin;
        }

        private readonly Reglages _reglages;
        private readonly Action<string> _notifier;
        private readonly List<AppliFermee> _fermees = new List<AppliFermee>();
        private bool _jeuPrecedent;

        public ModeJeu(Reglages reglages, Action<string> notifier)
        {
            _reglages = reglages;
            _notifier = notifier;
        }

        /// <summary>À appeler à chaque relevé frais des processus.</summary>
        public void Suivre(List<GroupeProcessus> groupes)
        {
            GroupeProcessus jeu = groupes.FirstOrDefault(Protections.EstUnJeu);
            if (jeu != null && !_jeuPrecedent) FermerAvantDeJouer(jeu, groupes);
            if (jeu == null && _jeuPrecedent) RelancerApresJeu();
            _jeuPrecedent = jeu != null;
        }

        private void FermerAvantDeJouer(GroupeProcessus jeu, List<GroupeProcessus> groupes)
        {
            Journal.Ecrire("Partie", jeu.Libelle, "jeu détecté");
            if (_reglages.AvantDeJouer.Count == 0) return;

            Protections.Analyser(groupes, _reglages); // son, document non enregistré, premier plan
            List<string> fermees = new List<string>();
            long total = 0;
            foreach (GroupeProcessus g in groupes.Where(g => _reglages.EstAvantDeJouer(g.Nom)))
            {
                if (Protections.EstLanceur(g)) continue;
                if (g.Protection != null)
                {
                    Journal.Ecrire("Gardé", g.Libelle, "avant de jouer : protégé (" + g.Protection + ")");
                    continue;
                }
                if (Actions.DemanderFermeture(g) == 0)
                {
                    Journal.Ecrire("Non fermé", g.Libelle, "avant de jouer : aucune fenêtre à fermer");
                    continue;
                }
                fermees.Add(g.Libelle);
                total += g.PriveeOctets;
                if (!string.IsNullOrEmpty(g.Chemin))
                    _fermees.Add(new AppliFermee { Nom = g.Nom, Libelle = g.Libelle, Chemin = g.Chemin });
            }
            // Une ligne pour toutes les fermetures demandées, comme pour le dégonflage.
            if (fermees.Count > 0)
                Journal.Ecrire("Avant jeu", fermees.Count + (fermees.Count > 1 ? " applis" : " appli"),
                    Format.Go(total) + ", fermeture demandée : " + Format.Enumeration(fermees, 3));
        }

        private void RelancerApresJeu()
        {
            Journal.Ecrire("Partie", "jeu", "terminée");
            if (_fermees.Count == 0) return;

            List<string> relancees = new List<string>();
            foreach (AppliFermee a in _fermees)
            {
                // Déjà rouverte par l'utilisateur pendant la partie : on ne la double pas.
                Process[] ouverts = Process.GetProcessesByName(a.Nom);
                foreach (Process p in ouverts) p.Dispose();
                if (ouverts.Length > 0) continue;
                try
                {
                    Process.Start(new ProcessStartInfo(a.Chemin) { UseShellExecute = true });
                    relancees.Add(a.Libelle);
                    Journal.Ecrire("Relancé", a.Libelle, "après la partie");
                }
                catch (Win32Exception ex)
                {
                    // Applis du Microsoft Store : leur exe ne se lance pas directement.
                    Journal.Ecrire("Non relancé", a.Libelle, ex.Message);
                }
            }
            _fermees.Clear();
            if (relancees.Count > 0) _notifier("Partie terminée. Relancé : " + string.Join(", ", relancees) + ".");
        }
    }
}
