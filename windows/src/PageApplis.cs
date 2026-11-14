// Page Applis de la grande fenêtre (0.9.0, étape 2) : toutes les applis ouvertes, triables par
// mémoire, processeur ou inactivité, avec ce que RamWatch sait d'elles (protégée, ralentie,
// emballée, listes « jamais » et « sacrifiable »), et les actions sur l'appli choisie.
//
// Les actions suivent les règles du panneau : la fermeture est polie (l'appli peut proposer
// d'enregistrer), le forçage n'est proposé qu'après, et toujours sur un clic explicite.

using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Threading;

namespace RamWatch
{
    internal sealed class PageApplis : PageDessinee
    {
        private const int MARGE = 24, ECART = 12;
        private const int HAUTEUR_RANGEE = 30, HAUTEUR_ACTIONS = 116;
        private const int RANGEES_PAR_CRAN = 3;              // un cran de molette fait défiler trois rangées
        private const long TAILLE_MIN_OCTETS = 50L * 1024 * 1024; // en dessous, une appli n'a pas de nom lisible
        private const double COEURS_MIN = 0.05;              // ou qu'elle calcule un peu : on la montre quand même
        private const int DUREE_MESSAGE_S = 8;
        private const int DELAI_FERMETURE_S = 15;            // comme le panneau : le temps d'enregistrer

        private enum Tri { Appli, Memoire, Processeur, Inactivite }

        private sealed class Fermeture
        {
            public GroupeProcessus Groupe;
            public DateTime Depuis;
        }

        private readonly Func<List<GroupeProcessus>> _groupes;
        private readonly Reglages _reglages;
        private readonly Arbitre _arbitre;
        private List<GroupeProcessus> _liste = new List<GroupeProcessus>();
        private Tri _tri = Tri.Memoire;
        private bool _croissant;
        private int _decalage;                               // première rangée affichée
        private int _rangeesVisibles = 1;
        private string _choisie;                             // nom de l'appli choisie, gardé d'un relevé à l'autre
        private string _message;
        private bool _messageAlerte;
        private DateTime _messageJusqua = DateTime.MinValue;
        private Fermeture _fermeture;
        private string _aForcer;                             // appli qui n'a pas pu être fermée poliment
        // Résultat du dégonflage, écrit par le fil de travail et lu au rafraîchissement suivant.
        private readonly object _verrou = new object();
        private string _resultatDegonflage;
        private bool _degonflageEnCours;

        public PageApplis(Func<List<GroupeProcessus>> groupes, Reglages reglages, Arbitre arbitre)
        {
            _groupes = groupes;
            _reglages = reglages;
            _arbitre = arbitre;
        }

        public override bool Occupee { get { return _fermeture != null; } }

        public override bool Actualiser()
        {
            _liste = (_groupes() ?? new List<GroupeProcessus>())
                .Where(g => g.PriveeOctets >= TAILLE_MIN_OCTETS || g.Coeurs >= COEURS_MIN).ToList();
            Trier();
            lock (_verrou)
                if (_resultatDegonflage != null) { Annoncer(_resultatDegonflage, false); _resultatDegonflage = null; }
            SuivreFermeture();
            if (_message != null && DateTime.Now > _messageJusqua) _message = null;
            return false;
        }

        private void Trier()
        {
            IOrderedEnumerable<GroupeProcessus> tries;
            switch (_tri)
            {
                case Tri.Appli: tries = _liste.OrderBy(g => g.Libelle, StringComparer.CurrentCultureIgnoreCase); break;
                case Tri.Processeur: tries = _liste.OrderByDescending(g => g.Coeurs); break;
                case Tri.Inactivite: tries = _liste.OrderByDescending(g => g.Inactivite); break;
                default: tries = _liste.OrderByDescending(g => g.PriveeOctets); break;
            }
            _liste = tries.ToList();
            if (_croissant) _liste.Reverse();
        }

        private void ChangerTri(Tri tri)
        {
            // Second clic sur la même colonne : ordre inverse. Les noms se lisent de A à Z d'abord.
            if (_tri == tri) _croissant = !_croissant;
            else { _tri = tri; _croissant = false; }
            _decalage = 0;
            Trier();
        }

        public override bool Molette(int delta)
        {
            int avant = _decalage;
            _decalage -= Math.Sign(delta) * RANGEES_PAR_CRAN;
            _decalage = Math.Max(0, Math.Min(_decalage, _liste.Count - _rangeesVisibles));
            return _decalage != avant;
        }

