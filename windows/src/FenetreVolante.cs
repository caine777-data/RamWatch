// Base commune des fenêtres de RamWatch (panneau et avis) : sans bordure,
// toujours au premier plan, coins arrondis de Windows 11, ombre portée,
// thème clair ou sombre, boutons dessinés à la main.
//
// Les dimensions sont données à 96 ppp puis multipliées par Echelle (méthode S)
// pour rester proportionnées sur les écrans à 125 ou 150 %.

using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Linq;
using System.Windows.Forms;

namespace RamWatch
{
    internal sealed class Bouton
    {
        public RectangleF Zone;
        public string Texte;
        public Action Clic;
        public bool Survol;
        public bool Principal;   // bouton rempli en vert : l'action recommandée
        public string Glyphe;    // bouton-icône (police Segoe Fluent Icons) au lieu d'un texte
        public string Infobulle; // affichée au survol, indispensable pour un bouton-icône
        public bool Inactif;     // action en cours : visible mais sans effet
    }

    // Codes des icônes de la police Segoe Fluent Icons (Windows 11), reprise de Segoe MDL2 Assets (Windows 10).
    internal static class Glyphes
    {
        public const string Degonfler = "";   // deux flèches vers le centre : on comprime
        public const string Fermer = "";
        public const string Reglages = "";
        public const string Journal = "";
        public const string Fait = "";
        public const string Retour = "";
        public const string Bilan = "";   // graphique en aires : la courbe du bilan
        public const string Principale = ""; // ouvrir dans une nouvelle fenêtre : la grande fenêtre

        // Segoe Fluent Icons n'existe que sous Windows 11 ; Windows 10 a les mêmes codes dans MDL2.
        public static string NomPolice()
        {
            using (System.Drawing.Text.InstalledFontCollection polices = new System.Drawing.Text.InstalledFontCollection())
            {
                return polices.Families.Any(f => f.Name == "Segoe Fluent Icons") ? "Segoe Fluent Icons" : "Segoe MDL2 Assets";
            }
        }
    }

    internal abstract class FenetreVolante : Form
    {
        protected const int MARGE = 16;
        private const int ECART_ECRAN = 12;
        private const float RAYON_BOUTON = 4;

        protected readonly float Echelle;
        protected readonly List<Bouton> Boutons = new List<Bouton>();
        protected Theme.Palette Palette = Theme.Courante();
        protected readonly Font PoliceTitre, PoliceGrand, PoliceTexte, PolicePetite, PoliceIcones;
        private readonly ToolTip _infobulle = new ToolTip();
        private Bouton _infobulleAffichee;

        // Bouton principal de la charte : fond Vert veilleur, survol Vert clair, texte Nuit 950.
        protected static readonly Color Accent = Charte.Vert;
        protected static readonly Color AccentSurvol = Charte.VertClair;

        protected FenetreVolante()
        {
            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = false;
            TopMost = true;
            StartPosition = FormStartPosition.Manual;
            DoubleBuffered = true;

            using (Graphics g = CreateGraphics()) Echelle = g.DpiX / 96f;

            // Tailles en points : Windows les convertit selon la mise à l'échelle de l'écran.
            PoliceTitre = new Font(Charte.POLICE_GRASSE, 10.5f);
            PoliceGrand = new Font(Charte.POLICE_GRASSE, 20f);
            PoliceTexte = new Font(Charte.POLICE, 10f);
            PolicePetite = new Font(Charte.POLICE, 8.5f);
            PoliceIcones = new Font(Glyphes.NomPolice(), 11f);
        }

        protected override void Dispose(bool disposing)
        {
            // Un avis est créé puis détruit à chaque alerte : on rend ses polices tout de suite.
            if (disposing)
                foreach (Font police in new[] { PoliceTitre, PoliceGrand, PoliceTexte, PolicePetite, PoliceIcones })
                    if (police != null) police.Dispose();
            base.Dispose(disposing);
        }

