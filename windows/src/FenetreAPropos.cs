// Fenêtre « À propos », même structure que celle de PodAdmin : logo, nom,
// version, description, éditeur et contact, mention légale.
// Le logo du studio est embarqué dans l'exe (voir construire.cmd), en version
// claire ou sombre selon le thème de Windows.

using System;
using System.Diagnostics;
using System.Drawing;
using System.Reflection;
using System.Windows.Forms;

namespace RamWatch
{
    internal sealed class FenetreAPropos : Form
    {
        private const int LARGEUR = 400;
        private const int LARGEUR_LOGO = 260;
        private const string SITE = "https://icareetdedale.fr";
        private const string COURRIEL = "icareetdedale.studio@gmail.com";
        private const int DWMWA_USE_IMMERSIVE_DARK_MODE = 20;

        private readonly Theme.Palette _palette = Theme.Courante();
        private readonly float _echelle;
        private readonly bool _estSombre;

        public FenetreAPropos()
        {
            Text = "À propos de RamWatch";
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); // le hibou, embarqué dans l'exe
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = _palette.Fond;
            ForeColor = _palette.Texte;
            _estSombre = _palette.Fond.GetBrightness() < 0.5f;
            using (Graphics g = CreateGraphics()) _echelle = g.DpiX / 96f;

            FlowLayoutPanel colonne = new FlowLayoutPanel
            {
                FlowDirection = FlowDirection.TopDown,
                WrapContents = false,
                AutoSize = true,
                Padding = new Padding(S(20), S(20), S(20), S(16))
            };
            int largeurUtile = S(LARGEUR - 40);

            Image logo = ChargerLogo();
            if (logo != null)
            {
                PictureBox image = new PictureBox
                {
                    Image = logo,
                    SizeMode = PictureBoxSizeMode.Zoom,
                    Size = new Size(S(LARGEUR_LOGO), S(LARGEUR_LOGO) * logo.Height / logo.Width),
                    Margin = new Padding((largeurUtile - S(LARGEUR_LOGO)) / 2, 0, 0, S(10))
                };
                colonne.Controls.Add(image);
            }

            colonne.Controls.Add(Ligne("RamWatch", new Font(Charte.POLICE_GRASSE, 20f), _palette.Texte, largeurUtile, 0));
            colonne.Controls.Add(Ligne("Version " + Programme.VERSION, new Font(Charte.POLICE, 9.5f), _palette.TexteSecondaire, largeurUtile, S(8)));
            colonne.Controls.Add(Ligne("Surveille la mémoire de Windows et la libère sans toucher à ce qui compte : "
                + "jeux, son, documents non enregistrés.", new Font(Charte.POLICE, 10f), _palette.Texte, largeurUtile, S(14)));

            colonne.Controls.Add(new Label { BackColor = _palette.Bordure, Height = 1, Width = largeurUtile - S(60), Margin = new Padding(S(30), 0, 0, S(12)) });

            colonne.Controls.Add(Ligne(Programme.EDITEUR, new Font(Charte.POLICE_GRASSE, 10f), _palette.Texte, largeurUtile, S(2)));
            colonne.Controls.Add(Lien("icareetdedale.fr", SITE, largeurUtile));
            colonne.Controls.Add(Lien(COURRIEL, "mailto:" + COURRIEL, largeurUtile));
            colonne.Controls.Add(Ligne("© 2026 " + Programme.EDITEUR + ", tous droits réservés",
                new Font(Charte.POLICE, 8.5f), _palette.TexteSecondaire, largeurUtile, 0));

            Controls.Add(colonne);
            AutoSize = true;
            AutoSizeMode = AutoSizeMode.GrowAndShrink;
        }

        private int S(float valeur) { return (int)(valeur * _echelle); }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            int sombre = _estSombre ? 1 : 0;
            Natif.DwmSetWindowAttribute(Handle, DWMWA_USE_IMMERSIVE_DARK_MODE, ref sombre, sizeof(int));
        }

        private Image ChargerLogo()
        {
            string ressource = _estSombre ? "logo-studio-sombre.png" : "logo-studio-clair.png";
            System.IO.Stream flux = Assembly.GetExecutingAssembly().GetManifestResourceStream(ressource);
            return flux == null ? null : Image.FromStream(flux); // absent si l'exe a été compilé sans assets
        }

        private static Label Ligne(string texte, Font police, Color couleur, int largeur, int margeBasse)
        {
            return new Label
            {
                Text = texte,
                Font = police,
                ForeColor = couleur,
                AutoSize = true,
                MaximumSize = new Size(largeur, 0),
                MinimumSize = new Size(largeur, 0),
                TextAlign = ContentAlignment.MiddleCenter,
                UseMnemonic = false, // sinon le « & » d'Icare & Dédale devient un raccourci clavier et disparaît
                Margin = new Padding(0, 0, 0, margeBasse)
            };
        }

        private LinkLabel Lien(string texte, string cible, int largeur)
        {
            LinkLabel lien = new LinkLabel
            {
                Text = texte,
                AutoSize = true,
                MinimumSize = new Size(largeur, 0),
                TextAlign = ContentAlignment.MiddleCenter,
                LinkColor = Dessin.Accent, // vert RamWatch, comme les liens des Réglages
                ActiveLinkColor = Dessin.Accent,
                LinkBehavior = LinkBehavior.HoverUnderline,
                UseMnemonic = false,
                Margin = new Padding(0, 0, 0, S(4))
            };
            lien.LinkClicked += delegate { Process.Start(cible); };
            return lien;
        }
    }
}