        private GroupeProcessus Choisie()
        {
            return _choisie == null ? null : _liste.FirstOrDefault(g => string.Equals(g.Nom, _choisie, StringComparison.OrdinalIgnoreCase));
        }

        private void Annoncer(string texte, bool alerte)
        {
            _message = texte;
            _messageAlerte = alerte;
            _messageJusqua = DateTime.Now.AddSeconds(DUREE_MESSAGE_S);
        }

        // --- Ce que RamWatch sait de l'appli -----------------------------------

        // Au plus deux mentions, la plus importante d'abord ; ambre seulement pour un emballement.
        private string Etat(GroupeProcessus g, out bool alerte)
        {
            alerte = false;
            List<string> mentions = new List<string>();
            TimeSpan emballe = _arbitre.DureeEmballe(g.Nom);
            if (emballe.TotalMinutes >= 1) { mentions.Add("emballée " + Format.Duree(emballe)); alerte = true; }
            if (Protections.EstComposantWindows(g)) mentions.Add("Windows");
            else if (Protections.EstUnJeu(g)) mentions.Add("jeu");
            if (_arbitre.EnEfficacite(g.Nom)) mentions.Add("mode efficacité");
            if (_arbitre.PrioriteAbaissee(g.Nom)) mentions.Add("priorité abaissée");
            if (_reglages.EstJamais(g.Nom)) mentions.Add("jamais fermée");
            else if (_reglages.EstSacrifiable(g.Nom)) mentions.Add("sacrifiable");
            return string.Join(" · ", mentions.Take(2));
        }

        private static string Processeur(GroupeProcessus g)
        {
            double pourcent = 100 * g.Coeurs / Environment.ProcessorCount;
            return pourcent < 0.5 ? "0 %" : Math.Round(pourcent) + " %";
        }

        private static string Inactivite(GroupeProcessus g)
        {
            return g.Inactivite.TotalMinutes < 1 ? "active" : Format.Duree(g.Inactivite);
        }

        // --- Dessin ------------------------------------------------------------

        protected override void DessinerPage(Graphics g, RectangleF zone)
        {
            float x = zone.X + S(MARGE), largeur = zone.Width - 2 * S(MARGE);
            float apresTitre = TitrePage(g, "Applis", x, zone.Y + S(20));
            using (Font police = new Font(Charte.POLICE, 9.5f))
                Texte(g, _liste.Count + " applis ouvertes · " + Format.Go(_liste.Sum(a => a.PriveeOctets)) + " en tout",
                    police, Charte.TexteSecond, apresTitre, zone.Y + S(27));

            float hautActions = zone.Bottom - S(MARGE + HAUTEUR_ACTIONS);
            DessinerListe(g, new RectangleF(x, zone.Y + S(64), largeur, hautActions - S(ECART) - zone.Y - S(64)));
            DessinerActions(g, new RectangleF(x, hautActions, largeur, S(HAUTEUR_ACTIONS)));
        }

        // Colonnes, de droite à gauche : état, inactivité, processeur, mémoire ; le nom prend le reste.
        private void Colonnes(RectangleF carte, out float xMemoire, out float xProcesseur, out float xInactivite, out float xEtat)
        {
            xEtat = carte.Right - S(16 + 190);
            xInactivite = xEtat - S(24);            // bord droit des colonnes chiffrées
            xProcesseur = xInactivite - S(90);
            xMemoire = xProcesseur - S(90);
        }

