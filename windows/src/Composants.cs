// Composants de la charte « Veilleur de nuit » (CHARTE_GRAPHIQUE.md § 7), dessinés à la main,
// et socle commun des pages de la grande fenêtre.
//
// Une page enregistre pendant son dessin les zones cliquables qu'elle vient de tracer (boutons,
// rangées, en-têtes de colonne). Le survol et le clic se décident sur ces zones : ce qui est
// cliquable est exactement ce qui est visible, sans deuxième calcul de mise en page à tenir à jour.

using System;
using System.Collections.Generic;
using System.Drawing;
using System.Windows.Forms;

namespace RamWatch
{
    /// <summary>Une page de la grande fenêtre.</summary>
    internal interface IPage
    {
        /// <summary>Relit les données (chaque seconde) ; vrai si une animation doit tourner.</summary>
        bool Actualiser();
        /// <summary>Une image d'animation ; vrai tant que quelque chose bouge.</summary>
        bool Animer();
        void Dessiner(Graphics g, RectangleF zone, float echelle);
        bool EstCliquable(Point p);
        /// <summary>Clic dans la page ; vrai s'il faut redessiner.</summary>
        bool Clic(Point p);
        /// <summary>La souris bouge ; vrai si l'élément survolé a changé.</summary>
        bool Survoler(Point p);
        /// <summary>Molette ; vrai s'il faut redessiner.</summary>
        bool Molette(int delta);
        /// <summary>Touche du clavier (Tab, Maj+Tab, Entrée, Espace) ; vrai si la page l'a traitée.</summary>
        bool Touche(Keys touche);
        /// <summary>Vrai tant qu'une action suivie est en cours (fermeture) : la fenêtre garde alors
        /// son minuteur même cachée, pour en noter l'issue.</summary>
        bool Occupee { get; }
    }

    /// <summary>Socle des pages dessinées : zones cliquables et survol.</summary>
    internal abstract class PageDessinee : IPage
    {
        private sealed class Zone
        {
            public string Id;
            public RectangleF Rect;
            public Action Clic;
        }

        private const int PAS_MOLETTE = 60;            // points défilés par cran de molette

        private readonly List<Zone> _zones = new List<Zone>();
        // Élément choisi au clavier, retenu par son identifiant : les zones sont recréées à chaque dessin.
        private string _focus;
        protected string Survol { get; private set; }  // identifiant de la zone sous la souris, ou null
        protected float Echelle { get; private set; }

        // Défilement vertical d'une partie de la page (contenu plus haut que la fenêtre).
        private float _defilement, _hauteurContenu, _hauteurVisible;
        private RectangleF? _visible;                  // zone qui défile pendant son dessin, sinon null

        /// <summary>Fenêtre qui porte la page : sert d'ancre aux menus déroulants.</summary>
        public Control Hote { get; set; }

        public abstract bool Actualiser();
        public virtual bool Animer() { return false; }
        public virtual bool Occupee { get { return false; } }

        public virtual bool Molette(int delta)
        {
            float maximum = Math.Max(0, _hauteurContenu - _hauteurVisible);
            float avant = _defilement;
            _defilement = Math.Max(0, Math.Min(maximum, _defilement - Math.Sign(delta) * S(PAS_MOLETTE)));
            return _defilement != avant;
        }

        /// <summary>Ouvre une zone qui défile : renvoie le haut du contenu, décalé du défilement.
        /// Tout ce qui est dessiné ensuite est coupé aux bords de la zone.</summary>
        protected float DebutDefilement(Graphics g, RectangleF visible)
        {
            _visible = visible;
            _hauteurVisible = visible.Height;
            g.SetClip(visible);
            return visible.Y - _defilement;
        }

        /// <summary>Ferme la zone qui défile ; basContenu : bas du dernier élément dessiné.</summary>
        protected void FinDefilement(Graphics g, float basContenu)
        {
            RectangleF visible = _visible.Value;
            _hauteurContenu = basContenu + _defilement - visible.Y;
            g.ResetClip();
            _visible = null;
            // Contenu raccourci (une liste vidée) : on ne reste pas défilé dans le vide.
            _defilement = Math.Max(0, Math.Min(_defilement, Math.Max(0, _hauteurContenu - _hauteurVisible)));
            if (_hauteurContenu <= _hauteurVisible) return;
            RectangleF piste = new RectangleF(visible.Right - S(6), visible.Y + S(4), S(4), visible.Height - S(8));
            Dessin.Remplir(g, Charte.Nuit700, piste, S(2));
            float part = _hauteurVisible / _hauteurContenu;
            Dessin.Remplir(g, Charte.Nuit600, new RectangleF(piste.X, piste.Y + piste.Height * _defilement / _hauteurContenu,
                piste.Width, Math.Max(S(16), piste.Height * part)), S(2));
        }

