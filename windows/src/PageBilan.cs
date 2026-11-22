// Page Bilan de la grande fenêtre (0.9.0, étape 3 ; cahier § 5.8) : ce que la mémoire a vécu
// sur 24 h et ce que RamWatch a réellement rendu. Reprend l'ancienne fenêtre « Bilan de la
// journée » aux couleurs de la charte ; les conseils ont désormais leur propre page.
//
// Les gains temporaires (dégonflage) sont montrés à part, jamais additionnés aux gains durables :
// c'est la promesse d'honnêteté de RamWatch (voir Historique).

using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Windows.Forms;

namespace RamWatch
{
    internal sealed class PageBilan : PageDessinee
    {
        private const int MARGE = 24, ECART = 12;
        private const int HAUT_CARTES = 64, HAUTEUR_CARTE = 96;
        private const int HAUTEUR_COURBE = 300;         // la page défile ; à 300, le premier récit reste visible sans défiler
        private const int NB_RECITS = 3;
        private const int HEURES = 24;
        private const int SEUIL_PIC = 90;               // % de mémoire engagée
        private const int NB_PICS_NOMMES = 3;
        private const double TROU_MAX_MIN = 3;          // au-delà, RamWatch ne tournait pas : on coupe la ligne
        private const int RELECTURE_S = 60;             // une mesure par minute dans l'historique

        private List<PointHistorique> _points = new List<PointHistorique>();
        private List<GainHistorique> _gains = new List<GainHistorique>();
        private DateTime _debut, _fin;
        private DateTime _relecture = DateTime.MinValue;
        private readonly Reglages _reglages;
        private List<KeyValuePair<int, string>> _recits = new List<KeyValuePair<int, string>>();   // (niveau, texte), le plus récent d'abord

        public PageBilan(Reglages reglages) { _reglages = reglages; }

        public override bool Actualiser()
        {
            if (Horloge.Maintenant() < _relecture) return false;
            _relecture = Horloge.Maintenant().AddSeconds(RELECTURE_S);
            _fin = Horloge.Maintenant();
            _debut = _fin.AddHours(-HEURES);
            Historique.Lire(_debut, out _points, out _gains);
            _recits = Raconter(_fin);
            return false;
        }

        private List<KeyValuePair<int, string>> Raconter(DateTime maintenant)
        {
            List<KeyValuePair<int, string>> recits = new List<KeyValuePair<int, string>>();
            // Ralentissements de mémoire et « ce n'est pas la mémoire » (§ 5.12), mêlés dans l'ordre du temps.
            List<Episode> trouves = Recits.Episodes(_points, _reglages.Seuils, maintenant)
                .Concat(Recits.EpisodesAutres(_points, _reglages.Seuils, maintenant)).OrderBy(e => e.Debut).ToList();
            if (trouves.Count == 0) return recits;
            // Le journal garde 30 jours : seules les lignes des dernières 24 h (et la veille, pour l'état
            // du mode automatique ou d'une partie au début de la période) servent au récit.
            string depuis = _debut.AddDays(-1).ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);
            List<LigneJournal> lignes = new List<LigneJournal>();
            try
            {
                if (File.Exists(Journal.Chemin))
                    foreach (string brute in File.ReadAllLines(Journal.Chemin, Encoding.UTF8))
                    {
                        if (brute.Length < 19 || string.CompareOrdinal(brute.Substring(0, 19), depuis) < 0) continue;
                        LigneJournal ligne = Recits.LireLigne(brute);
                        if (ligne != null) lignes.Add(ligne);
                    }
            }
            catch (IOException) { }   // journal momentanément pris : récits sans les actions, au prochain tour ils y seront
            foreach (Episode e in Enumerable.Reverse(trouves.Skip(Math.Max(0, trouves.Count - NB_RECITS)).ToList()))
                recits.Add(new KeyValuePair<int, string>(e.NiveauMax,
                    Recits.Raconter(e, _points, lignes, _gains, _reglages.ModeAuto, maintenant)));
            return recits;
        }