        // Fenêtre outil (absente d'Alt+Tab) avec ombre portée.
        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams parametres = base.CreateParams;
                parametres.ExStyle |= 0x80;        // WS_EX_TOOLWINDOW
                parametres.ClassStyle |= 0x20000;  // CS_DROPSHADOW
                return parametres;
            }
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            int preference = Natif.DWMWCP_ROUND;
            Natif.DwmSetWindowAttribute(Handle, Natif.DWMWA_WINDOW_CORNER_PREFERENCE, ref preference, sizeof(int));
        }

        protected float S(float valeur) { return valeur * Echelle; }

        protected void AppliquerTheme()
        {
            Palette = Theme.Courante();
            BackColor = Palette.Fond;
        }

        /// <summary>Ajoute un bouton dont le bord droit est en x ; renvoie son bord gauche.</summary>
        protected float AjouterBoutonADroite(string texte, float droite, float y, Action clic, bool principal)
        {
            float largeur = LargeurBouton(texte);
            Boutons.Add(new Bouton { Texte = texte, Clic = clic, Principal = principal, Zone = new RectangleF(droite - largeur, y, largeur, S(24)) });
            return droite - largeur;
        }

        /// <summary>Ajoute un bouton-icône carré de 30 px ; renvoie-le pour pouvoir le désactiver.</summary>
        protected Bouton AjouterBoutonIcone(string glyphe, string infobulle, float x, float y, Action clic)
        {
            Bouton b = new Bouton { Glyphe = glyphe, Infobulle = infobulle, Clic = clic, Zone = new RectangleF(x, y, S(30), S(30)) };
            Boutons.Add(b);
            return b;
        }

        protected void AjouterBoutonAGauche(string texte, float gauche, float y, Action clic)
        {
            Boutons.Add(new Bouton { Texte = texte, Clic = clic, Zone = new RectangleF(gauche, y, LargeurBouton(texte), S(24)) });
        }

        private float LargeurBouton(string texte)
        {
            return TextRenderer.MeasureText(texte, PolicePetite).Width + S(16);
        }

        /// <summary>Fixe la taille et colle la fenêtre en bas à droite de l'écran de la souris.</summary>
        protected void PlacerEnBasADroite(int largeurLogique, float hauteur)
        {
            Size = new Size((int)S(largeurLogique), (int)hauteur);
            Rectangle zone = Screen.FromPoint(Cursor.Position).WorkingArea;
            Location = new Point(zone.Right - Width - (int)S(ECART_ECRAN), zone.Bottom - Height - (int)S(ECART_ECRAN));
        }

        protected float HauteurTexte(string texte, Font police, int largeurLogique)
        {
            return TextRenderer.MeasureText(texte, police, new Size((int)S(largeurLogique), 0), TextFormatFlags.WordBreak).Height;
        }

        // --- Dessin ------------------------------------------------------------

        protected void DessinerCadre(Graphics g)
        {
            g.SmoothingMode = SmoothingMode.AntiAlias;
            using (Pen bord = new Pen(Palette.Bordure)) g.DrawRectangle(bord, 0, 0, Width - 1, Height - 1);
        }

        protected void DessinerBoutons(Graphics g)
        {
            foreach (Bouton b in Boutons)
            {
                if (b.Glyphe == null && b.Texte == null) continue; // zone cliquable dessinée par la fenêtre elle-même
                float rayon = S(b.Glyphe != null ? 8 : RAYON_BOUTON);
                bool survol = b.Survol && !b.Inactif;
                Color fond = b.Principal ? (survol ? AccentSurvol : Accent) : (survol ? Palette.Survol : Color.Empty);
                if (fond != Color.Empty) RemplirArrondi(g, fond, b.Zone, rayon);
                using (GraphicsPath forme = Arrondi(b.Zone, rayon))
                using (Pen bord = new Pen(b.Principal ? fond : Palette.Bordure)) g.DrawPath(bord, forme);

                Color encre = b.Principal ? Charte.EncreAplat : (b.Inactif ? Palette.Bordure : Palette.Texte);
                TextRenderer.DrawText(g, b.Glyphe ?? b.Texte, b.Glyphe != null ? PoliceIcones : PolicePetite,
                    Rectangle.Round(b.Zone), encre,
                    TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding);
            }
        }

        protected void Separateur(Graphics g, float y, int largeurLogique)
        {
            using (Pen stylo = new Pen(Palette.Bordure)) g.DrawLine(stylo, S(MARGE), y, S(largeurLogique - MARGE), y);
        }

        protected static void Ecrire(Graphics g, string texte, Font police, Color couleur, float x, float y)
        {
            TextRenderer.DrawText(g, texte, police, new Point((int)x, (int)y), couleur, TextFormatFlags.NoPadding);
        }

        protected static void EcrireADroite(Graphics g, string texte, Font police, Color couleur, float droite, float y)
        {
            Size taille = TextRenderer.MeasureText(texte, police, Size.Empty, TextFormatFlags.NoPadding);
            TextRenderer.DrawText(g, texte, police, new Point((int)droite - taille.Width, (int)y), couleur, TextFormatFlags.NoPadding);
        }

        protected void EcrireParagraphe(Graphics g, string texte, Font police, Color couleur, float y, float hauteur, int largeurLogique)
        {
            TextRenderer.DrawText(g, texte, police,
                new Rectangle((int)S(MARGE), (int)y, (int)S(largeurLogique - 2 * MARGE), (int)hauteur),
                couleur, TextFormatFlags.WordBreak);
        }

        protected static void RemplirArrondi(Graphics g, Color couleur, RectangleF zone, float rayon)
        {
            if (zone.Width <= 0) return;
            using (GraphicsPath forme = Arrondi(zone, Math.Min(rayon, zone.Width / 2)))
            using (Brush pinceau = new SolidBrush(couleur)) g.FillPath(pinceau, forme);
        }

        private static GraphicsPath Arrondi(RectangleF r, float rayon)
        {
            float d = rayon * 2;
            GraphicsPath forme = new GraphicsPath();
            forme.AddArc(r.X, r.Y, d, d, 180, 90);
            forme.AddArc(r.Right - d, r.Y, d, d, 270, 90);
            forme.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            forme.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            forme.CloseFigure();
            return forme;
        }

        // --- Souris ------------------------------------------------------------

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            bool aChange = false;
            Bouton sous = null;
            foreach (Bouton b in Boutons)
            {
                bool survol = b.Zone.Contains(e.Location);
                if (survol != b.Survol) { b.Survol = survol; aChange = true; }
                if (survol) sous = b;
            }
            Cursor = sous != null && !sous.Inactif ? Cursors.Hand : Cursors.Default;
            AfficherInfobulle(sous);
            if (aChange) Invalidate();
        }

        protected override void OnMouseLeave(EventArgs e)
        {
            base.OnMouseLeave(e);
            foreach (Bouton b in Boutons) b.Survol = false;
            AfficherInfobulle(null);
            Invalidate();
        }

        // Infobulle sous le bouton survolé, pour que chaque icône dise ce qu'elle fait.
        private void AfficherInfobulle(Bouton b)
        {
            if (b == _infobulleAffichee) return;
            _infobulleAffichee = b;
            if (b == null || b.Infobulle == null) { _infobulle.Hide(this); return; }
            _infobulle.Show(b.Infobulle, this, (int)b.Zone.Left, (int)(b.Zone.Bottom + S(4)));
        }

        protected override void OnMouseClick(MouseEventArgs e)
        {
            base.OnMouseClick(e);
            if (e.Button != MouseButtons.Left) return;
            // Copie : un clic peut reconstruire la liste des boutons.
            Bouton clique = Boutons.ToList().FirstOrDefault(b => b.Zone.Contains(e.Location));
            if (clique != null && !clique.Inactif) clique.Clic();
        }
    }
}