        private void DessinerListe(Graphics g, RectangleF carte)
        {
            Carte(g, carte, null);
            float xMemoire, xProcesseur, xInactivite, xEtat;
            Colonnes(carte, out xMemoire, out xProcesseur, out xInactivite, out xEtat);

            float yEntete = carte.Y + S(12);
            using (Font police = new Font(Charte.POLICE, 9f))
            {
                EnTete(g, police, "Appli", Tri.Appli, carte.X + S(16), yEntete, false);
                EnTete(g, police, "Mémoire", Tri.Memoire, xMemoire, yEntete, true);
                EnTete(g, police, "Processeur", Tri.Processeur, xProcesseur, yEntete, true);
                EnTete(g, police, "Inactivité", Tri.Inactivite, xInactivite, yEntete, true);
                Texte(g, "Ce que RamWatch en sait", police, Charte.TexteSecond, xEtat, yEntete + S(4));
            }
            using (Pen filet = new Pen(Charte.Nuit700))
                g.DrawLine(filet, carte.X + S(16), yEntete + S(30), carte.Right - S(16), yEntete + S(30));

            float yListe = yEntete + S(36);
            _rangeesVisibles = Math.Max(1, (int)((carte.Bottom - S(8) - yListe) / S(HAUTEUR_RANGEE)));
            _decalage = Math.Max(0, Math.Min(_decalage, _liste.Count - _rangeesVisibles));

            using (Font police = new Font(Charte.POLICE, 9.5f))
                for (int i = 0; i < _rangeesVisibles && _decalage + i < _liste.Count; i++)
                {
                    GroupeProcessus a = _liste[_decalage + i];
                    RectangleF rangee = new RectangleF(carte.X + S(8), yListe + i * S(HAUTEUR_RANGEE), carte.Width - S(24), S(HAUTEUR_RANGEE - 2));
                    DessinerRangee(g, police, a, rangee, xMemoire, xProcesseur, xInactivite, xEtat);
                }

            if (_liste.Count > _rangeesVisibles) DessinerAscenseur(g, carte, yListe);
        }

        private void EnTete(Graphics g, Font police, string libelle, Tri tri, float x, float y, bool aDroite)
        {
            bool actif = _tri == tri;
            // ▾ du plus grand au plus petit ; pour les noms, de A à Z.
            string texte = libelle + (actif ? (_croissant ? " ▴" : " ▾") : "");
            Size t = System.Windows.Forms.TextRenderer.MeasureText(texte, police);
            float gauche = aDroite ? x - t.Width : x;
            RectangleF r = new RectangleF(gauche - S(6), y, t.Width + S(12), S(26));
            string id = "tri:" + tri;
            if (Survol == id) Dessin.Remplir(g, Charte.Nuit700, r, S(6));
            Texte(g, texte, police, actif ? Charte.Texte : Charte.TexteSecond, gauche, y + S(4));
            Cliquable(id, r, delegate { ChangerTri(tri); });
        }

        private void DessinerRangee(Graphics g, Font police, GroupeProcessus a, RectangleF r,
            float xMemoire, float xProcesseur, float xInactivite, float xEtat)
        {
            bool choisie = string.Equals(a.Nom, _choisie, StringComparison.OrdinalIgnoreCase);
            string id = "appli:" + a.Nom;
            if (choisie) Dessin.Remplir(g, Charte.Nuit600, r, S(6));
            else if (Survol == id) Dessin.Remplir(g, Charte.Nuit700, r, S(6));

            float yTexte = r.Y + S(6);
            TexteCoupe(g, a.Libelle, police, Charte.Texte, new RectangleF(r.X + S(8), yTexte, xMemoire - S(90) - r.X - S(16), S(20)));
            TexteADroite(g, Format.Go(a.PriveeOctets), police, Charte.Texte, xMemoire, yTexte);
            TexteADroite(g, Processeur(a), police, a.Coeurs >= DetecteurEmballes.SEUIL_COEURS ? Charte.AmbreTexte : Charte.TexteSecond, xProcesseur, yTexte);
            TexteADroite(g, Inactivite(a), police, Charte.TexteSecond, xInactivite, yTexte);
            bool alerte;
            string etat = Etat(a, out alerte);
            TexteCoupe(g, etat, police, alerte ? Charte.AmbreTexte : Charte.TexteSecond, new RectangleF(xEtat, yTexte, r.Right - xEtat - S(4), S(20)));

            string nom = a.Nom;
            Cliquable(id, r, delegate { _choisie = nom; _aForcer = null; _message = null; });
        }

        private void DessinerAscenseur(Graphics g, RectangleF carte, float yListe)
        {
            RectangleF piste = new RectangleF(carte.Right - S(10), yListe, S(4), carte.Bottom - S(12) - yListe);
            Dessin.Remplir(g, Charte.Nuit700, piste, S(2));
            float part = (float)_rangeesVisibles / _liste.Count;
            float debut = (float)_decalage / _liste.Count;
            Dessin.Remplir(g, Charte.Nuit600, new RectangleF(piste.X, piste.Y + piste.Height * debut, piste.Width,
                Math.Max(S(16), piste.Height * part)), S(2));
        }