        protected void RevenirEnHaut() { _defilement = 0; }

        public void Dessiner(Graphics g, RectangleF zone, float echelle)
        {
            Echelle = echelle;
            _zones.Clear();
            DessinerPage(g, zone);
            // Anneau de focus clavier, vert clair, autour de l'élément choisi (s'il est visible).
            Zone choisie = _zones.Find(z => z.Id == _focus);
            if (choisie != null)
                Dessin.Contour(g, Charte.VertClair, RectangleF.Inflate(choisie.Rect, S(2), S(2)), S(8), S(2));
        }

        /// <summary>Tab et Maj+Tab parcourent les éléments cliquables dans l'ordre du dessin ;
        /// Entrée et Espace activent celui qui est choisi.</summary>
        public virtual bool Touche(Keys touche)
        {
            if (touche == Keys.Tab || touche == (Keys.Tab | Keys.Shift))
            {
                if (_zones.Count == 0) return false;
                int i = _zones.FindIndex(z => z.Id == _focus);
                int pas = touche == Keys.Tab ? 1 : -1;
                i = i < 0 ? (pas > 0 ? 0 : _zones.Count - 1) : (i + pas + _zones.Count) % _zones.Count;
                _focus = _zones[i].Id;
                return true;
            }
            if (touche == Keys.Enter || touche == Keys.Space)
            {
                Zone choisie = _zones.Find(z => z.Id == _focus);
                if (choisie == null) return false;
                choisie.Clic();
                return true;
            }
            return false;
        }

        protected abstract void DessinerPage(Graphics g, RectangleF zone);

        protected float S(float valeur) { return valeur * Echelle; }

        /// <summary>Déclare une zone cliquable tracée à l'instant.</summary>
        protected void Cliquable(string id, RectangleF rect, Action clic)
        {
            // Dans une zone qui défile, seule la partie visible d'un bouton répond au clic.
            if (_visible.HasValue) rect = RectangleF.Intersect(rect, _visible.Value);
            if (rect.Width <= 0 || rect.Height <= 0) return;
            _zones.Add(new Zone { Id = id, Rect = rect, Clic = clic });
        }

        private Zone Sous(Point p)
        {
            // La dernière zone tracée est au-dessus des autres (un bouton sur une rangée).
            for (int i = _zones.Count - 1; i >= 0; i--)
                if (_zones[i].Rect.Contains(p)) return _zones[i];
            return null;
        }

        public bool EstCliquable(Point p) { return Sous(p) != null; }

        public bool Clic(Point p)
        {
            Zone z = Sous(p);
            if (z == null) return false;
            _focus = null; // un clic à la souris efface l'anneau du clavier
            z.Clic();
            return true;
        }

        public bool Survoler(Point p)
        {
            Zone z = Sous(p);
            string id = z == null ? null : z.Id;
            if (id == Survol) return false;
            Survol = id;
            return true;
        }

        // --- Composants de la charte -------------------------------------------

        protected void Carte(Graphics g, RectangleF r, string titre)
        {
            Dessin.Remplir(g, Charte.Nuit800, r, S(12));
            if (titre == null) return;
            using (Font police = new Font(Charte.POLICE_GRASSE, 10.5f)) Texte(g, titre, police, Charte.Texte, r.X + S(16), r.Y + S(14));
        }

        /// <summary>Titre de page ; renvoie où commence ce qui le suit sur la ligne (sous-titre, pastille),
        /// mesuré sur le titre réel plutôt que placé à une distance fixe qui ne tient qu'avec une police.</summary>
        protected float TitrePage(Graphics g, string titre, float x, float y)
        {
            using (Font police = new Font(Charte.POLICE_GRASSE, 15f))
            {
                Texte(g, titre, police, Charte.Texte, x, y);
                return x + TextRenderer.MeasureText(titre, police).Width + S(16);
            }
        }

        /// <summary>Bouton de la charte ; renvoie sa largeur. Un seul bouton principal (vert) par vue.</summary>
        protected float Bouton(Graphics g, string id, string texte, float x, float y, bool principal, bool actif, Action clic)
        {
            using (Font police = new Font(Charte.POLICE, 9.5f))
            {
                Size t = TextRenderer.MeasureText(texte, police);
                RectangleF r = new RectangleF(x, y, t.Width + S(28), S(32));
                bool survole = actif && Survol == id;
                if (principal && actif) Dessin.Remplir(g, survole ? Charte.VertClair : Charte.Vert, r, S(8));
                else
                {
                    if (survole) Dessin.Remplir(g, Charte.Nuit600, r, S(8));
                    Dessin.Contour(g, Charte.Nuit700, RectangleF.Inflate(r, -S(0.5f), -S(0.5f)), S(8), S(1));
                }
                // Bouton vert : texte Nuit 950, jamais blanc (contraste 3,4, charte § 2).
                Color couleur = !actif ? Charte.TexteDiscret : principal ? Charte.Nuit950 : Charte.Texte;
                TextRenderer.DrawText(g, texte, police, Rectangle.Round(r), couleur,
                    TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding | TextFormatFlags.PreserveGraphicsClipping);
                if (actif) Cliquable(id, r, clic);
                return r.Width;
            }
        }

