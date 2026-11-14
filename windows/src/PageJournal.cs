// Page Journal de la grande fenêtre (0.9.0, étape 3) : ce que RamWatch a fait, jour par jour,
// la plus récente en haut. Le fichier texte reste la référence (bouton « Ouvrir le fichier »).

using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.Linq;

namespace RamWatch
{
    internal sealed class PageJournal : PageDessinee
    {
        private const int MARGE = 24;
        private const int NB_LIGNES = 300;              // un peu plus d'une semaine d'activité ordinaire
        private const int HAUTEUR_LIGNE = 26, HAUTEUR_JOUR = 40;
        private const int RELECTURE_S = 5;
        private const int LARGEUR_ACTION = 14;          // colonne de l'action dans le fichier (Journal.Ecrire)

        private static readonly CultureInfo Francais = new CultureInfo("fr-FR");
        // Ce qui a rendu de la mémoire, et ce qui demande un regard : le reste est écrit sans couleur.
        private static readonly HashSet<string> Reussites = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
            { "Fermé", "Libéré", "Redémarré", "Dégonflé", "Préparation" };
        private static readonly HashSet<string> Alertes = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
            { "Fuite", "Emballé", "Inhabituel", "Résiste", "Échec", "Non fermé", "Non redémarré", "Non relancé", "Forcé" };

        private sealed class Entree
        {
            public DateTime Jour;
            public string Heure, Action, Texte;
        }

        private List<Entree> _entrees = new List<Entree>();
        private DateTime _relecture = DateTime.MinValue;

        public override bool Actualiser()
        {
            if (DateTime.Now < _relecture) return false;
            _relecture = DateTime.Now.AddSeconds(RELECTURE_S);
            List<Entree> entrees = new List<Entree>();
            foreach (string ligne in Journal.DernieresLignes(NB_LIGNES))
            {
                // « 2026-11-14 10:54:03  Libéré        ComfyUI : … » : date, heure, action sur 14 caractères, le reste.
                DateTime jour;
                if (ligne.Length < 22 || !DateTime.TryParseExact(ligne.Substring(0, 10), "yyyy-MM-dd",
                    CultureInfo.InvariantCulture, DateTimeStyles.None, out jour)) continue;
                string reste = ligne.Substring(21);
                bool court = reste.Length <= LARGEUR_ACTION;
                entrees.Add(new Entree
                {
                    Jour = jour,
                    Heure = ligne.Substring(11, 5),
                    Action = (court ? reste : reste.Substring(0, LARGEUR_ACTION)).Trim(),
                    Texte = court ? "" : reste.Substring(LARGEUR_ACTION).Trim()
                });
            }
            _entrees = entrees;
            return false;
        }

        protected override void DessinerPage(Graphics g, RectangleF zone)
        {
            float x = zone.X + S(MARGE), largeur = zone.Width - 2 * S(MARGE);
            TitrePage(g, "Journal", x, zone.Y + S(20)); // seul sur sa ligne, avec le bouton à droite
            float lBouton;
            using (Font police = new Font(Charte.POLICE, 9.5f))
                lBouton = System.Windows.Forms.TextRenderer.MeasureText("Ouvrir le fichier", police).Width + S(28);
            Bouton(g, "fichier", "Ouvrir le fichier", x + largeur - lBouton, zone.Y + S(18), false, true, Journal.Ouvrir);

            RectangleF carte = new RectangleF(x, zone.Y + S(64), largeur, zone.Bottom - S(MARGE) - zone.Y - S(64));
            Carte(g, carte, null);
            if (_entrees.Count == 0)
            {
                HibouVide(g, carte.X + carte.Width / 2, carte.Y + carte.Height / 2 - S(70), "Rien à signaler, le hibou veille.");
                return;
            }

            RectangleF visible = RectangleF.Inflate(carte, -S(4), -S(8));
            float y = DebutDefilement(g, visible);
            DateTime jourCourant = DateTime.MinValue;
            using (Font jourPolice = new Font(Charte.POLICE_GRASSE, 10f))
            using (Font police = new Font(Charte.POLICE, 9.5f))
            using (Pen filet = new Pen(Charte.Nuit700))
                foreach (Entree e in _entrees)
                {
                    if (e.Jour != jourCourant)
                    {
                        if (jourCourant != DateTime.MinValue) g.DrawLine(filet, carte.X + S(16), y + S(6), carte.Right - S(16), y + S(6));
                        jourCourant = e.Jour;
                        Texte(g, NomDuJour(e.Jour), jourPolice, Charte.Texte, carte.X + S(16), y + S(14));
                        y += S(HAUTEUR_JOUR);
                    }
                    Color couleur = Reussites.Contains(e.Action) ? Charte.VertClair : Alertes.Contains(e.Action) ? Charte.AmbreTexte : Charte.TexteSecond;
                    Texte(g, e.Heure, police, Charte.TexteSecond, carte.X + S(16), y);
                    TexteCoupe(g, e.Action, police, couleur, new RectangleF(carte.X + S(70), y, S(110), S(20)));
                    TexteCoupe(g, e.Texte, police, Charte.Texte, new RectangleF(carte.X + S(186), y, carte.Right - S(28) - carte.X - S(186), S(20)));
                    y += S(HAUTEUR_LIGNE);
                }
            FinDefilement(g, y);
        }

        private static string NomDuJour(DateTime jour)
        {
            if (jour == DateTime.Today) return "Aujourd'hui";
            if (jour == DateTime.Today.AddDays(-1)) return "Hier";
            string nom = jour.ToString("dddd d MMMM", Francais);
            return char.ToUpper(nom[0]) + nom.Substring(1);
        }
    }
}
