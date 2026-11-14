// Outils de dessin partagés (formes arrondies), utilisés par le panneau, les avis et la grande fenêtre.
//
// Jusqu'à la 0.8.1, ce fichier portait aussi les contrôles maison de l'ancienne fenêtre Réglages
// (interrupteur, champ « − valeur + », puce, carte). La page Réglages de la grande fenêtre les
// dessine désormais elle-même (0.9.0) : ils ont été retirés avec la fenêtre.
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

        /// <summary>Fond de carte de la charte ; en thème clair, un filet la détache du fond ivoire.</summary>
        public static void Carte(Graphics g, RectangleF zone, float rayon)
        {
            Remplir(g, Charte.Nuit800, zone, rayon);
            if (Charte.Clair) Contour(g, Charte.Nuit700, zone, rayon, 1);
        }

        public static void Contour(Graphics g, Color couleur, RectangleF zone, float rayon, float epaisseur)
        {
            using (GraphicsPath forme = Arrondi(zone, rayon))
            using (Pen stylo = new Pen(couleur, epaisseur)) g.DrawPath(stylo, forme);
        }
    }

}
