// Grande fenêtre de RamWatch (0.9.0, charte « Veilleur de nuit », CHARTE_GRAPHIQUE.md).
//
// Un menu latéral (logo du hibou, rubriques) et une zone de page. Toutes les rubriques sont des
// pages dessinées ici (IPage), sauf À propos qui garde sa fenêtre (logo en grand, charte § 6).
// Tout est dessiné à la main, comme le panneau : pas de contrôles WinForms à habiller.

using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Linq;
using System.Windows.Forms;

namespace RamWatch
{
    internal sealed class FenetrePrincipale : Form
    {
        private const int LARGEUR = 1000, HAUTEUR = 660;      // en points à 96 ppp
        private const int LARGEUR_MENU = 190;
        private const int HAUTEUR_RUBRIQUE = 36;
        private const int TAILLE_LOGO = 36;            // logo sans tuile (0.9.0) : il remplit sa place
        private const int RAFRAICHISSEMENT_MS = 1000;
        private const string RUBRIQUE_NOUVELLE = "Disque", VERSION_NOUVELLE = "0.15.";   // mention « nouveau » au menu
        private const int IMAGE_MS = 33;                        // 30 images/s, seulement pendant une animation
        private const int DWMWA_USE_IMMERSIVE_DARK_MODE = 20;

        private sealed class Rubrique
        {
            public string Glyphe, Libelle;
            public string Page;          // page dessinée ici, ou null
            public Action Ouvrir;        // fenêtre existante à ouvrir (étape 1), ou null
            public bool EnBas;           // Réglages et À propos, en bas du menu
            public RectangleF Zone;
        }

        private readonly List<Rubrique> _rubriques = new List<Rubrique>();
        private readonly Dictionary<string, IPage> _pages = new Dictionary<string, IPage>();
        private readonly Timer _rafraichir = new Timer { Interval = RAFRAICHISSEMENT_MS };
        private readonly Timer _animation = new Timer { Interval = IMAGE_MS };
        private readonly float _echelle;
        private readonly Image _logo;
        private string _page = "Accueil";
        private Rubrique _survolee;

        private readonly Func<int> _nbConseils;

        /// <param name="pages">Pages par nom de rubrique : Accueil, Applis, Processeur, Bilan, Conseils, Journal, Réglages.</param>
        /// <param name="nbConseils">Nombre de conseils, affiché en pastille or sur la rubrique Conseils.</param>
        public FenetrePrincipale(IDictionary<string, IPage> pages, Func<int> nbConseils, Action ouvrirAPropos)
        {
            foreach (KeyValuePair<string, IPage> p in pages)
            {
                _pages[p.Key] = p.Value;
                PageDessinee dessinee = p.Value as PageDessinee;
                if (dessinee != null) dessinee.Hote = this; // ancre des menus déroulants (Réglages)
            }
            _nbConseils = nbConseils;
            Text = "RamWatch";
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Charte.Nuit900;
            DoubleBuffered = true;
            using (Graphics g = CreateGraphics()) _echelle = g.DpiX / 96f;
            ClientSize = new Size((int)S(LARGEUR), (int)S(HAUTEUR));
            // Un portable 1920 × 1080 réglé à 150 % n'offre que 1280 × 672 points : la fenêtre, barre de
            // titre comprise, serait plus haute que l'écran et impossible à réduire. On la borne à la zone
            // utile ; les pages qui défilent absorbent les quelques points manquants.
            Rectangle ecran = Screen.FromPoint(Cursor.Position).WorkingArea;
            Size = new Size(Math.Min(Width, ecran.Width), Math.Min(Height, ecran.Height));
            MinimumSize = Size; // la mise en page est prévue pour cette taille au moins
            // Logo sans tuile, posé directement sur le menu (charte § 6) ; l'icône de l'exe en secours.
            _logo = ChargerLogo();

            Ajouter("", "Accueil", "Accueil", null, false);
            Ajouter("", "Applis", "Applis", null, false);
            Ajouter("", "Processeur", "Processeur", null, false);
            Ajouter("", "Démarrage", "Démarrage", null, false);
            Ajouter("", "Disque", "Disque", null, false);
            Ajouter("", "Bilan", "Bilan", null, false);
            Ajouter("", "Conseils", "Conseils", null, false);
            Ajouter("", "Journal", "Journal", null, false);
            Ajouter("", "Réglages", "Réglages", null, true);
            Ajouter("", "À propos", null, ouvrirAPropos, true);

            _rafraichir.Tick += delegate { Actualiser(); };
            _animation.Tick += delegate { if (!Page.Animer()) _animation.Stop(); Invalidate(); };
        }

        private IPage Page { get { return _pages[_page]; } }

        private static Image ChargerLogo()
        {
            using (System.IO.Stream flux = System.Reflection.Assembly.GetExecutingAssembly().GetManifestResourceStream("ramwatch-menu.png"))
            {
                if (flux == null) return Icon.ExtractAssociatedIcon(Application.ExecutablePath).ToBitmap();
                // Copie : une image GDI+ lue dans un flux a besoin du flux tant qu'elle vit.
                using (Image source = Image.FromStream(flux)) return new Bitmap(source);
            }
        }

