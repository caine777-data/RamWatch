// Dessin de l'icône de la zone de notification : une pastille pleine de la
// couleur du niveau d'alerte, avec le pourcentage de mémoire engagée en blanc.
//
// Choix du 2026-11-07 (variante B) : sur un écran à 100 %, Windows affiche l'icône
// en 16 px. L'anneau d'origine ne laissait que 7 px aux chiffres, illisibles ; la
// pastille leur laisse toute la place, et sa couleur porte l'alerte.
// Redessinée à la taille exacte demandée par Windows (16, 20 ou 24 px) pour rester nette.

using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Text;

namespace RamWatch
{
    internal static class IconeAnneau
    {
        // Taille des chiffres par rapport à l'icône : 10 px dans 16 px, mesuré sur la planche de test.
        private const float RAPPORT_POLICE = 0.62f;

        /// <summary>Renvoie une nouvelle icône ; l'appelant la libère avec Dispose.</summary>
        public static Icon Dessiner(int pourcent, Color couleur, int taille)
        {
            pourcent = Math.Max(0, Math.Min(100, pourcent));
            using (Bitmap image = new Bitmap(taille, taille, System.Drawing.Imaging.PixelFormat.Format32bppArgb))
            using (Graphics g = Graphics.FromImage(image))
            {
                g.SmoothingMode = SmoothingMode.AntiAlias;
                g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;

                using (Brush fond = new SolidBrush(couleur)) g.FillEllipse(fond, 0, 0, taille, taille);

                // Trois chiffres ne tiennent pas : 100 % s'affiche 99, le rouge dit déjà que c'est plein.
                string texte = Math.Min(pourcent, 99).ToString();
                using (Font police = new Font("Segoe UI", taille * RAPPORT_POLICE, FontStyle.Bold, GraphicsUnit.Pixel))
                using (StringFormat format = new StringFormat(StringFormatFlags.NoWrap))
                {
                    format.Alignment = StringAlignment.Center;
                    format.LineAlignment = StringAlignment.Center;
                    // Zone plus large que l'icône : sans cela, « 88 » en gras passerait à la ligne.
                    g.DrawString(texte, police, Brushes.White, new RectangleF(-2, 0, taille + 4, taille + 1), format);
                }

                // Icon.FromHandle ne possède pas le handle : on clone puis on détruit l'original,
                // sinon chaque redessin laisserait fuir une icône GDI.
                IntPtr handle = image.GetHicon();
                try
                {
                    using (Icon temporaire = Icon.FromHandle(handle)) return (Icon)temporaire.Clone();
                }
                finally { Natif.DestroyIcon(handle); }
            }
        }
    }
}
