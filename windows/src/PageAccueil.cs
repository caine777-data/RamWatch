// Page Accueil de la grande fenêtre (maquette validée le 2026-11-14) :
// en-tête (profil, mode automatique), le hibou et ses yeux-jauges, ce qui pèse, les gains du jour,
// les dernières actions. La page lit ses données par des fournisseurs : elle ne relève rien elle-même,
// sauf l'occupation du processeur (un appel système, quelques microsecondes).

using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Text.RegularExpressions;
using System.Windows.Forms;

namespace RamWatch
{
    internal sealed class PageAccueil : IPage
    {
        private const int MARGE = 24, ECART = 12;
        private const int HAUT_HERO = 64, HAUTEUR_HERO = 200;
        private const int HAUTEUR_RANGEE = 156;
        private const int NB_APPLIS = 4, NB_ACTIONS = 5;
        private const int RELECTURE_GAINS_S = 30;        // l'historique grossit d'une ligne par minute
        private const double DUREE_CONTENT_S = 3;        // éclat d'or après un gain durable (charte § 6)
        private const float VITESSE = 0.2f;              // part de l'écart rattrapée à chaque image (fondu d'environ 300 ms)

        private readonly Func<EtatMemoire> _etat;
        private readonly Func<List<GroupeProcessus>> _groupes;
        private readonly Func<string> _profil;
        private readonly Reglages _reglages;
        private readonly Action _basculerModeAuto;

        // Valeurs affichées, qui rejoignent les valeurs réelles en douceur.
        private float _gauche, _droite, _paupieres, _eclat;
        private float _cibleGauche, _cibleDroite, _ciblePaupieres, _cibleEclat;
        private readonly AnimationHibou _animationHibou = new AnimationHibou(new Random());
        private bool _reduire;   // l'utilisateur a demandé à Windows de réduire les animations
        private long _inactifAvant, _totalAvant;
        private int _processeur;
        private long _durable = -1, _temporaire;
        private DateTime _relectureGains = DateTime.MinValue, _contentJusqua = DateTime.MinValue;
        private string[] _actions = new string[0];
        private RectangleF _interrupteur;
        private readonly Func<string> _annonceDiagnostic;   // « Ce n'est pas la mémoire : … » (§ 5.12), ou null
        private readonly Action _ouvrirDisque;              // la pastille d'alerte mène à la page Disque (§ 5.15)
        private string _alerteDisque;                       // « C: presque plein · 18 Go libres », ou null
        private RectangleF _pastilleDisque;
        private DateTime _relectureDisque = DateTime.MinValue;

        public PageAccueil(Func<EtatMemoire> etat, Func<List<GroupeProcessus>> groupes, Func<string> profil,
            Reglages reglages, Action basculerModeAuto, Func<string> annonceDiagnostic, Action ouvrirDisque)
        {
            _ouvrirDisque = ouvrirDisque;
            _annonceDiagnostic = annonceDiagnostic;
            _etat = etat;
            _groupes = groupes;
            _profil = profil;
            _reglages = reglages;
            _basculerModeAuto = basculerModeAuto;
        }

        /// <summary>Relit les données ; vrai si une valeur affichée doit encore bouger (animation).</summary>
        public bool Actualiser()
        {
            EtatMemoire e = _etat();
            _reduire = !Natif.AnimationsActives();
            if (e != null)
            {
                _cibleGauche = e.PourcentDisponible;
                _cibleDroite = e.PourcentCommit;
                _animationHibou.Suivre(e.Niveau, _reduire);
            }
            _ciblePaupieres = _reglages.ModeAuto ? 0 : 1;   // endormi quand le mode automatique est coupé
            MesurerProcesseur();
            LireGains();
            LireDisques();
            _actions = Journal.DernieresLignes(NB_ACTIONS);
            _cibleEclat = DateTime.Now < _contentJusqua ? 1 : 0;
            return Animer();
        }