        /// <summary>Interrupteur de la charte (piste verte si actif, pastille blanche), avec son libellé à gauche.</summary>
        protected void Interrupteur(Graphics g, string id, string libelle, float droite, float y, bool actif, Action clic)
        {
            RectangleF tout = new RectangleF(droite - S(170), y, S(170), S(28));
            RectangleF rail = new RectangleF(droite - S(40), y + S(5), S(40), S(22));
            Dessin.Remplir(g, actif ? Charte.Vert : Charte.Nuit700, rail, S(11));
            float r = S(8), cx = actif ? rail.Right - S(11) : rail.X + S(11);
            using (Brush blanc = new SolidBrush(Color.White)) g.FillEllipse(blanc, cx - r, rail.Y + S(3), 2 * r, 2 * r);
            using (Font police = new Font(Charte.POLICE, 9.5f))
            {
                Size t = TextRenderer.MeasureText(libelle, police);
                Texte(g, libelle, police, Charte.TexteSecond, rail.X - S(10) - t.Width, y + S(7));
            }
            Cliquable(id, tout, clic);
        }

        /// <summary>Pastille de la charte (fond Nuit 700) ; renvoie sa largeur.</summary>
        protected float Pastille(Graphics g, string texte, float x, float y, Color couleur)
        {
            using (Font police = new Font(Charte.POLICE, 8.5f))
            {
                Size t = TextRenderer.MeasureText(texte, police);
                RectangleF r = new RectangleF(x, y, t.Width + S(16), S(22));
                Dessin.Remplir(g, Charte.Nuit700, r, S(11));
                Texte(g, texte, police, couleur, r.X + S(8), r.Y + S(4));
                return r.Width;
            }
        }

        protected static void Texte(Graphics g, string texte, Font police, Color couleur, float x, float y)
        {
            TextRenderer.DrawText(g, texte, police, new Point((int)x, (int)y), couleur, TextFormatFlags.NoPadding | TextFormatFlags.PreserveGraphicsClipping);
        }

        protected static void TexteADroite(Graphics g, string texte, Font police, Color couleur, float droite, float y)
        {
            Size t = TextRenderer.MeasureText(texte, police);
            TextRenderer.DrawText(g, texte, police, new Point((int)(droite - t.Width), (int)y), couleur, TextFormatFlags.NoPadding | TextFormatFlags.PreserveGraphicsClipping);
        }

        /// <summary>Texte sur une ligne, coupé par « … » s'il dépasse la largeur.</summary>
        protected static void TexteCoupe(Graphics g, string texte, Font police, Color couleur, RectangleF r)
        {
            TextRenderer.DrawText(g, texte, police, Rectangle.Round(r), couleur, TextFormatFlags.EndEllipsis | TextFormatFlags.NoPadding | TextFormatFlags.PreserveGraphicsClipping);
        }

        /// <summary>Écran vide (charte § 6) : le hibou en petit, qui veille, et une phrase dessous.</summary>
        protected void HibouVide(Graphics g, float cx, float y, string phrase)
        {
            DessinHibou.Dessiner(g, new PointF(cx, y + S(40)), S(0.45f), 0, 0, 0, 0, 0f, 0f);
            using (Font police = new Font(Charte.POLICE, 10f))
            {
                Size t = TextRenderer.MeasureText(phrase, police);
                Texte(g, phrase, police, Charte.TexteSecond, cx - t.Width / 2f, y + S(92));
            }
        }

        /// <summary>Hauteur d'un paragraphe une fois passé à la ligne dans la largeur donnée.</summary>
        protected static float HauteurParagraphe(Graphics g, string texte, Font police, float largeur)
        {
            return TextRenderer.MeasureText(g, texte, police, new Size((int)largeur, 0), TextFormatFlags.WordBreak | TextFormatFlags.NoPadding | TextFormatFlags.PreserveGraphicsClipping).Height;
        }

        /// <summary>Paragraphe qui passe à la ligne dans le rectangle donné.</summary>
        protected static void Paragraphe(Graphics g, string texte, Font police, Color couleur, RectangleF r)
        {
            TextRenderer.DrawText(g, texte, police, Rectangle.Round(r), couleur, TextFormatFlags.WordBreak | TextFormatFlags.NoPadding | TextFormatFlags.PreserveGraphicsClipping);
        }
    }
}
