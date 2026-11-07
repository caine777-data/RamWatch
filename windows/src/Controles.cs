// Contrôles maison de RamWatch, dessinés dans le style du panneau (refonte 0.5.0) :
// interrupteur, champ « − valeur + », puce arrondie et carte de section.
//
// Les contrôles Windows standard (CheckBox, NumericUpDown) gardent l'allure de Windows 7
// en mode sombre. Ceux-ci restent de vrais contrôles : ils prennent le focus, se pilotent
// au clavier (Tab, Espace, flèches) et annoncent leur rôle aux lecteurs d'écran.

using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;

namespace RamWatch
{
    /// <summary>Outils de dessin partagés par les contrôles maison.</summary>
    internal static class Dessin
    {
        public static readonly Color Accent = Color.FromArgb(0x1D, 0x9E, 0x75);

        public static GraphicsPath Arrondi(RectangleF r, float rayon)
        {
            rayon = Math.Max(0.5f, Math.Min(rayon, Math.Min(r.Width, r.Height) / 2));
            float d = rayon * 2;
            GraphicsPath forme = new GraphicsPath();
            forme.AddArc(r.X, r.Y, d, d, 180, 90);
            forme.AddArc(r.Right - d, r.Y, d, d, 270, 90);
            forme.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            forme.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            forme.CloseFigure();
            return forme;
        }

        public static void Remplir(Graphics g, Color couleur, RectangleF zone, float rayon)
        {
            using (GraphicsPath forme = Arrondi(zone, rayon))
            using (Brush pinceau = new SolidBrush(couleur)) g.FillPath(pinceau, forme);
        }

        public static void Contour(Graphics g, Color couleur, RectangleF zone, float rayon, float epaisseur)
        {
            using (GraphicsPath forme = Arrondi(zone, rayon))
            using (Pen stylo = new Pen(couleur, epaisseur)) g.DrawPath(stylo, forme);
        }
    }

    /// <summary>Base : double tampon, fond du parent, échelle et palette.</summary>
    internal abstract class ControleMaison : Control
    {
        protected readonly float Echelle;
        protected readonly Theme.Palette Palette;

        protected ControleMaison(float echelle, Theme.Palette palette)
        {
            Echelle = echelle;
            Palette = palette;
            SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer
                | ControlStyles.ResizeRedraw | ControlStyles.SupportsTransparentBackColor, true);
            BackColor = Color.Transparent;
        }

        protected float S(float valeur) { return valeur * Echelle; }

        protected bool Survole { get; private set; }

        protected override void OnMouseEnter(EventArgs e) { base.OnMouseEnter(e); Survole = true; Invalidate(); }
        protected override void OnMouseLeave(EventArgs e) { base.OnMouseLeave(e); Survole = false; Invalidate(); }
        protected override void OnGotFocus(EventArgs e) { base.OnGotFocus(e); Invalidate(); }
        protected override void OnLostFocus(EventArgs e) { base.OnLostFocus(e); Invalidate(); }