        /// <summary>Une image d'animation ; vrai tant qu'une valeur n'a pas rejoint sa cible.</summary>
        public bool Animer()
        {
            if (_reduire)
            {
                // Animations réduites : chaque valeur prend aussitôt sa cible.
                _gauche = _cibleGauche; _droite = _cibleDroite; _paupieres = _ciblePaupieres; _eclat = _cibleEclat;
                return false;
            }
            bool bouge = _animationHibou.Avancer(_ciblePaupieres >= 1, _reduire);
            _gauche = Rapprocher(_gauche, _cibleGauche, 0.3f, ref bouge);
            _droite = Rapprocher(_droite, _cibleDroite, 0.3f, ref bouge);
            _paupieres = Rapprocher(_paupieres, _ciblePaupieres, 0.01f, ref bouge);
            _eclat = Rapprocher(_eclat, _cibleEclat, 0.01f, ref bouge);
            return bouge;
        }

        private static float Rapprocher(float valeur, float cible, float tolerance, ref bool bouge)
        {
            if (Math.Abs(cible - valeur) <= tolerance) return cible;
            bouge = true;
            return valeur + (cible - valeur) * VITESSE;
        }

        private void MesurerProcesseur()
        {
            long inactif, noyau, utilisateur;
            if (!Natif.GetSystemTimes(out inactif, out noyau, out utilisateur)) return;
            long total = noyau + utilisateur; // le temps noyau inclut le temps inactif
            if (_totalAvant > 0 && total > _totalAvant)
                _processeur = (int)Math.Round(100.0 * (1 - (double)(inactif - _inactifAvant) / (total - _totalAvant)));
            _inactifAvant = inactif;
            _totalAvant = total;
        }

        // Gains du jour, relus toutes les 30 s. Un gain durable nouveau rend le hibou « content » 3 s.
        private void LireGains()
        {
            if (DateTime.Now < _relectureGains) return;
            _relectureGains = DateTime.Now.AddSeconds(RELECTURE_GAINS_S);
            List<PointHistorique> points;
            List<GainHistorique> gains;
            Historique.Lire(DateTime.Today, out points, out gains);
            long durable = gains.Where(x => x.Durable).Sum(x => x.Octets);
            if (_durable >= 0 && durable > _durable) _contentJusqua = DateTime.Now.AddSeconds(DUREE_CONTENT_S);
            _durable = durable;
            _temporaire = gains.Where(x => !x.Durable).Sum(x => x.Octets);
        }

        // Un disque sous le seuil (10 % ou 20 Go) : une pastille ambre dans l'en-tête. Relu chaque
        // minute : la place libre ne fond pas à la seconde, et l'Accueil s'actualise chaque seconde.
        private void LireDisques()
        {
            if (DateTime.Now < _relectureDisque) return;
            _relectureDisque = DateTime.Now.AddMinutes(1);
            _alerteDisque = null;
            foreach (System.IO.DriveInfo d in VeilleurDisque.DisquesFixes())
                if (VeilleurDisque.SousLeSeuil(d.AvailableFreeSpace, d.TotalSize))
                {
                    _alerteDisque = d.Name.TrimEnd('\\') + " presque plein · " + Format.Taille(d.AvailableFreeSpace) + " libres";
                    break;
                }
        }

        /// <summary>La fenêtre s'ouvre sur l'Accueil : les jauges repartent de zéro et se remplissent.</summary>
        public void Rejouer()
        {
            if (_reduire) return;
            _gauche = 0;
            _droite = 0;
        }

        public bool EstCliquable(Point p) { return _interrupteur.Contains(p) || (_alerteDisque != null && _pastilleDisque.Contains(p)); }

        public bool Survoler(Point p) { return false; }  // rien ne change d'aspect au survol ici

        public bool Molette(int delta) { return false; }

        // Un seul élément à atteindre au clavier : l'interrupteur du mode automatique.
        private bool _focusInterrupteur;