        protected override void DessinerPage(Graphics g, RectangleF zone)
        {
            float x = zone.X + S(MARGE), largeur = zone.Width - 2 * S(MARGE);
            float apresTitre = TitrePage(g, "Bilan", x, zone.Y + S(20));
            Font police = Polices.Normale(9.5f);
            Texte(g, "Les dernières 24 heures, mesurées sur ce PC", police, Charte.TexteSecond, apresTitre, zone.Y + S(27));

            // Zone qui défile : cartes un peu plus étroites pour laisser place à l'ascenseur.
            float haut = zone.Y + S(HAUT_CARTES);
            float y = DebutDefilement(g, new RectangleF(x, haut, largeur, Math.Max(0, zone.Bottom - S(MARGE) - haut)));
            float utile = largeur - S(ECART);
            DessinerCartes(g, x, y, utile);
            y += S(HAUTEUR_CARTE + ECART);
            DessinerCourbe(g, new RectangleF(x, y, utile, S(HAUTEUR_COURBE)));
            y += S(HAUTEUR_COURBE + ECART);
            y += DessinerRecits(g, x, y, utile);
            FinDefilement(g, y);
        }

        // Carte « Ce qui s'est passé » : un récit par ralentissement ; renvoie sa hauteur.
        private float DessinerRecits(Graphics g, float x, float y, float largeur)
        {
            Font police = Polices.Normale(10f);
            if (_recits.Count == 0)
            {
                Carte(g, new RectangleF(x, y, largeur, S(84)), "Ce qui s'est passé");
                Texte(g, "Aucun ralentissement sur ces 24 heures.", police, Charte.TexteSecond, x + S(16), y + S(46));
                return S(84);
            }
            float largeurTexte = largeur - S(32 + 18);
            float[] hauteurs = _recits.Select(r => HauteurParagraphe(g, r.Value, police, largeurTexte)).ToArray();
            float hauteur = S(46) + hauteurs.Sum() + S(ECART) * (hauteurs.Length - 1) + S(16);
            Carte(g, new RectangleF(x, y, largeur, hauteur), "Ce qui s'est passé");
            float ty = y + S(46);
            for (int i = 0; i < _recits.Count; i++)
            {
                // Pastille orange ou rouge : le pire niveau atteint pendant l'épisode.
                Dessin.Remplir(g, Charte.Niveau(_recits[i].Key), new RectangleF(x + S(16), ty + S(5), S(10), S(10)), S(5));
                Paragraphe(g, _recits[i].Value, police, Charte.Texte, new RectangleF(x + S(16 + 18), ty, largeurTexte, hauteurs[i]));
                ty += hauteurs[i] + S(ECART);
            }
            return hauteur;
        }

        private void DessinerCartes(Graphics g, float x, float y, float largeur)
        {
            long durable = _gains.Where(a => a.Durable).Sum(a => a.Octets);
            long temporaire = _gains.Where(a => !a.Durable).Sum(a => a.Octets);
            int pics = Episodes().Count;
            PointHistorique plusGros = _points.OrderByDescending(p => p.PlusGrosseOctets).FirstOrDefault();

            float l = (largeur - 2 * S(ECART)) / 3f;
            // L'or est réservé aux gains durables (charte § 2).
            Chiffre(g, new RectangleF(x, y, l, S(HAUTEUR_CARTE)), Format.Go(durable), Charte.OrTexte, "rendus durablement",
                temporaire > 0 ? "et " + Format.Go(temporaire) + " dégonflés, temporaires" : "fermetures, modèles déchargés");
            Chiffre(g, new RectangleF(x + l + S(ECART), y, l, S(HAUTEUR_CARTE)), pics.ToString(), Charte.Texte,
                pics > 1 ? "pics au-dessus de " + SEUIL_PIC + " %" : "pic au-dessus de " + SEUIL_PIC + " %",
                pics == 0 ? "la mémoire n'a pas saturé" : "de mémoire engagée");
            Chiffre(g, new RectangleF(x + 2 * (l + S(ECART)), y, l, S(HAUTEUR_CARTE)),
                plusGros == null ? "–" : Format.Go(plusGros.PlusGrosseOctets), Charte.Texte, "plus gros consommateur",
                plusGros == null ? "pas encore de mesure" : plusGros.PlusGrosse);
        }

