// Fenêtre « Bilan de la journée » (cahier § 5.8) : ce que la mémoire a vécu sur 24 h,
// ce que RamWatch a réellement rendu, et les conseils propres à ce PC.
//
// Trois chiffres, une courbe (mémoire engagée et RAM libre, seuils, gains, pics nommés),
// puis les conseils. Les gains temporaires (dégonflage) sont montrés à part, jamais additionnés
// aux gains durables : c'est la promesse d'honnêteté de RamWatch (voir Historique).
// Dessin entièrement à la main, comme le panneau, pour suivre le thème de Windows.

using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Linq;
using System.Windows.Forms;

namespace RamWatch
{
    internal sealed class FenetreBilan : Form
    {
        private const int LARGEUR = 720;
        private const int MARGE = 24;
        private const int HAUT_CARTES = 84, HAUTEUR_CARTE = 80, ECART = 12;
        private const int HAUT_COURBE = 184, HAUTEUR_COURBE = 220;
        private const int HEURES = 24;
        private const int SEUIL_PIC = 90;               // % de mémoire engagée
        private const int NB_PICS_NOMMES = 3;
        private const double TROU_MAX_MIN = 3;          // au-delà, RamWatch ne tournait pas : on coupe la ligne
        private const int RAFRAICHISSEMENT_MS = 60000;  // une mesure par minute dans l'historique
        private const int DWMWA_USE_IMMERSIVE_DARK_MODE = 20;

        private readonly Func<List<GroupeProcessus>> _groupes;
        private readonly Func<EtatMemoire> _etat;
        private readonly Timer _minuterie = new Timer { Interval = RAFRAICHISSEMENT_MS };
        private readonly Theme.Palette _palette = Theme.Courante();
        private readonly float _echelle;

        private List<PointHistorique> _points = new List<PointHistorique>();
        private List<GainHistorique> _gains = new List<GainHistorique>();
        private List<Conseil> _conseils = new List<Conseil>();
        private DateTime _debut, _fin;

        public FenetreBilan(Func<List<GroupeProcessus>> groupes, Func<EtatMemoire> etat)
        {
            _groupes = groupes;
            _etat = etat;
            Text = "Bilan de la journée · RamWatch";
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = _palette.Fond;
            DoubleBuffered = true;
            using (Graphics g = CreateGraphics()) _echelle = g.DpiX / 96f;
            Font = new Font("Segoe UI", 9.5f);
            _minuterie.Tick += delegate { Actualiser(); };
            Actualiser();
        }

        /// <summary>Relit l'historique et recalcule les conseils, puis redessine.</summary>
        public void Actualiser()
        {
            _fin = DateTime.Now;
            _debut = _fin.AddHours(-HEURES);
            List<PointHistorique> semaine;
            Historique.Lire(_fin.AddDays(-7), out semaine, out _gains);
            _points = semaine.Where(p => p.Quand >= _debut).ToList();
            _gains = _gains.Where(g => g.Quand >= _debut).ToList();
            _conseils = Conseils.Calculer(_groupes(), semaine, _etat());
            ClientSize = new Size(S(LARGEUR), (int)Math.Min(HauteurTotale(), Screen.FromControl(this).WorkingArea.Height * 0.9));
            Invalidate();
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            int sombre = _palette.Fond.GetBrightness() < 0.5f ? 1 : 0;
            Natif.DwmSetWindowAttribute(Handle, DWMWA_USE_IMMERSIVE_DARK_MODE, ref sombre, sizeof(int));
        }

        protected override void OnVisibleChanged(EventArgs e)
        {
            base.OnVisibleChanged(e);
            if (Visible) _minuterie.Start(); else _minuterie.Stop();
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing) _minuterie.Dispose();
            base.Dispose(disposing);
        }

        private int S(float valeur) { return (int)(valeur * _echelle); }

        // --- Dessin ------------------------------------------------------------

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;