        public bool Touche(Keys touche)
        {
            if (touche == Keys.Tab || touche == (Keys.Tab | Keys.Shift)) { _focusInterrupteur = !_focusInterrupteur; return true; }
            if ((touche == Keys.Enter || touche == Keys.Space) && _focusInterrupteur) { _basculerModeAuto(); return true; }
            return false;
        }

        public bool Occupee { get { return false; } }

        /// <summary>Clic dans la page ; vrai s'il a changé quelque chose.</summary>
        public bool Clic(Point p)
        {
            if (_alerteDisque != null && _pastilleDisque.Contains(p)) { _ouvrirDisque(); return true; }
            if (!_interrupteur.Contains(p)) return false;
            _focusInterrupteur = false;
            _basculerModeAuto();
            return true;
        }

        // --- Dessin ------------------------------------------------------------

        public void Dessiner(Graphics g, RectangleF zone, float echelle)
        {
            Func<float, float> s = v => v * echelle;
            float x = zone.X + s(MARGE), largeur = zone.Width - 2 * s(MARGE);
            EtatMemoire etat = _etat();

            DessinerEntete(g, x, zone.Y + s(20), largeur, s);
            if (etat == null) return;

            RectangleF hero = new RectangleF(x, zone.Y + s(HAUT_HERO), largeur, s(HAUTEUR_HERO));
            Dessin.Carte(g, hero, s(12));
            // Clignement : les paupières se ferment entièrement, par-dessus le mi-clos du sommeil.
            float paupieres = Math.Max(_paupieres, _animationHibou.Clignement * DessinHibou.PAUPIERES_FERMEES);
            DessinHibou.Dessiner(g, new PointF(hero.X + s(150) + s(_animationHibou.Sursaut), hero.Y + s(96)), echelle, _gauche, _droite,
                // Espace fine insécable avant « % » : le chiffre tient dans l'œil sans toucher l'anneau.
                etat.NiveauRam, etat.NiveauCommit, paupieres, _eclat, Math.Round(_gauche) + "\u202F%", Math.Round(_droite) + "\u202F%");
            DessinerEtat(g, etat, hero.X + s(300), hero.Y + s(44), s);

            float yRangee = hero.Bottom + s(ECART);
            float largeurApplis = (largeur - s(ECART)) * 0.58f;
            DessinerApplis(g, new RectangleF(x, yRangee, largeurApplis, s(HAUTEUR_RANGEE)), s);
            DessinerGains(g, new RectangleF(x + largeurApplis + s(ECART), yRangee, largeur - largeurApplis - s(ECART), s(HAUTEUR_RANGEE)), s);

            float yActions = yRangee + s(HAUTEUR_RANGEE + ECART);
            DessinerActions(g, new RectangleF(x, yActions, largeur, zone.Bottom - yActions - s(MARGE)), s);
        }