        /// <summary>Montre une page (menu de l'icône, boutons du panneau).</summary>
        public void Montrer(string page)
        {
            if (!_pages.ContainsKey(page)) return;
            _page = page;
            RejouerAccueil();
            Actualiser();
        }

        // À chaque arrivée sur l'Accueil, ses jauges se remplissent depuis zéro (animation de 0.13.0).
        private void RejouerAccueil()
        {
            PageAccueil accueil = Page as PageAccueil;
            if (accueil != null) accueil.Rejouer();
        }

        private void Ajouter(string glyphe, string libelle, string page, Action ouvrir, bool enBas)
        {
            _rubriques.Add(new Rubrique { Glyphe = glyphe, Libelle = libelle, Page = page, Ouvrir = ouvrir, EnBas = enBas });
        }

        private float S(float valeur) { return valeur * _echelle; }

        /// <summary>Relit les données et relance l'animation si une valeur a bougé.</summary>
        public void Actualiser()
        {
            // Toutes les pages : une fermeture lancée depuis Applis doit être suivie même si l'on
            // est passé sur une autre page entre-temps.
            bool animer = false;
            foreach (KeyValuePair<string, IPage> p in _pages)
                if (p.Value.Actualiser() && p.Key == _page) animer = true;
            if (animer) _animation.Start();
            if (Visible) Invalidate();
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            BarreDeTitre();
            int arrondi = Natif.DWMWCP_ROUND;
            Natif.DwmSetWindowAttribute(Handle, Natif.DWMWA_WINDOW_CORNER_PREFERENCE, ref arrondi, sizeof(int));
        }

        /// <summary>Le thème vient de changer (Réglages ou Windows) : fond, barre de titre, tout redessiner.</summary>
        public void AppliquerTheme()
        {
            BackColor = Charte.Nuit900;
            if (IsHandleCreated) BarreDeTitre();
            Invalidate();
        }

        // Barre de titre sombre ou claire selon le thème (attribut DWM 20, Windows 10 2004 et plus).
        private void BarreDeTitre()
        {
            int sombre = Charte.Clair ? 0 : 1;
            Natif.DwmSetWindowAttribute(Handle, DWMWA_USE_IMMERSIVE_DARK_MODE, ref sombre, sizeof(int));
        }

        protected override void OnVisibleChanged(EventArgs e)
        {
            base.OnVisibleChanged(e);
            if (Visible) { RejouerAccueil(); Actualiser(); _rafraichir.Start(); }
            else
            {
                _animation.Stop();
                // Cachée pendant une fermeture suivie : on garde le minuteur pour en noter l'issue.
                if (!_pages.Values.Any(p => p.Occupee)) _rafraichir.Stop();
            }
        }

        /// <summary>Vraiment à l'écran : visible et pas réduite dans la barre des tâches.</summary>
        public bool EstAffichee { get { return Visible && WindowState != FormWindowState.Minimized; } }

        protected override void OnResize(EventArgs e)
        {
            base.OnResize(e);
            // Réduite, la fenêtre reste « Visible » pour WinForms : sans ceci, elle relisait tout
            // chaque seconde et faisait relever les processus à chaque tour pour un écran invisible.
            if (_pages != null)
            {
                if (WindowState == FormWindowState.Minimized)
                {
                    _animation.Stop();
                    if (!_pages.Values.Any(p => p.Occupee)) _rafraichir.Stop(); // fermeture suivie : on garde
                }
                else if (Visible && !_rafraichir.Enabled) { Actualiser(); _rafraichir.Start(); }
            }
            Invalidate();
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing) { _rafraichir.Dispose(); _animation.Dispose(); _logo.Dispose(); }
            base.Dispose(disposing);
        }

        // --- Dessin ------------------------------------------------------------

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
            DessinerMenu(g);