        private void Chiffre(Graphics g, RectangleF carte, string valeur, Color couleur, string libelle, string detail)
        {
            Carte(g, carte, null);
            Texte(g, valeur, Polices.Grasse(20f), couleur, carte.X + S(16), carte.Y + S(10));
            Texte(g, libelle, Polices.Normale(9.5f), Charte.Texte, carte.X + S(16), carte.Y + S(50));
            Font petite = Polices.Normale(9f);
            TexteCoupe(g, detail, petite, Charte.TexteSecond, new RectangleF(carte.X + S(16), carte.Y + S(70), carte.Width - S(28), S(18)));
        }

        private void DessinerCourbe(Graphics g, RectangleF carte)
        {
            Carte(g, carte, "Mémoire sur 24 heures");
            RectangleF cadre = new RectangleF(carte.X + S(56), carte.Y + S(52), carte.Width - S(56 + 20), carte.Height - S(52 + 64));
            Font petite = Polices.Normale(8.5f);
            {
                // Graduations : 0, 50 et 100 %, une heure repère toutes les 3 h.
                using (Pen filet = new Pen(Charte.Nuit700))
                    foreach (int pct in new[] { 0, 50, 100 })
                    {
                        g.DrawLine(filet, cadre.Left, Y(cadre, pct), cadre.Right, Y(cadre, pct));
                        TexteADroite(g, pct + " %", petite, Charte.TexteSecond, cadre.Left - S(8), Y(cadre, pct) - S(8));
                    }
                for (DateTime h = new DateTime(_debut.Year, _debut.Month, _debut.Day, _debut.Hour, 0, 0).AddHours(1); h < _fin; h = h.AddHours(1))
                    if (h.Hour % 3 == 0)
                        Texte(g, h.ToString("HH") + " h", petite, Charte.TexteSecond, X(cadre, h) - S(10), cadre.Bottom + S(6));

                Seuil(g, cadre, Seuils.CommitOrange, Charte.Ambre);
                Seuil(g, cadre, Seuils.CommitRouge, Charte.Rouge);

                if (_points.Count == 0)
                {
                    Font police = Polices.Normale(9.5f);
                    Texte(g, "Pas encore de mesure : la courbe se remplit au fil de la journée, une mesure par minute.",
                        police, Charte.TexteSecond, cadre.Left + S(16), cadre.Top + cadre.Height / 2 - S(10));
                }
                else
                {
                    Ligne(g, cadre, p => p.Processeur, Charte.TexteSecond, 1f, DashStyle.Dot);
                    Ligne(g, cadre, p => p.Disponible, Charte.TexteSecond, 1.2f, DashStyle.Solid);
                    Ligne(g, cadre, p => p.Commit, Charte.Vert, 2.2f, DashStyle.Solid);
                    DessinerGains(g, cadre);
                    NommerPics(g, cadre, petite);
                }
            }
            DessinerLegende(g, carte.X + S(56), carte.Bottom - S(30));
        }

        private void Seuil(Graphics g, RectangleF cadre, int pct, Color couleur)
        {
            using (Pen p = new Pen(Color.FromArgb(150, couleur), S(1)) { DashStyle = DashStyle.Dash })
                g.DrawLine(p, cadre.Left, Y(cadre, pct), cadre.Right, Y(cadre, pct));
        }

        // Ligne coupée là où RamWatch ne tournait pas, ou là où la valeur manque (processeur avant la 0.9.0).
        private void Ligne(Graphics g, RectangleF cadre, Func<PointHistorique, int> valeur, Color couleur, float epaisseur, DashStyle style)
        {
            using (Pen stylo = new Pen(couleur, S(epaisseur)) { LineJoin = LineJoin.Round, DashStyle = style })
                for (int i = 1; i < _points.Count; i++)
                {
                    if ((_points[i].Quand - _points[i - 1].Quand).TotalMinutes > TROU_MAX_MIN) continue;
                    if (valeur(_points[i - 1]) < 0 || valeur(_points[i]) < 0) continue;
                    g.DrawLine(stylo, X(cadre, _points[i - 1].Quand), Y(cadre, valeur(_points[i - 1])),
                        X(cadre, _points[i].Quand), Y(cadre, valeur(_points[i])));
                }
        }

