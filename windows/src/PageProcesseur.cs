// Page Processeur de la grande fenêtre (0.9.0, étape 2) : la courbe des 10 dernières minutes,
// ce qui calcule en ce moment, le mode efficacité pendant un jeu ou une tâche lourde, et les
// processus emballés (un cœur entier en arrière-plan, signalés au bout de 10 min).

using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Linq;

namespace RamWatch
{
    internal sealed class PageProcesseur : PageDessinee
    {
        private const int MARGE = 24, ECART = 12;
        private const int HAUTEUR_COURBE = 176;
        private const int NB_CALCULS = 8;
        private const int NB_NOMS_EFFICACITE = 4;
        private const double COEURS_VISIBLES = 0.001;  // les huit premières, même calmes : la carte ne reste pas vide

        private readonly Func<List<GroupeProcessus>> _groupes;
        private readonly MesureProcesseur _mesure;
        private readonly Reglages _reglages;
        private readonly Arbitre _arbitre;
        private readonly Action _basculerEfficacite;

        public PageProcesseur(Func<List<GroupeProcessus>> groupes, MesureProcesseur mesure, Reglages reglages,
            Arbitre arbitre, Action basculerEfficacite)
        {
            _groupes = groupes;
            _mesure = mesure;
            _reglages = reglages;
            _arbitre = arbitre;
            _basculerEfficacite = basculerEfficacite;
        }

        // Tout est relu au dessin : les mesures viennent du relevé de RamWatch, toutes les 5 s.
        public override bool Actualiser() { return false; }

        protected override void DessinerPage(Graphics g, RectangleF zone)
        {
            float x = zone.X + S(MARGE), largeur = zone.Width - 2 * S(MARGE);
            float y = zone.Y + S(20);
            float apresTitre = TitrePage(g, "Processeur", x, y);
            Pastille(g, _mesure.Total + " % en ce moment", apresTitre, y + S(4), Charte.VertClair);
            Interrupteur(g, "efficacite", "Mode efficacité", x + largeur, y, _reglages.ModeEfficacite, _basculerEfficacite);

            RectangleF courbe = new RectangleF(x, zone.Y + S(64), largeur, S(HAUTEUR_COURBE));
            DessinerCourbe(g, courbe);

            float yRangee = courbe.Bottom + S(ECART);
            float hauteur = zone.Bottom - S(MARGE) - yRangee;
            float largeurGauche = (largeur - S(ECART)) * 0.56f;
            DessinerCalculs(g, new RectangleF(x, yRangee, largeurGauche, hauteur));
            float xDroite = x + largeurGauche + S(ECART), largeurDroite = largeur - largeurGauche - S(ECART);
            float hautEfficacite = (hauteur - S(ECART)) / 2;
            DessinerEfficacite(g, new RectangleF(xDroite, yRangee, largeurDroite, hautEfficacite));
            DessinerEmballes(g, new RectangleF(xDroite, yRangee + hautEfficacite + S(ECART), largeurDroite, hauteur - hautEfficacite - S(ECART)));
        }

        private void DessinerCourbe(Graphics g, RectangleF carte)
        {
            Carte(g, carte, "Les 10 dernières minutes");
            using (Font police = new Font(Charte.POLICE, 9f))
                TexteADroite(g, Environment.ProcessorCount + " cœurs", police, Charte.TexteSecond, carte.Right - S(16), carte.Y + S(16));

            RectangleF trace = new RectangleF(carte.X + S(52), carte.Y + S(48), carte.Width - S(52 + 16), carte.Height - S(48 + 18));
            using (Font petite = new Font(Charte.POLICE, 8.5f))
            using (Pen filet = new Pen(Charte.Nuit700))
                foreach (int pct in new[] { 0, 50, 100 })
                {
                    float yp = trace.Bottom - trace.Height * pct / 100f;
                    g.DrawLine(filet, trace.Left, yp, trace.Right, yp);
                    TexteADroite(g, pct + " %", petite, Charte.TexteSecond, trace.Left - S(8), yp - S(8));
                }

            IList<int> points = _mesure.Recents;
            if (points.Count < 2)
            {
                using (Font police = new Font(Charte.POLICE, 9.5f))
                    Texte(g, "La courbe se remplit : un point toutes les 5 secondes.", police, Charte.TexteSecond, trace.X + S(16), trace.Y + trace.Height / 4 - S(10)); // entre deux lignes du quadrillage
                return;
            }

            // Toujours 10 min de large, le plus récent à droite : la courbe naît à droite et s'étend.
            float pas = trace.Width / (MesureProcesseur.NB_POINTS - 1);
            float x0 = trace.Right - pas * (points.Count - 1);
            PointF[] ligne = new PointF[points.Count];
            for (int i = 0; i < points.Count; i++)
                ligne[i] = new PointF(x0 + pas * i, trace.Bottom - trace.Height * points[i] / 100f);

            // Aplat léger sous la courbe (pas de dégradé, charte § 4), puis le trait vert.
            using (GraphicsPath aire = new GraphicsPath())
            {
                aire.AddLines(ligne);
                aire.AddLine(ligne[ligne.Length - 1], new PointF(ligne[ligne.Length - 1].X, trace.Bottom));
                aire.AddLine(new PointF(ligne[ligne.Length - 1].X, trace.Bottom), new PointF(ligne[0].X, trace.Bottom));
                aire.CloseFigure();
                using (Brush voile = new SolidBrush(Color.FromArgb(48, Charte.Vert))) g.FillPath(voile, aire);
            }
            using (Pen trait = new Pen(Charte.Vert, S(2)) { LineJoin = LineJoin.Round }) g.DrawLines(trait, ligne);
        }