            RectangleF zone = new RectangleF(S(LARGEUR_MENU), 0, ClientSize.Width - S(LARGEUR_MENU), ClientSize.Height);
            Page.Dessiner(g, zone, _echelle);
        }

        private void DessinerMenu(Graphics g)
        {
            using (Brush fond = new SolidBrush(Charte.Nuit950)) g.FillRectangle(fond, 0, 0, S(LARGEUR_MENU), ClientSize.Height);

            // Logo du hibou et nom, en haut du menu (charte § 6).
            g.InterpolationMode = InterpolationMode.HighQualityBicubic;
            g.DrawImage(_logo, S(14), S(14), S(TAILLE_LOGO), S(TAILLE_LOGO));
            Font nom = Polices.Grasse(12f);
            TextRenderer.DrawText(g, "RamWatch", nom, new Point((int)S(56), (int)S(22)), Charte.Texte, TextFormatFlags.NoPadding);

            float y = S(68);
            float yBas = ClientSize.Height - S(14) - 2 * S(HAUTEUR_RUBRIQUE);
            foreach (Rubrique r in _rubriques)
            {
                float haut = r.EnBas ? yBas : y;
                r.Zone = new RectangleF(S(10), haut, S(LARGEUR_MENU - 20), S(HAUTEUR_RUBRIQUE));
                if (r.EnBas) yBas += S(HAUTEUR_RUBRIQUE); else y += S(HAUTEUR_RUBRIQUE + 2);
                DessinerRubrique(g, r);
            }
        }

        private void DessinerRubrique(Graphics g, Rubrique r)
        {
            bool active = r.Page != null && r.Page == _page;
            if (active || r == _survolee) Dessin.Remplir(g, active ? Charte.Nuit800 : Charte.Nuit600, r.Zone, S(6));
            if (active)
                using (Brush filet = new SolidBrush(Charte.Or)) g.FillRectangle(filet, r.Zone.X, r.Zone.Y + S(8), S(3), r.Zone.Height - S(16));

            // Pastille de compteur sur Conseils (charte § 7) : fond or, texte Nuit 950.
            int nb = r.Page == "Conseils" ? _nbConseils() : 0;
            if (nb > 0)
            {
                Font petite = Polices.Grasse(8f);
                RectangleF pastille = new RectangleF(r.Zone.Right - S(34), r.Zone.Y + S(9), S(22), S(18));
                Dessin.Remplir(g, Charte.Or, pastille, S(9));
                TextRenderer.DrawText(g, nb.ToString(), petite, Rectangle.Round(pastille), Charte.EncreAplat,
                    TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding);
            }

            // « nouveau » sur la rubrique ajoutée récemment, le temps de deux versions (charte : Vert clair).
            if (r.Page == RUBRIQUE_NOUVELLE && Programme.VERSION.StartsWith(VERSION_NOUVELLE))
            {
                Font petite = Polices.Normale(7.5f);
                int largeur = TextRenderer.MeasureText("nouveau", petite).Width;
                TextRenderer.DrawText(g, "nouveau", petite, new Point((int)(r.Zone.Right - S(8) - largeur), (int)(r.Zone.Y + S(12))),
                    Charte.VertClair, TextFormatFlags.NoPadding);
            }

            Font icone = Polices.Icones(11f);
            TextRenderer.DrawText(g, r.Glyphe, icone, new Point((int)(r.Zone.X + S(14)), (int)(r.Zone.Y + S(10))),
                active ? Charte.OrTexte : Charte.TexteSecond, TextFormatFlags.NoPadding);
            Font texte = Polices.Normale(10f);
            TextRenderer.DrawText(g, r.Libelle, texte, new Point((int)(r.Zone.X + S(42)), (int)(r.Zone.Y + S(9))),
                active ? Charte.Texte : Charte.TexteSecond, TextFormatFlags.NoPadding);
        }


        // --- Souris ------------------------------------------------------------

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            Rubrique sous = _rubriques.Find(r => r.Zone.Contains(e.Location));
            Cursor = sous != null || Page.EstCliquable(e.Location) ? Cursors.Hand : Cursors.Default;
            bool pageChange = Page.Survoler(e.Location);
            if (sous == _survolee && !pageChange) return;
            _survolee = sous;
            Invalidate();
        }

        // Clavier : Ctrl+Tab (ou Ctrl+Page suivante) change de page ; Tab, Entrée et Espace vont à la
        // page ; flèches et Page précédente / suivante font défiler. Sans contrôle WinForms dans la
        // fenêtre, ces touches arrivent ici avant d'être prises pour la navigation entre contrôles.
        protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
        {
            if (keyData == (Keys.Control | Keys.Tab) || keyData == (Keys.Control | Keys.PageDown)) { ChangerDePage(1); return true; }
            if (keyData == (Keys.Control | Keys.Shift | Keys.Tab) || keyData == (Keys.Control | Keys.PageUp)) { ChangerDePage(-1); return true; }
            if (Page.Touche(keyData)) { Actualiser(); return true; }
            int cran = keyData == Keys.Down ? -120 : keyData == Keys.Up ? 120 : keyData == Keys.PageDown ? -360 : keyData == Keys.PageUp ? 360 : 0;
            if (cran != 0) { if (Page.Molette(cran)) Invalidate(); return true; }
            return base.ProcessCmdKey(ref msg, keyData);
        }

        private void ChangerDePage(int pas)
        {
            List<Rubrique> pages = _rubriques.FindAll(r => r.Page != null);
            int i = pages.FindIndex(r => r.Page == _page);
            Montrer(pages[(i + pas + pages.Count) % pages.Count].Page);
        }

        protected override void OnMouseWheel(MouseEventArgs e)
        {
            base.OnMouseWheel(e);
            if (Page.Molette(e.Delta)) Invalidate();
        }

        protected override void OnMouseLeave(EventArgs e)
        {
            base.OnMouseLeave(e);
            _survolee = null;
            Page.Survoler(new Point(-1, -1));
            Invalidate();
        }

        protected override void OnMouseClick(MouseEventArgs e)
        {
            base.OnMouseClick(e);
            Rubrique r = _rubriques.Find(x => x.Zone.Contains(e.Location));
            if (r != null)
            {
                if (r.Ouvrir != null) { r.Ouvrir(); return; }
                _page = r.Page;
                Actualiser();
                return;
            }
            if (Page.Clic(e.Location)) Actualiser();
        }
    }
}