        // Anneau de focus discret, visible seulement au clavier : on sait où l'on est en tabulant.
        protected void DessinerFocus(Graphics g, RectangleF zone, float rayon)
        {
            if (Focused && ShowFocusCues) Dessin.Contour(g, Dessin.Accent, zone, rayon, S(1.5f));
        }
    }

    /// <summary>Interrupteur avec libellé et, au besoin, une phrase d'explication dessous.</summary>
    internal sealed class Interrupteur : ControleMaison
    {
        private readonly string _description;
        private readonly Font _policeDescription;
        private bool _active;

        public event EventHandler ChangementEtat;

        public Interrupteur(string texte, string description, bool active, int largeur, float echelle, Theme.Palette palette)
            : base(echelle, palette)
        {
            Text = texte;
            _description = description;
            _active = active;
            _policeDescription = new Font("Segoe UI", 8.5f);
            Font = new Font("Segoe UI", 10f);
            TabStop = true;
            Cursor = Cursors.Hand;
            AccessibleRole = AccessibleRole.CheckButton;
            AccessibleName = texte;
            Size = new Size(largeur, (int)S(description == null ? 34 : 50));
        }

        public bool Active
        {
            get { return _active; }
            set
            {
                if (_active == value) return;
                _active = value;
                Invalidate();
                EventHandler abonnes = ChangementEtat;
                if (abonnes != null) abonnes(this, EventArgs.Empty);
            }
        }

        protected override void OnClick(EventArgs e) { base.OnClick(e); Focus(); Active = !Active; }

        protected override void OnKeyDown(KeyEventArgs e)
        {
            base.OnKeyDown(e);
            if (e.KeyCode == Keys.Space || e.KeyCode == Keys.Enter) Active = !Active;
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            RectangleF rail = new RectangleF(S(2), S(7), S(40), S(22));
            Color fond = _active ? Dessin.Accent : (Survole ? Palette.TexteSecondaire : Palette.Bordure);
            Dessin.Remplir(g, fond, rail, rail.Height / 2);
            float rayon = S(8);
            float cx = _active ? rail.Right - S(11) : rail.X + S(11);
            using (Brush curseur = new SolidBrush(Color.White)) g.FillEllipse(curseur, cx - rayon, rail.Y + S(3), 2 * rayon, 2 * rayon);
            DessinerFocus(g, RectangleF.Inflate(rail, S(2), S(2)), rail.Height / 2 + S(2));

            float x = S(56);
            TextRenderer.DrawText(g, Text, Font, new Point((int)x, (int)S(8)), Palette.Texte, TextFormatFlags.NoPadding);
            if (_description != null)
                TextRenderer.DrawText(g, _description, _policeDescription,
                    new Rectangle((int)x, (int)S(29), Width - (int)x, (int)S(18)), Palette.TexteSecondaire,
                    TextFormatFlags.NoPadding | TextFormatFlags.EndEllipsis);
        }
    }

    /// <summary>Champ numérique « − valeur + » : clic, clic maintenu, molette et flèches du clavier.</summary>
    internal sealed class PasAPas : ControleMaison
    {
        private const int LARGEUR_BOUTON = 22;
        private const int DELAI_REPETITION_MS = 400;
        private const int CADENCE_REPETITION_MS = 70;

        private readonly int _min, _max;
        private readonly Timer _repetition = new Timer();
        private int _valeur;
        private int _sensMaintenu;
        private int _zoneSurvolee; // -1 moins, 0 valeur, +1 plus

        public event EventHandler ChangementValeur;

        public PasAPas(int min, int max, int valeur, int largeur, float echelle, Theme.Palette palette)
            : base(echelle, palette)
        {
            _min = min;
            _max = max;
            _valeur = Math.Max(min, Math.Min(max, valeur));
            Font = new Font("Segoe UI Semibold", 10f);
            TabStop = true;
            AccessibleRole = AccessibleRole.SpinButton;
            Size = new Size(largeur, (int)S(30));
            _repetition.Tick += delegate { _repetition.Interval = CADENCE_REPETITION_MS; Ajuster(_sensMaintenu); };
        }

        public int Valeur
        {
            get { return _valeur; }
            set
            {
                int borne = Math.Max(_min, Math.Min(_max, value));
                if (borne == _valeur) return;
                _valeur = borne;
                AccessibleDescription = borne.ToString();
                Invalidate();
                EventHandler abonnes = ChangementValeur;
                if (abonnes != null) abonnes(this, EventArgs.Empty);
            }
        }

        /// <summary>Met à jour l'affichage sans signaler de changement (correction faite par le programme).</summary>
        public void Afficher(int valeur)
        {
            _valeur = Math.Max(_min, Math.Min(_max, valeur));
            Invalidate();
        }

        private void Ajuster(int sens) { Valeur = _valeur + sens; }

        private int ZoneSous(Point p)
        {
            if (p.X < S(LARGEUR_BOUTON)) return -1;
            if (p.X > Width - S(LARGEUR_BOUTON)) return 1;
            return 0;
        }

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            int zone = ZoneSous(e.Location);
            Cursor = zone == 0 ? Cursors.Default : Cursors.Hand;
            if (zone != _zoneSurvolee) { _zoneSurvolee = zone; Invalidate(); }
        }

        protected override void OnMouseDown(MouseEventArgs e)
        {
            base.OnMouseDown(e);
            Focus();
            _sensMaintenu = ZoneSous(e.Location);
            if (_sensMaintenu == 0) return;
            Ajuster(_sensMaintenu);
            // Clic maintenu : la valeur défile, comme sur un champ numérique de Windows.
            _repetition.Interval = DELAI_REPETITION_MS;
            _repetition.Start();
        }

        protected override void OnMouseUp(MouseEventArgs e) { base.OnMouseUp(e); _repetition.Stop(); }

        protected override void OnMouseWheel(MouseEventArgs e) { base.OnMouseWheel(e); Ajuster(Math.Sign(e.Delta)); }

        protected override bool IsInputKey(Keys touche) { return touche == Keys.Up || touche == Keys.Down || base.IsInputKey(touche); }

        protected override void OnKeyDown(KeyEventArgs e)
        {
            base.OnKeyDown(e);
            if (e.KeyCode == Keys.Up || e.KeyCode == Keys.Right) Ajuster(1);
            if (e.KeyCode == Keys.Down || e.KeyCode == Keys.Left) Ajuster(-1);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            RectangleF cadre = new RectangleF(S(1), S(1), Width - S(2), Height - S(2));
            Dessin.Remplir(g, Palette.Fond, cadre, S(8));
            Dessin.Contour(g, Focused ? Dessin.Accent : Palette.Bordure, cadre, S(8), S(1));

            float l = S(LARGEUR_BOUTON);
            if (_zoneSurvolee == -1) Dessin.Remplir(g, Palette.Survol, new RectangleF(cadre.X + S(2), cadre.Y + S(2), l - S(2), cadre.Height - S(4)), S(6));
            if (_zoneSurvolee == 1) Dessin.Remplir(g, Palette.Survol, new RectangleF(cadre.Right - l, cadre.Y + S(2), l - S(2), cadre.Height - S(4)), S(6));

            TextFormatFlags centre = TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding;
            Color signes = Palette.TexteSecondaire;
            TextRenderer.DrawText(g, "−", Font, new Rectangle(0, 0, (int)l, Height), _valeur > _min ? signes : Palette.Bordure, centre);
            TextRenderer.DrawText(g, "+", Font, new Rectangle(Width - (int)l, 0, (int)l, Height), _valeur < _max ? signes : Palette.Bordure, centre);
            TextRenderer.DrawText(g, _valeur.ToString(), Font, new Rectangle((int)l, 0, Width - 2 * (int)l, Height), Palette.Texte, centre);
        }
    }

    /// <summary>Puce arrondie : une appli d'une liste (avec ✕ pour la retirer) ou « + Ajouter ».</summary>
    internal sealed class Puce : ControleMaison
    {
        private readonly bool _estAjout;
        private readonly Font _policeIcone;

        public Puce(string texte, bool estAjout, float echelle, Theme.Palette palette, Font policeIcones)
            : base(echelle, palette)
        {
            Text = texte;
            _estAjout = estAjout;
            _policeIcone = policeIcones;
            Font = new Font("Segoe UI", 9f);
            TabStop = true;
            Cursor = Cursors.Hand;
            AccessibleRole = AccessibleRole.PushButton;
            AccessibleName = estAjout ? texte : "Retirer " + texte;
            int largeurTexte = TextRenderer.MeasureText(texte, Font, Size.Empty, TextFormatFlags.NoPadding).Width;
            Size = new Size(largeurTexte + (int)S(estAjout ? 26 : 44), (int)S(30));
            Margin = new Padding(0, 0, (int)S(6), (int)S(6));
        }

        protected override void OnKeyDown(KeyEventArgs e)
        {
            base.OnKeyDown(e);
            if (e.KeyCode == Keys.Space || e.KeyCode == Keys.Enter) OnClick(EventArgs.Empty);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            RectangleF zone = new RectangleF(S(1), S(1), Width - S(2), Height - S(2));
            float rayon = zone.Height / 2;
            if (_estAjout)
            {
                if (Survole) Dessin.Remplir(g, Palette.Fond, zone, rayon);
                Dessin.Contour(g, Dessin.Accent, zone, rayon, S(1));
            }
            else Dessin.Remplir(g, Survole ? Palette.Bordure : Palette.Fond, zone, rayon);
            DessinerFocus(g, zone, rayon);

            TextFormatFlags centreV = TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding;
            Color encre = _estAjout ? Dessin.Accent : Palette.Texte;
            TextRenderer.DrawText(g, Text, Font, new Rectangle((int)S(13), 0, Width, Height), encre, centreV);
            if (!_estAjout)
                TextRenderer.DrawText(g, Glyphes.Fermer, _policeIcone, new Rectangle(Width - (int)S(26), 0, (int)S(16), Height),
                    Survole ? Palette.Texte : Palette.TexteSecondaire, centreV | TextFormatFlags.HorizontalCenter);
        }
    }

    /// <summary>Carte de section : fond arrondi un ton au-dessus de la fenêtre, contenu empilé.</summary>
    internal sealed class Carte : FlowLayoutPanel
    {
        private readonly float _rayon;
        private readonly Color _fondFenetre;

        public Carte(int largeur, float echelle, Theme.Palette palette)
        {
            _rayon = 12 * echelle;
            _fondFenetre = palette.Fond;
            BackColor = palette.Survol;
            FlowDirection = FlowDirection.TopDown;
            WrapContents = false;
            AutoSize = true;
            AutoSizeMode = AutoSizeMode.GrowAndShrink;
            MinimumSize = new Size(largeur, 0);
            MaximumSize = new Size(largeur, 0);
            int marge = (int)(14 * echelle);
            Padding = new Padding(marge, (int)(10 * echelle), marge, (int)(10 * echelle));
            Margin = new Padding(0, 0, 0, (int)(12 * echelle));
            DoubleBuffered = true;
        }

        // Coins arrondis : on repeint d'abord avec la couleur de la fenêtre, puis la carte.
        protected override void OnPaintBackground(PaintEventArgs e)
        {
            e.Graphics.Clear(_fondFenetre);
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            Dessin.Remplir(e.Graphics, BackColor, new RectangleF(0, 0, Width - 1, Height - 1), _rayon);
        }
    }
}