        private void DessinerEntete(Graphics g, float x, float y, float largeur, Func<float, float> s)
        {
            float apresTitre;
            Font titre = Polices.Grasse(15f);
            {
                Texte(g, "Accueil", titre, Charte.Texte, x, y);
                // La pastille suit le titre réel : une distance fixe ne tenait qu'avec une seule police.
                apresTitre = x + TextRenderer.MeasureText("Accueil", titre).Width + s(16);
            }

            string profil = "Profil " + (_profil() ?? "Bureau");
            Font petite = Polices.Normale(8.5f);
            {
                Size t = TextRenderer.MeasureText(profil, petite);
                RectangleF pastille = new RectangleF(apresTitre, y + s(4), t.Width + s(16), s(22));
                Dessin.Remplir(g, Charte.Nuit700, pastille, s(11));
                Texte(g, profil, petite, Charte.VertClair, pastille.X + s(8), pastille.Y + s(4));
                if (_alerteDisque != null)
                {
                    Size a = TextRenderer.MeasureText(_alerteDisque, petite);
                    _pastilleDisque = new RectangleF(pastille.Right + s(8), y + s(4), a.Width + s(16), s(22));
                    Dessin.Remplir(g, Charte.Nuit700, _pastilleDisque, s(11));
                    Texte(g, _alerteDisque, petite, Charte.AmbreTexte, _pastilleDisque.X + s(8), _pastilleDisque.Y + s(4));
                }
            }

            // Interrupteur du mode automatique, à droite ; tout le libellé est cliquable.
            float droite = x + largeur;
            _interrupteur = new RectangleF(droite - s(170), y, s(170), s(28));
            RectangleF rail = new RectangleF(droite - s(40), y + s(5), s(40), s(22));
            Dessin.Remplir(g, _reglages.ModeAuto ? Charte.Vert : Charte.Nuit700, rail, s(11));
            float r = s(8), cx = _reglages.ModeAuto ? rail.Right - s(11) : rail.X + s(11);
            using (Brush blanc = new SolidBrush(Color.White)) g.FillEllipse(blanc, cx - r, rail.Y + s(3), 2 * r, 2 * r);
            if (_focusInterrupteur) Dessin.Contour(g, Charte.VertClair, RectangleF.Inflate(_interrupteur, s(2), s(2)), s(8), s(2));
            Font police = Polices.Normale(9.5f);
            Texte(g, "Mode automatique", police, Charte.TexteSecond, droite - s(170), y + s(7));
        }

        private void DessinerEtat(Graphics g, EtatMemoire e, float x, float y, Func<float, float> s)
        {
            string phrase = !_reglages.ModeAuto ? "Le hibou dort : mode automatique coupé"
                : e.Niveau >= 2 ? "Le hibou s'alarme"
                : e.Niveau == 1 ? "Le hibou est attentif"
                : "Le hibou veille";
            Font titre = Polices.Grasse(13f);
            Texte(g, phrase, titre, Charte.Texte, x, y);
            Font police = Polices.Normale(10f);
            {
                Ligne(g, police, Charte.Niveau(e.NiveauRam), "RAM libre : " + Format.Go(e.DisponibleOctets)
                    + " sur " + Format.Go(e.TotalPhysiqueOctets), x, y + s(38), s);
                Ligne(g, police, Charte.Niveau(e.NiveauCommit), "Mémoire engagée : " + Format.Go(e.CommitOctets)
                    + " sur " + Format.Go(e.LimiteCommitOctets), x, y + s(62), s);
                // Le terme de Windows ne parle pas à un non-technicien : une phrase dit ce qu'il mesure
                // et pourquoi il compte (retour de Cédric, 0.9.1). Lignes resserrées pour tenir dans la carte.
                Font petite = Polices.Normale(8.5f);
                Texte(g, "Ce que les applis ont réservé. À 100 %, Windows refuse et une appli peut planter.",
                    petite, Charte.TexteSecond, x + s(18), y + s(81));
                Ligne(g, police, Charte.Nuit600, "Processeur : " + _processeur + " %", x, y + s(104), s);
                // Mémoire en alerte : sa cause. Mémoire au vert mais PC qui rame : ce qui sature à la place.
                string cause = e.Cause ?? _annonceDiagnostic();
                if (cause != null) Texte(g, cause, police, e.Niveau >= 2 ? Charte.RougeClair : Charte.AmbreTexte, x, y + s(130));
            }
        }

        private static void Ligne(Graphics g, Font police, Color pastille, string texte, float x, float y, Func<float, float> s)
        {
            using (Brush b = new SolidBrush(pastille)) g.FillEllipse(b, x, y + s(6), s(9), s(9));
            Texte(g, texte, police, Charte.TexteSecond, x + s(18), y);
        }

