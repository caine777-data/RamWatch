// Avis du mode automatique, affiché en bas à droite sans voler le focus
// (on peut continuer à taper dans son appli pendant qu'il est à l'écran).
//
// Trois formes :
// - Question, la première fois pour une appli (cahier § 5.4) : Fermer, Toujours
//   autoriser, Jamais. Sans réponse au bout de 60 s, rien n'est fermé.
// - Préavis, pour une appli déjà autorisée : fermeture dans 10 s, sauf Annuler.
// - Fuite (cahier § 5.6) : une appli grossit sans arrêt, Redémarrer ou Ignorer. Mêmes choix
//   pour une taille inhabituelle (§ 5.9) et un processus emballé (§ 5.10).

using System;
using System.Collections.Generic;
using System.Drawing;
using System.Windows.Forms;

namespace RamWatch
{
    internal enum ReponseAvis { Fermer, ToujoursAutoriser, Jamais, Annuler, Delai, SansReponse, Redemarrer, Ignorer }

    internal sealed class Avis : FenetreVolante
    {
        private const int LARGEUR = 340;
        private const int DELAI_QUESTION_S = 60;
        private const int DELAI_PREAVIS_S = 10;
        private const int DELAI_FUITE_S = 120;
        private const int TAILLE_LOGO = 20;

        // Logo tiré de l'icône de l'exe, une fois pour tous les avis.
        private static Image _logo;
        private static Image Logo
        {
            get
            {
                if (_logo == null) _logo = Icon.ExtractAssociatedIcon(Application.ExecutablePath).ToBitmap();
                return _logo;
            }
        }

        private sealed class Choix
        {
            public string Texte;
            public ReponseAvis Reponse;
            public bool Principal;
        }

        private readonly Func<int, string> _titre;      // reçoit les secondes restantes
        private readonly string _texte;
        private readonly ReponseAvis _reponseAuDelai;
        private readonly bool _afficheDecompte;
        private readonly List<Choix> _choix;            // de droite à gauche
        private readonly Timer _decompte = new Timer { Interval = 1000 };
        private int _secondesRestantes;
        private bool _estTermine;
        private float _hauteurTexte;

        public event Action<ReponseAvis> Termine;

        public static Avis Question(GroupeProcessus g, EtatMemoire etat)
        {
            string texte = g.Libelle + " est inactif depuis " + Format.Duree(g.Inactivite) + " et occupe "
                + Format.Go(g.PriveeOctets) + ". Mémoire engagée : " + etat.PourcentCommit + " %.";
            return new Avis(delegate(int s) { return "Libérer de la mémoire ?"; }, texte, DELAI_QUESTION_S,
                ReponseAvis.SansReponse, false, new List<Choix>
                {
                    new Choix { Texte = "Fermer", Reponse = ReponseAvis.Fermer, Principal = true },
                    new Choix { Texte = "Toujours autoriser", Reponse = ReponseAvis.ToujoursAutoriser },
                    new Choix { Texte = "Jamais", Reponse = ReponseAvis.Jamais }
                });
        }

        public static Avis Preavis(GroupeProcessus g, EtatMemoire etat)
        {
            string libelle = g.Libelle;
            string texte = "Mémoire engagée : " + etat.PourcentCommit + " %. " + libelle + " est inactif depuis "
                + Format.Duree(g.Inactivite) + " et pourra vous proposer d'enregistrer.";
            return new Avis(delegate(int s) { return "Fermeture de " + libelle + " dans " + s + " s"; }, texte,
                DELAI_PREAVIS_S, ReponseAvis.Delai, true, new List<Choix>
                {
                    new Choix { Texte = "Annuler", Reponse = ReponseAvis.Annuler, Principal = true }
                });
        }

        public static Avis Fuite(GroupeProcessus g, long croissanceOctets, TimeSpan duree)
        {
            string libelle = g.Libelle;
            string texte = libelle + " a pris " + Format.Go(croissanceOctets) + " en " + Format.Duree(duree)
                + " sans jamais redescendre : c'est sans doute une fuite de mémoire. Le redémarrer rend cette mémoire ; "
                + "il pourra vous proposer d'enregistrer.";
            return new Avis(delegate(int s) { return libelle + " grossit sans arrêt"; }, texte, DELAI_FUITE_S,
                ReponseAvis.SansReponse, false, new List<Choix>
                {
                    new Choix { Texte = "Redémarrer", Reponse = ReponseAvis.Redemarrer, Principal = true },
                    new Choix { Texte = "Ignorer", Reponse = ReponseAvis.Ignorer }
                });
        }