        private void DessinerCalculs(Graphics g, RectangleF carte)
        {
            Carte(g, carte, "Ce qui calcule");
            List<GroupeProcessus> calculs = (_groupes() ?? new List<GroupeProcessus>())
                .Where(a => a.Coeurs >= COEURS_VISIBLES).OrderByDescending(a => a.Coeurs).Take(NB_CALCULS).ToList();
            using (Font police = new Font(Charte.POLICE, 9.5f))
            {
                if (calculs.Count == 0)
                {
                    Texte(g, "Rien ne calcule en ce moment, le hibou veille.", police, Charte.TexteSecond, carte.X + S(16), carte.Y + S(48));
                    return;
                }
                float y = carte.Y + S(46);
                float largeurBarre = S(110), xBarre = carte.Right - S(16 + 70) - largeurBarre;
                foreach (GroupeProcessus a in calculs)
                {
                    double pourcent = 100 * a.Coeurs / Environment.ProcessorCount;
                    bool emballe = _arbitre.DureeEmballe(a.Nom).TotalMinutes >= 1;
                    Color couleur = emballe ? Charte.Ambre : Charte.Vert;
                    TexteCoupe(g, a.Libelle, police, Charte.Texte, new RectangleF(carte.X + S(16), y, xBarre - carte.X - S(28), S(20)));
                    RectangleF piste = new RectangleF(xBarre, y + S(6), largeurBarre, S(8));
                    Dessin.Remplir(g, Charte.Nuit700, piste, S(4));
                    float rempli = (float)Math.Min(1, pourcent / 100) * largeurBarre;
                    if (rempli >= S(2)) Dessin.Remplir(g, couleur, new RectangleF(piste.X, piste.Y, rempli, piste.Height), S(4));
                    TexteADroite(g, (pourcent < 1 ? "<1" : Math.Round(pourcent).ToString()) + " %", police,
                        emballe ? Charte.AmbreTexte : Charte.TexteSecond, carte.Right - S(16), y);
                    y += S(30);
                    if (y > carte.Bottom - S(30)) break;
                }
            }
        }

        private void DessinerEfficacite(Graphics g, RectangleF carte)
        {
            Carte(g, carte, "Mode efficacité");
            RectangleF texte = new RectangleF(carte.X + S(16), carte.Y + S(44), carte.Width - S(32), carte.Height - S(56));
            List<string> ralenties = _arbitre.LibellesEnEfficacite;
            string profil = _arbitre.Profil;
            using (Font police = new Font(Charte.POLICE, 9.5f))
            {
                if (ralenties.Count > 0)
                {
                    using (Font grande = new Font(Charte.POLICE_GRASSE, 13f))
                        Texte(g, ralenties.Count + (ralenties.Count > 1 ? " applis ralenties" : " appli ralentie"), grande, Charte.Texte, texte.X, texte.Y);
                    Paragraphe(g, "Pendant le profil " + profil + " : " + Format.Enumeration(ralenties, NB_NOMS_EFFICACITE)
                        + ". Elles reprennent leur vitesse dès qu'elles servent.", police, Charte.TexteSecond,
                        new RectangleF(texte.X, texte.Y + S(30), texte.Width, texte.Height - S(30)));
                    return;
                }
                string explication = !_reglages.ModeEfficacite
                    ? "Coupé. Pendant un jeu ou une tâche lourde, RamWatch peut ralentir les applis endormies en arrière-plan pour leur laisser le processeur."
                    : !_reglages.ModeAuto
                    ? "En pause : il agit avec le mode automatique, coupé en ce moment."
                    : "Prêt. Pendant un jeu ou une tâche lourde, les applis inactives depuis 5 min passent en mode efficacité de Windows ; elles reprennent leur vitesse dès qu'elles servent.";
                Paragraphe(g, explication, police, Charte.TexteSecond, texte);
            }
        }

        private void DessinerEmballes(Graphics g, RectangleF carte)
        {
            Carte(g, carte, "Processus emballés");
            List<GroupeProcessus> emballes = (_groupes() ?? new List<GroupeProcessus>())
                .Where(a => _arbitre.DureeEmballe(a.Nom).TotalMinutes >= 1)
                .OrderByDescending(a => _arbitre.DureeEmballe(a.Nom)).ToList();
            using (Font police = new Font(Charte.POLICE, 9.5f))
            {
                if (emballes.Count == 0)
                {
                    Paragraphe(g, "Aucun. Une appli qui occupe un cœur entier en arrière-plan pendant " + DetecteurEmballes.DUREE_MIN
                        + " min vous sera signalée, avec la possibilité de la redémarrer.", police, Charte.TexteSecond,
                        new RectangleF(carte.X + S(16), carte.Y + S(44), carte.Width - S(32), carte.Height - S(56)));
                    return;
                }
                float y = carte.Y + S(44);
                foreach (GroupeProcessus a in emballes)
                {
                    TimeSpan duree = _arbitre.DureeEmballe(a.Nom);
                    string detail = "depuis " + Format.Duree(duree);
                    TexteCoupe(g, a.Libelle, police, Charte.Texte, new RectangleF(carte.X + S(16), y, carte.Width - S(130), S(20)));
                    TexteADroite(g, detail, police, duree.TotalMinutes >= DetecteurEmballes.DUREE_MIN ? Charte.AmbreTexte : Charte.TexteSecond,
                        carte.Right - S(16), y);
                    y += S(26);
                    if (y > carte.Bottom - S(26)) break;
                }
            }
        }
    }
}