        private void DessinerActions(Graphics g, RectangleF carte)
        {
            Carte(g, carte, null);
            GroupeProcessus a = Choisie();
            using (Font police = new Font(Charte.POLICE, 9.5f))
            {
                if (a == null)
                {
                    string texte = _choisie == null ? "Choisissez une appli dans la liste pour agir sur elle."
                        : "Cette appli n'est plus ouverte.";
                    Texte(g, _message ?? texte, police, _message != null && _messageAlerte ? Charte.RougeClair : Charte.TexteSecond,
                        carte.X + S(16), carte.Y + S(16));
                    return;
                }

                using (Font titre = new Font(Charte.POLICE_GRASSE, 10.5f))
                    TexteCoupe(g, a.Libelle, titre, Charte.Texte, new RectangleF(carte.X + S(16), carte.Y + S(14), carte.Width * 0.45f, S(22)));
                string detail = _message ?? (Format.Go(a.PriveeOctets) + " · " + Processeur(a) + " du processeur · "
                    + Format.Inactivite(a) + " · " + a.Ids.Count + " processus");
                Color couleur = _message == null ? Charte.TexteSecond : _messageAlerte ? Charte.RougeClair : Charte.VertClair;
                TexteCoupe(g, detail, police, couleur, new RectangleF(carte.X + S(16), carte.Y + S(38), carte.Width - S(32), S(20)));
            }
            DessinerBoutons(g, carte, a);
        }

        private void DessinerBoutons(Graphics g, RectangleF carte, GroupeProcessus a)
        {
            // Windows lui-même : rien à faire ici, le fermer casserait la session.
            bool windows = Protections.EstComposantWindows(a);
            bool enCours = _fermeture != null || _degonflageEnCours;
            float y = carte.Bottom - S(16 + 32), x = carte.X + S(16);

            x += Bouton(g, "degonfler", "Dégonfler", x, y, true, !windows && !enCours, delegate { Degonfler(a); }) + S(8);
            bool forcer = string.Equals(_aForcer, a.Nom, StringComparison.OrdinalIgnoreCase);
            x += Bouton(g, "fermer", forcer ? "Forcer la fermeture" : "Fermer", x, y, false, !windows && !enCours,
                delegate { if (forcer) Forcer(a); else Fermer(a); }) + S(8);
            Bouton(g, "redemarrer", "Redémarrer", x, y, false, !windows && !enCours && !string.IsNullOrEmpty(a.Chemin),
                delegate { Redemarrer(a); });

            // Listes, à droite : on lit l'état sur le bouton (« ✓ »), un clic l'inverse.
            bool jamais = _reglages.EstJamais(a.Nom), sacrifiable = _reglages.EstSacrifiable(a.Nom);
            string texteSacrifiable = (sacrifiable ? "✓ " : "") + "Sacrifiable";
            string texteJamais = (jamais ? "✓ " : "") + "Jamais fermer";
            float droite = carte.Right - S(16);
            float lSacrifiable = Largeur(texteSacrifiable), lJamais = Largeur(texteJamais);
            Bouton(g, "sacrifiable", texteSacrifiable, droite - lSacrifiable, y, false, !windows, delegate { BasculerSacrifiable(a, sacrifiable); });
            Bouton(g, "jamais", texteJamais, droite - lSacrifiable - S(8) - lJamais, y, false, !windows, delegate { BasculerJamais(a, jamais); });
        }

        private float Largeur(string texte)
        {
            using (Font police = new Font(Charte.POLICE, 9.5f))
                return System.Windows.Forms.TextRenderer.MeasureText(texte, police).Width + S(28);
        }

        // --- Actions -----------------------------------------------------------

        private void Degonfler(GroupeProcessus a)
        {
            _degonflageEnCours = true;
            Annoncer("Dégonflage en cours…", false);
            // Hors du fil de l'interface : vider des dizaines de processus prend une à deux secondes.
            ThreadPool.QueueUserWorkItem(delegate
            {
                string resultat;
                try
                {
                    long libere = Actions.Degonfler(a);
                    Journal.Ecrire("Dégonflé", a.Libelle, Format.Go(libere) + " rendus à la RAM, à la main");
                    Historique.Gain("Dégonflage", a.Libelle, libere, false);
                    resultat = Format.Go(libere) + " de RAM rendus, temporairement : l'appli les reprendra en se réveillant.";
                }
                catch (Exception ex) // remonté à l'écran et au journal, pas avalé
                {
                    Journal.Ecrire("Échec", a.Libelle, "dégonflage impossible : " + ex.Message);
                    resultat = "Dégonflage impossible : " + ex.Message;
                }
                lock (_verrou) { _resultatDegonflage = resultat; _degonflageEnCours = false; }
            });
        }

