// Le hibou de RamWatch dessiné en grand (charte § 6) : silhouette de l'icône, deux yeux-jauges
// (gauche : RAM libre, droit : mémoire engagée), bec ambre, paupières et éclat d'or pour ses états.
// Géométrie reprise de la maquette validée (boîte de 230 x 150 points), centrée sur le point donné.

using System;
using System.Drawing;
using System.Drawing.Drawing2D;

namespace RamWatch
{
    internal static class DessinHibou
    {
        // Yeux séparés (84 entre centres pour 76 de diamètre) : collés, ils se lisaient comme des lunettes.
        private const float ECART_YEUX = 42, DECALAGE_YEUX = 6;
        private const float RAYON_BLANC = 38, RAYON_FOND = 31, RAYON_JAUGE = 25, EPAISSEUR_JAUGE = 9;
        private const float GROSSISSEMENT_ALERTE = 2;        // yeux grands ouverts au rouge
        // Le voile du sommeil couvre 55 % de l'œil (paupieres = 1) ; à cette valeur, il le couvre en entier.
        private const float PART_MI_CLOS = 0.55f;
        public const float PAUPIERES_FERMEES = 1 / PART_MI_CLOS;

        /// <summary>Dessine le hibou.</summary>
        /// <param name="echelle">Points par unité de la maquette (DPI compris).</param>
        /// <param name="valeurGauche">0 à 100 : remplissage de la jauge de gauche (RAM libre).</param>
        /// <param name="valeurDroite">0 à 100 : remplissage de la jauge de droite (mémoire engagée).</param>
        /// <param name="paupieres">0 yeux ouverts, 1 mi-clos (endormi), PAUPIERES_FERMEES fermés (clignement).</param>
        /// <param name="eclat">0 à 1 : éclat d'or dans l'œil droit (content).</param>
        /// <param name="texteGauche">Valeur écrite au centre de l'œil gauche, ou null.</param>
        public static void Dessiner(Graphics g, PointF centre, float echelle, float valeurGauche, float valeurDroite,
            int niveauGauche, int niveauDroite, float paupieres, float eclat, string texteGauche = null, string texteDroite = null)
        {
            using (GraphicsPath silhouette = Silhouette(centre, echelle))
            using (Brush nuit = new SolidBrush(Charte.Sombre.Nuit900))
                g.FillPath(nuit, silhouette);

            PointF gauche = new PointF(centre.X - ECART_YEUX * echelle, centre.Y + DECALAGE_YEUX * echelle);
            PointF droite = new PointF(centre.X + ECART_YEUX * echelle, centre.Y + DECALAGE_YEUX * echelle);
            Oeil(g, gauche, echelle, valeurGauche, niveauGauche, paupieres, 0, texteGauche);
            Oeil(g, droite, echelle, valeurDroite, niveauDroite, paupieres, eclat, texteDroite);

            // Bec ambre entre les yeux, sous leur ligne, comme sur l'icône.
            float bx = centre.X, by = centre.Y + 38 * echelle;
            using (Brush ambre = new SolidBrush(Charte.Ambre))
                g.FillPolygon(ambre, new[] { new PointF(bx - 7 * echelle, by), new PointF(bx, by + 14 * echelle), new PointF(bx + 7 * echelle, by) });
        }

        // Corps en forme de barrette à deux oreilles, comme l'icône (ramwatch.svg).
        private static GraphicsPath Silhouette(PointF c, float e)
        {
            Func<float, float, PointF> p = (x, y) => new PointF(c.X + (x - 115) * e, c.Y + (y - 82) * e);
            GraphicsPath chemin = new GraphicsPath();
            chemin.AddLines(new[] { p(30, 20), p(55, 45), p(175, 45), p(200, 20), p(200, 125) });
            chemin.AddBezier(p(200, 125), p(200, 138), p(193, 145), p(180, 145));
            chemin.AddLine(p(180, 145), p(50, 145));
            chemin.AddBezier(p(50, 145), p(37, 145), p(30, 138), p(30, 125));
            chemin.CloseFigure();
            return chemin;
        }

        private static void Oeil(Graphics g, PointF o, float e, float valeur, int niveau, float paupieres, float eclat, string texte)
        {
            float grossi = niveau >= 2 ? GROSSISSEMENT_ALERTE * e : 0;
            float rb = RAYON_BLANC * e + grossi, rf = RAYON_FOND * e + grossi, rj = RAYON_JAUGE * e + grossi;
            using (Brush blanc = new SolidBrush(Charte.Sombre.Texte)) g.FillEllipse(blanc, o.X - rb, o.Y - rb, 2 * rb, 2 * rb);
            using (Brush fond = new SolidBrush(Charte.Sombre.Nuit900)) g.FillEllipse(fond, o.X - rf, o.Y - rf, 2 * rf, 2 * rf);

            RectangleF anneau = new RectangleF(o.X - rj, o.Y - rj, 2 * rj, 2 * rj);
            using (Pen piste = new Pen(Charte.Sombre.Nuit700, EPAISSEUR_JAUGE * e)) g.DrawEllipse(piste, anneau);
            float angle = 360f * Math.Max(0, Math.Min(100, valeur)) / 100f;
            if (angle > 0.5f)
                using (Pen jauge = new Pen(Charte.Niveau(niveau), EPAISSEUR_JAUGE * e) { StartCap = LineCap.Round, EndCap = LineCap.Round })
                    g.DrawArc(jauge, anneau, -90, angle);

            if (texte != null)
                // Centrage sur l'encre réelle des chiffres, pas sur la boîte de la police : MeasureString
                // compte une marge à droite et la place des jambages, ce qui décentrait le texte vers le haut
                // et la gauche (retour de Cédric). Le texte devient un tracé dont on mesure les vrais bords.
                using (FontFamily famille = new FontFamily(Charte.POLICE_GRASSE))
                using (GraphicsPath trace = new GraphicsPath())
                {
                    float taillePx = 13f * e * 96f / 72f; // 13 pt au zoom du hibou, en pixels
                    trace.AddString(texte, famille, (int)FontStyle.Regular, taillePx, PointF.Empty, StringFormat.GenericTypographic);
                    RectangleF bords = trace.GetBounds();
                    using (Matrix decalage = new Matrix())
                    {
                        decalage.Translate(o.X - bords.X - bords.Width / 2, o.Y - bords.Y - bords.Height / 2);
                        trace.Transform(decalage);
                    }
                    using (Brush b = new SolidBrush(Charte.Sombre.Texte)) g.FillPath(b, trace);
                }

            // Paupières : un voile couleur du corps qui descend sur le haut de l'œil (1 : endormi,
            // mi-clos ; PAUPIERES_FERMEES : clignement, l'œil entièrement couvert).
            if (paupieres > 0.01f)
                using (GraphicsPath contour = new GraphicsPath())
                {
                    contour.AddEllipse(o.X - rb, o.Y - rb, 2 * rb, 2 * rb);
                    Region avant = g.Clip;
                    g.SetClip(contour, CombineMode.Intersect);
                    using (Brush voile = new SolidBrush(Charte.Sombre.Nuit800))
                        g.FillRectangle(voile, o.X - rb, o.Y - rb, 2 * rb, 2 * rb * PART_MI_CLOS * paupieres);
                    g.Clip = avant;
                }

            if (eclat > 0.01f)
                using (Brush or = new SolidBrush(Color.FromArgb((int)(255 * Math.Min(1, eclat)), Charte.Or)))
                    g.FillEllipse(or, o.X + rf * 0.45f, o.Y - rf * 0.75f, 7 * e, 7 * e);
        }
    }
}