        /// <summary>Appli bien plus grosse que sa taille habituelle sur ce PC (Anticipation) :
        /// mêmes choix que pour une fuite, Redémarrer ou Ignorer.</summary>
        public static Avis Inhabituel(GroupeProcessus g, long habituelOctets)
        {
            string libelle = g.Libelle;
            string texte = libelle + " occupe " + Format.Go(g.PriveeOctets) + ", alors qu'il tourne d'habitude autour de "
                + Format.Go(habituelOctets) + " sur ce PC. Le redémarrer rend la différence ; il pourra vous proposer d'enregistrer.";
            return new Avis(delegate(int s) { return libelle + " occupe plus que d'habitude"; }, texte, DELAI_FUITE_S,
                ReponseAvis.SansReponse, false, new List<Choix>
                {
                    new Choix { Texte = "Redémarrer", Reponse = ReponseAvis.Redemarrer, Principal = true },
                    new Choix { Texte = "Ignorer", Reponse = ReponseAvis.Ignorer }
                });
        }

        /// <summary>Appli qui occupe un cœur entier en arrière-plan depuis longtemps (Processeur.cs) :
        /// Redémarrer ou Ignorer, comme une fuite. RamWatch ne tranche pas seul : un calcul voulu lui ressemble.</summary>
        public static Avis Emballe(GroupeProcessus g, TimeSpan duree)
        {
            string libelle = g.Libelle;
            string texte = libelle + " occupe un cœur entier du processeur depuis " + Format.Duree(duree)
                + ", en arrière-plan. S'il ne calcule rien pour vous (rendu, encodage), il est sans doute bloqué : "
                + "le redémarrer le calme. Il pourra vous proposer d'enregistrer.";
            return new Avis(delegate(int s) { return libelle + " fait tourner le processeur"; }, texte, DELAI_FUITE_S,
                ReponseAvis.SansReponse, false, new List<Choix>
                {
                    new Choix { Texte = "Redémarrer", Reponse = ReponseAvis.Redemarrer, Principal = true },
                    new Choix { Texte = "Ignorer", Reponse = ReponseAvis.Ignorer }
                });
        }

        private Avis(Func<int, string> titre, string texte, int delaiS, ReponseAvis reponseAuDelai,
            bool afficheDecompte, List<Choix> choix)
        {
            _titre = titre;
            _texte = texte;
            _secondesRestantes = delaiS;
            _reponseAuDelai = reponseAuDelai;
            _afficheDecompte = afficheDecompte;
            _choix = choix;
            _decompte.Tick += SurSeconde;
        }

        // Ne prend pas le focus : l'avis ne doit pas interrompre la frappe en cours.
        protected override bool ShowWithoutActivation { get { return true; } }

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams parametres = base.CreateParams;
                parametres.ExStyle |= Natif.WS_EX_NOACTIVATE;
                return parametres;
            }
        }

        public void Afficher()
        {
            AppliquerTheme();
            Disposer();
            Show();
            _decompte.Start();
        }

        private void Disposer()
        {
            Boutons.Clear();
            _hauteurTexte = HauteurTexte(_texte, PoliceTexte, LARGEUR - 2 * MARGE);
            float yBoutons = S(56) + _hauteurTexte + S(12);
            float x = S(LARGEUR - MARGE);
            foreach (Choix c in _choix)
            {
                ReponseAvis reponse = c.Reponse;
                x = AjouterBoutonADroite(c.Texte, x, yBoutons, delegate { Terminer(reponse); }, c.Principal) - S(6);
            }
            PlacerEnBasADroite(LARGEUR, yBoutons + S(24) + S(MARGE));
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            DessinerCadre(g);
            Ecrire(g, "RamWatch", PolicePetite, Palette.TexteSecondaire, S(MARGE), S(12));
            // Le logo du hibou à gauche du titre (charte § 6) : on sait d'un coup d'œil qui parle.
            g.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.HighQualityBicubic;
            g.DrawImage(Logo, S(MARGE), S(30), S(TAILLE_LOGO), S(TAILLE_LOGO));
            float decalage = TAILLE_LOGO + 8;
            TextRenderer.DrawText(g, _titre(_secondesRestantes), PoliceTitre,
                new Rectangle((int)S(MARGE + decalage), (int)S(30), (int)S(LARGEUR - 2 * MARGE - decalage), (int)S(22)),
                Palette.Texte, TextFormatFlags.EndEllipsis | TextFormatFlags.NoPadding);
            EcrireParagraphe(g, _texte, PoliceTexte, Palette.Texte, S(56), _hauteurTexte, LARGEUR);
            DessinerBoutons(g);
        }

        private void SurSeconde(object sender, EventArgs e)
        {
            _secondesRestantes--;
            if (_secondesRestantes <= 0)
            {
                Terminer(_reponseAuDelai);
                return;
            }
            if (_afficheDecompte) Invalidate();
        }

        private void Terminer(ReponseAvis reponse)
        {
            if (_estTermine) return;
            _estTermine = true;
            _decompte.Stop();
            Close();
            Action<ReponseAvis> abonnes = Termine;
            if (abonnes != null) abonnes(reponse);
        }

        /// <summary>Retire l'avis sans réponse (mode automatique coupé, RamWatch qui quitte).</summary>
        public void Abandonner()
        {
            if (_estTermine) return;
            _estTermine = true;
            _decompte.Stop();
            Close();
        }
    }
}