        private void Fermer(GroupeProcessus a)
        {
            if (Actions.DemanderFermeture(a) == 0)
            {
                _aForcer = a.Nom;
                Annoncer("Aucune fenêtre à fermer poliment. Forcer la fermeture peut perdre un travail non enregistré.", true);
                return;
            }
            Journal.Ecrire("Fermeture", a.Libelle, Format.Go(a.PriveeOctets) + ", à la main");
            _fermeture = new Fermeture { Groupe = a, Depuis = DateTime.Now };
            Annoncer("Fermeture demandée : l'appli peut vous proposer d'enregistrer.", false);
        }

        // Même suivi que le panneau : fermée, cachée près de l'horloge (fermée alors complètement),
        // ou qui résiste (un enregistrement attend sans doute : on propose de forcer).
        private void SuivreFermeture()
        {
            if (_fermeture == null) return;
            GroupeProcessus a = _fermeture.Groupe;
            double ecoule = (DateTime.Now - _fermeture.Depuis).TotalSeconds;
            if (Actions.CompterVivants(a) == 0)
            {
                Journal.Ecrire("Fermé", a.Libelle, Format.Go(a.PriveeOctets) + " libérés");
                Historique.Gain("Fermeture", a.Libelle, a.PriveeOctets, true);
                Annoncer(a.Libelle + " est fermé : " + Format.Go(a.PriveeOctets) + " libérés.", false);
                _fermeture = null;
                return;
            }
            if (ecoule >= Actions.DELAI_AVANT_CACHEE_S && !Actions.AUneFenetreVisible(a))
            {
                Actions.Forcer(a);
                Journal.Ecrire("Fermé", a.Libelle, Format.Go(a.PriveeOctets) + " libérés, il se cachait près de l'horloge : fermeture complète");
                Historique.Gain("Fermeture", a.Libelle, a.PriveeOctets, true);
                Annoncer(a.Libelle + " est fermé complètement : " + Format.Go(a.PriveeOctets) + " libérés.", false);
                _fermeture = null;
                return;
            }
            if (ecoule < DELAI_FERMETURE_S) return;
            _fermeture = null;
            _aForcer = a.Nom;
            Annoncer(a.Libelle + " ne se ferme pas : un enregistrement attend peut-être. Vous pouvez forcer la fermeture.", true);
        }

        private void Forcer(GroupeProcessus a)
        {
            Actions.Forcer(a);
            Journal.Ecrire("Forcé", a.Libelle, "fermeture forcée à la main");
            _aForcer = null;
            Annoncer(a.Libelle + " a été fermé de force.", false);
        }

        private void Redemarrer(GroupeProcessus a)
        {
            // Sans fenêtre, on ne peut pas lui demander poliment de se fermer : on ne le relancera pas.
            if (!Actions.AUneFenetreVisible(a))
            {
                Annoncer(a.Libelle + " n'a pas de fenêtre à fermer poliment : redémarrez-le vous-même.", true);
                return;
            }
            _arbitre.RedemarrerALaMain(a);
            Annoncer("Redémarrage demandé : " + a.Libelle + " se ferme, puis RamWatch le relance dans 10 s.", false);
        }

        private void BasculerJamais(GroupeProcessus a, bool etaitJamais)
        {
            if (etaitJamais) _reglages.Retirer(_reglages.Jamais, a.Nom);
            else _reglages.AjouterJamais(a.Nom);
            Journal.Ecrire(etaitJamais ? "Réglage" : "Jamais", a.Libelle, etaitJamais ? "retiré de la liste « jamais »" : "ajouté à la liste « jamais »");
        }

        private void BasculerSacrifiable(GroupeProcessus a, bool etaitSacrifiable)
        {
            if (etaitSacrifiable) _reglages.Retirer(_reglages.Sacrifiables, a.Nom);
            else _reglages.AjouterSacrifiable(a.Nom);
            Journal.Ecrire(etaitSacrifiable ? "Réglage" : "Autorisé", a.Libelle,
                etaitSacrifiable ? "retiré de la liste « sacrifiable »" : "ajouté à la liste « sacrifiable »");
        }
    }
}