            using (Font titre = new Font("Segoe UI Semibold", 16f))
                Texte(g, "Bilan de la journée", titre, _palette.Texte, S(MARGE), S(18));
            Texte(g, "Dernières 24 heures, mesurées sur ce PC", Font, _palette.TexteSecondaire, S(MARGE), S(52));

            DessinerCartes(g);
            DessinerCourbe(g);
            DessinerConseils(g);
        }

        private void DessinerCartes(Graphics g)
        {
            long durable = _gains.Where(x => x.Durable).Sum(x => x.Octets);
            long temporaire = _gains.Where(x => !x.Durable).Sum(x => x.Octets);
            int pics = Episodes().Count;
            PointHistorique plusGros = _points.OrderByDescending(p => p.PlusGrosseOctets).FirstOrDefault();

            float largeur = (S(LARGEUR) - 2 * S(MARGE) - 2 * S(ECART)) / 3f;
            Carte(g, 0, largeur, Format.Go(durable), "rendus durablement",
                temporaire > 0 ? "et " + Format.Go(temporaire) + " dégonflés, temporaires" : "fermetures, modèles déchargés");
            Carte(g, 1, largeur, pics.ToString(), pics > 1 ? "pics au-dessus de " + SEUIL_PIC + " %" : "pic au-dessus de " + SEUIL_PIC + " %",
                pics == 0 ? "la mémoire n'a pas saturé" : "mémoire engagée");
            Carte(g, 2, largeur, plusGros == null ? "–" : Format.Go(plusGros.PlusGrosseOctets), "plus gros consommateur",
                plusGros == null ? "pas encore de mesure" : plusGros.PlusGrosse);
        }

        private void Carte(Graphics g, int rang, float largeur, string valeur, string libelle, string detail)
        {
            RectangleF zone = new RectangleF(S(MARGE) + rang * (largeur + S(ECART)), S(HAUT_CARTES), largeur, S(HAUTEUR_CARTE));
            Dessin.Remplir(g, _palette.Survol, zone, S(10));
            using (Font grande = new Font("Segoe UI Semibold", 17f))
                Texte(g, valeur, grande, _palette.Texte, zone.X + S(14), zone.Y + S(8));
            Texte(g, libelle, Font, _palette.Texte, zone.X + S(14), zone.Y + S(42));
            using (Font petite = new Font("Segoe UI", 8.5f))
                TextRenderer.DrawText(g, detail, petite, Rectangle.Round(new RectangleF(zone.X + S(14), zone.Y + S(60), zone.Width - S(20), S(16))),
                    _palette.TexteSecondaire, TextFormatFlags.EndEllipsis | TextFormatFlags.NoPadding);
        }

        private void DessinerCourbe(Graphics g)
        {
            RectangleF cadre = new RectangleF(S(MARGE + 30), S(HAUT_COURBE), S(LARGEUR - 2 * MARGE - 30), S(HAUTEUR_COURBE));
            using (Font petite = new Font("Segoe UI", 8f))
            {
                // Graduations : 0, 50 et 100 %, une heure repère toutes les 3 h.
                foreach (int pct in new[] { 0, 50, 100 })
                {
                    float y = Y(cadre, pct);
                    using (Pen filet = new Pen(_palette.Piste)) g.DrawLine(filet, cadre.Left, y, cadre.Right, y);
                    Texte(g, pct + " %", petite, _palette.TexteSecondaire, S(MARGE - 4), y - S(7));
                }
                for (DateTime h = new DateTime(_debut.Year, _debut.Month, _debut.Day, _debut.Hour, 0, 0).AddHours(1); h < _fin; h = h.AddHours(1))
                    if (h.Hour % 3 == 0)
                        Texte(g, h.ToString("HH") + " h", petite, _palette.TexteSecondaire, X(cadre, h) - S(10), cadre.Bottom + S(4));

                Seuil(g, cadre, Seuils.CommitOrange, Theme.Orange);
                Seuil(g, cadre, Seuils.CommitRouge, Theme.Rouge);

                if (_points.Count == 0)
                {
                    Texte(g, "Pas encore de mesure : la courbe se remplit au fil de la journée, une mesure par minute.",
                        Font, _palette.TexteSecondaire, cadre.Left + S(16), cadre.Top + cadre.Height / 2 - S(10));
                    return;
                }
                Ligne(g, cadre, p => p.Disponible, _palette.TexteSecondaire, 1.2f);
                Ligne(g, cadre, p => p.Commit, Dessin.Accent, 2.2f);
                DessinerGains(g, cadre);
                NommerPics(g, cadre, petite);
            }
            DessinerLegende(g, cadre.Bottom + S(24));
        }

        private void Seuil(Graphics g, RectangleF cadre, int pct, Color couleur)
        {
            using (Pen p = new Pen(Color.FromArgb(140, couleur), 1f) { DashStyle = DashStyle.Dash })
                g.DrawLine(p, cadre.Left, Y(cadre, pct), cadre.Right, Y(cadre, pct));
        }

        // Ligne coupée là où RamWatch ne tournait pas : on ne relie pas deux mesures éloignées.
        private void Ligne(Graphics g, RectangleF cadre, Func<PointHistorique, int> valeur, Color couleur, float epaisseur)
        {
            using (Pen stylo = new Pen(couleur, S(epaisseur)) { LineJoin = LineJoin.Round })
                for (int i = 1; i < _points.Count; i++)
                {
                    if ((_points[i].Quand - _points[i - 1].Quand).TotalMinutes > TROU_MAX_MIN) continue;
                    g.DrawLine(stylo, X(cadre, _points[i - 1].Quand), Y(cadre, valeur(_points[i - 1])),
                        X(cadre, _points[i].Quand), Y(cadre, valeur(_points[i])));
                }
        }

        // Un point au pied de la courbe par gain : plein et vert s'il est durable, creux sinon.
        private void DessinerGains(Graphics g, RectangleF cadre)
        {
            float rayon = S(3.5f);
            foreach (GainHistorique gain in _gains)
            {
                RectangleF point = new RectangleF(X(cadre, gain.Quand) - rayon, cadre.Bottom - 2 * rayon - S(2), 2 * rayon, 2 * rayon);
                if (gain.Durable) using (Brush b = new SolidBrush(Dessin.Accent)) g.FillEllipse(b, point);
                else using (Pen p = new Pen(_palette.TexteSecondaire, S(1.2f))) g.DrawEllipse(p, point);
            }
        }

        // Les plus hauts pics reçoivent le nom de l'appli la plus grosse à ce moment-là.
        private void NommerPics(Graphics g, RectangleF cadre, Font petite)
        {
            foreach (PointHistorique sommet in Episodes().OrderByDescending(p => p.Commit).Take(NB_PICS_NOMMES))
            {
                string nom = string.IsNullOrEmpty(sommet.PlusGrosse) ? "" : sommet.PlusGrosse + " " + Format.Go(sommet.PlusGrosseOctets);
                float x = Math.Min(X(cadre, sommet.Quand), cadre.Right - S(150));
                Texte(g, sommet.Commit + " % · " + nom, petite, _palette.Texte, x, Y(cadre, sommet.Commit) - S(18));
            }
        }

        private void DessinerLegende(Graphics g, float y)
        {
            float x = S(MARGE + 30);
            x = Pastille(g, x, y, Dessin.Accent, true, "Mémoire engagée");
            x = Pastille(g, x, y, _palette.TexteSecondaire, true, "RAM libre");
            x = Pastille(g, x, y, Dessin.Accent, false, "● gain durable");
            Pastille(g, x, y, _palette.TexteSecondaire, false, "○ dégonflage, temporaire");
        }

        private float Pastille(Graphics g, float x, float y, Color couleur, bool trait, string texte)
        {
            if (trait) using (Pen p = new Pen(couleur, S(2.2f))) { g.DrawLine(p, x, y + S(8), x + S(16), y + S(8)); x += S(22); }
            Texte(g, texte, Font, trait ? _palette.Texte : couleur, x, y);
            return x + TextRenderer.MeasureText(texte, Font).Width + S(18);
        }

        private float HauteurConseils(Graphics g)
        {
            float h = S(30);
            if (_conseils.Count == 0) return h + S(30);
            foreach (Conseil c in _conseils) h += HauteurConseil(g, c) + S(10);
            return h;
        }

        private float HauteurConseil(Graphics g, Conseil c)
        {
            Size texte = TextRenderer.MeasureText(g, c.Texte, Font, new Size(S(LARGEUR - 2 * MARGE - 32), 0), TextFormatFlags.WordBreak);
            return S(38) + texte.Height + S(12);
        }

        private float HautConseils() { return S(HAUT_COURBE + HAUTEUR_COURBE + 64); }

        private float HauteurTotale()
        {
            using (Graphics g = CreateGraphics()) return HautConseils() + HauteurConseils(g) + S(MARGE);
        }

        private void DessinerConseils(Graphics g)
        {
            float y = HautConseils();
            using (Font intertitre = new Font("Segoe UI Semibold", 11.5f))
                Texte(g, "Conseils pour ce PC", intertitre, _palette.Texte, S(MARGE), y);
            y += S(30);
            if (_conseils.Count == 0)
            {
                Texte(g, "Rien à signaler : les réglages de ce PC sont bons pour la mémoire.", Font, _palette.TexteSecondaire, S(MARGE), y);
                return;
            }
            foreach (Conseil c in _conseils)
            {
                float hauteur = HauteurConseil(g, c);
                RectangleF zone = new RectangleF(S(MARGE), y, S(LARGEUR - 2 * MARGE), hauteur);
                Dessin.Remplir(g, _palette.Survol, zone, S(10));
                using (Font gras = new Font("Segoe UI Semibold", 10f))
                    Texte(g, c.Titre, gras, _palette.Texte, zone.X + S(16), zone.Y + S(12));
                TextRenderer.DrawText(g, c.Texte, Font,
                    Rectangle.Round(new RectangleF(zone.X + S(16), zone.Y + S(36), zone.Width - S(32), hauteur - S(40))),
                    _palette.TexteSecondaire, TextFormatFlags.WordBreak | TextFormatFlags.NoPadding);
                y += hauteur + S(10);
            }
        }

        // --- Calculs -----------------------------------------------------------

        // Épisodes au-dessus du seuil : mesures consécutives regroupées, une par épisode (son sommet).
        private List<PointHistorique> Episodes()
        {
            List<PointHistorique> sommets = new List<PointHistorique>();
            PointHistorique sommet = null, precedent = null;
            foreach (PointHistorique p in _points)
            {
                bool suite = precedent != null && (p.Quand - precedent.Quand).TotalMinutes <= TROU_MAX_MIN;
                if (p.Commit >= SEUIL_PIC)
                {
                    if (sommet == null || !suite) { if (sommet != null) sommets.Add(sommet); sommet = p; }
                    else if (p.Commit > sommet.Commit) sommet = p;
                }
                else if (sommet != null) { sommets.Add(sommet); sommet = null; }
                precedent = p;
            }
            if (sommet != null) sommets.Add(sommet);
            return sommets;
        }

        private float X(RectangleF cadre, DateTime quand)
        {
            return cadre.Left + (float)((quand - _debut).TotalMinutes / (HEURES * 60.0)) * cadre.Width;
        }

        private static float Y(RectangleF cadre, int pourcent)
        {
            return cadre.Bottom - Math.Max(0, Math.Min(100, pourcent)) / 100f * cadre.Height;
        }

        private static void Texte(Graphics g, string texte, Font police, Color couleur, float x, float y)
        {
            TextRenderer.DrawText(g, texte, police, new Point((int)x, (int)y), couleur, TextFormatFlags.NoPadding);
        }
    }
}