        // Un point au pied de la courbe par gain : plein et or s'il est durable, creux sinon.
        private void DessinerGains(Graphics g, RectangleF cadre)
        {
            float rayon = S(3.5f);
            foreach (GainHistorique gain in _gains)
            {
                RectangleF point = new RectangleF(X(cadre, gain.Quand) - rayon, cadre.Bottom - 2 * rayon - S(2), 2 * rayon, 2 * rayon);
                if (gain.Durable) using (Brush b = new SolidBrush(Charte.Or)) g.FillEllipse(b, point);
                else using (Pen p = new Pen(Charte.TexteSecond, S(1.2f))) g.DrawEllipse(p, point);
            }
        }

        // Les plus hauts pics reçoivent le nom de l'appli la plus grosse à ce moment-là.
        private void NommerPics(Graphics g, RectangleF cadre, Font petite)
        {
            // Deux pics proches se nommaient l'un sur l'autre : une étiquette qui en chevauche une déjà
            // posée descend d'une ligne, puis d'une autre ; au-delà, on la laisse tomber.
            List<RectangleF> posees = new List<RectangleF>();
            foreach (PointHistorique sommet in Episodes().OrderByDescending(p => p.Commit).Take(NB_PICS_NOMMES))
            {
                string nom = string.IsNullOrEmpty(sommet.PlusGrosse) ? "" : sommet.PlusGrosse + " " + Format.Go(sommet.PlusGrosseOctets);
                string texte = sommet.Commit + " % · " + nom;
                Size t = TextRenderer.MeasureText(texte, petite);
                float x = Math.Min(X(cadre, sommet.Quand), cadre.Right - t.Width);
                for (int essai = 0; essai < 3; essai++)
                {
                    RectangleF r = new RectangleF(x, Y(cadre, sommet.Commit) - S(18) + essai * S(17), t.Width, S(16));
                    if (posees.Any(p => p.IntersectsWith(r))) continue;
                    posees.Add(r);
                    Texte(g, texte, petite, Charte.Texte, r.X, r.Y);
                    break;
                }
            }
        }

        private void DessinerLegende(Graphics g, float x, float y)
        {
            Font police = Polices.Normale(9f);
            {
                x = Repere(g, police, x, y, Charte.Vert, DashStyle.Solid, "Mémoire engagée");
                x = Repere(g, police, x, y, Charte.TexteSecond, DashStyle.Solid, "RAM libre");
                x = Repere(g, police, x, y, Charte.TexteSecond, DashStyle.Dot, "Processeur");
                x = Rond(g, police, x, y, true, "gain durable");
                Rond(g, police, x, y, false, "dégonflage, temporaire");
            }
        }

        private float Repere(Graphics g, Font police, float x, float y, Color couleur, DashStyle style, string texte)
        {
            using (Pen p = new Pen(couleur, S(2.2f)) { DashStyle = style }) g.DrawLine(p, x, y + S(8), x + S(16), y + S(8));
            Texte(g, texte, police, Charte.TexteSecond, x + S(22), y);
            return x + S(22) + TextRenderer.MeasureText(texte, police).Width + S(16);
        }

        private float Rond(Graphics g, Font police, float x, float y, bool durable, string texte)
        {
            RectangleF p = new RectangleF(x, y + S(4), S(8), S(8));
            if (durable) using (Brush b = new SolidBrush(Charte.Or)) g.FillEllipse(b, p);
            else using (Pen stylo = new Pen(Charte.TexteSecond, S(1.2f))) g.DrawEllipse(stylo, p);
            Texte(g, texte, police, Charte.TexteSecond, x + S(14), y);
            return x + S(14) + TextRenderer.MeasureText(texte, police).Width + S(16);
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
    }
}