        private void DessinerApplis(Graphics g, RectangleF carte, Func<float, float> s)
        {
            Dessin.Carte(g, carte, s(12));
            Texte(g, "Ce qui pèse", Polices.Grasse(10.5f), Charte.Texte, carte.X + s(16), carte.Y + s(14));
            List<GroupeProcessus> applis = (_groupes() ?? new List<GroupeProcessus>()).Take(NB_APPLIS).ToList();
            float y = carte.Y + s(44);
            Font police = Polices.Normale(9.5f);
            using (Pen filet = new Pen(Charte.Nuit700))
                foreach (GroupeProcessus a in applis)
                {
                    string detail = Format.Go(a.PriveeOctets) + " · " + (a.Inactivite.TotalMinutes < 1 ? "actif" : Format.Duree(a.Inactivite));
                    TextRenderer.DrawText(g, a.Libelle, police, Rectangle.Round(new RectangleF(carte.X + s(16), y, carte.Width * 0.55f, s(20))),
                        Charte.Texte, TextFormatFlags.EndEllipsis | TextFormatFlags.NoPadding);
                    Size t = TextRenderer.MeasureText(detail, police);
                    Texte(g, detail, police, Charte.TexteSecond, carte.Right - s(16) - t.Width, y);
                    y += s(26);
                    if (a != applis.Last()) g.DrawLine(filet, carte.X + s(16), y - s(4), carte.Right - s(16), y - s(4));
                }
        }

        private void DessinerGains(Graphics g, RectangleF carte, Func<float, float> s)
        {
            Dessin.Carte(g, carte, s(12));
            Texte(g, "Aujourd'hui", Polices.Grasse(10.5f), Charte.Texte, carte.X + s(16), carte.Y + s(14));
            Font grande = Polices.Grasse(20f);
            Texte(g, Format.Go(Math.Max(0, _durable)), grande, Charte.OrTexte, carte.X + s(16), carte.Y + s(44));
            Font police = Polices.Normale(9.5f);
            {
                Texte(g, "rendus durablement", police, Charte.TexteSecond, carte.X + s(16), carte.Y + s(86));
                Texte(g, Format.Go(_temporaire) + " dégonflés, temporaires", police, Charte.TexteSecond, carte.X + s(16), carte.Y + s(112));
            }
        }

        private void DessinerActions(Graphics g, RectangleF carte, Func<float, float> s)
        {
            Dessin.Carte(g, carte, s(12));
            Texte(g, "Dernières actions", Polices.Grasse(10.5f), Charte.Texte, carte.X + s(16), carte.Y + s(14));
            Font police = Polices.Normale(9.5f);
            {
                if (_actions.Length == 0)
                {
                    Texte(g, "Rien à signaler, le hibou veille.", police, Charte.TexteSecond, carte.X + s(16), carte.Y + s(44));
                    return;
                }
                float y = carte.Y + s(44);
                foreach (string ligne in _actions)
                {
                    // Fenêtre bornée à l'écran (portable à 150 %) : la carte rétrécit, on montre ce qui tient.
                    if (y + s(20) > carte.Bottom - s(8)) break;
                    // « 2026-11-14 10:54:03  Libéré        ComfyUI : … » : l'heure, puis le reste resserré.
                    string heure = ligne.Length >= 16 ? ligne.Substring(11, 5) : "";
                    string texte = ligne.Length > 21 ? Regex.Replace(ligne.Substring(21).Trim(), @"\s{2,}", " ") : ligne;
                    Texte(g, heure, police, Charte.TexteSecond, carte.X + s(16), y);
                    TextRenderer.DrawText(g, texte, police, Rectangle.Round(new RectangleF(carte.X + s(64), y, carte.Width - s(80), s(20))),
                        Charte.Texte, TextFormatFlags.EndEllipsis | TextFormatFlags.NoPadding);
                    y += s(24);
                }
            }
        }

        private static void Texte(Graphics g, string texte, Font police, Color couleur, float x, float y)
        {
            TextRenderer.DrawText(g, texte, police, new Point((int)x, (int)y), couleur, TextFormatFlags.NoPadding);
        }
    }
}
