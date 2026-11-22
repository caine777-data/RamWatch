// Page Réglages de la grande fenêtre (0.9.0, étape 3) : reprend l'ancienne fenêtre Réglages
// (Général, Seuils d'alerte, Listes) aux couleurs de la charte, dessinée à la main.
// Chaque changement est enregistré aussitôt : il n'y a pas de bouton « Enregistrer » à oublier.

using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;

namespace RamWatch
{
    internal sealed class PageReglages : PageDessinee
    {
        private const int MARGE = 24, ECART = 12;
        private const int NB_APPLIS_PROPOSEES = 20;
        private const int LARGEUR_PAS = 104, ECART_COLONNES = 12;

        private readonly Reglages _reglages;
        private readonly Action<bool> _definirModeAuto;
        private readonly Action _basculerEfficacite;
        private readonly Action<string> _definirTheme;
        private readonly Func<List<GroupeProcessus>> _groupes;

        public PageReglages(Reglages reglages, Action<bool> definirModeAuto, Action basculerEfficacite, Action<string> definirTheme,
            Func<List<GroupeProcessus>> groupes)
        {
            _reglages = reglages;
            _definirModeAuto = definirModeAuto;
            _basculerEfficacite = basculerEfficacite;
            _definirTheme = definirTheme;
            _groupes = groupes;
        }

        // Tout est relu au dessin : les réglages sont en mémoire, la clé de démarrage se lit en quelques microsecondes.
        public override bool Actualiser() { return false; }

        protected override void DessinerPage(Graphics g, RectangleF zone)
        {
            float x = zone.X + S(MARGE), largeur = zone.Width - 2 * S(MARGE);
            float apresTitre = TitrePage(g, "Réglages", x, zone.Y + S(20));
            Font police = Polices.Normale(9.5f);
            Texte(g, "Chaque changement s'enregistre aussitôt.", police, Charte.TexteSecond, apresTitre, zone.Y + S(27));

            RectangleF visible = new RectangleF(x, zone.Y + S(64), largeur, zone.Bottom - S(MARGE) - zone.Y - S(64));
            float y = DebutDefilement(g, visible);
            float l = largeur - S(12); // place de l'ascenseur
            y = DessinerGeneral(g, x, y, l) + S(ECART);
            y = DessinerSeuils(g, x, y, l) + S(ECART);
            y = DessinerListes(g, x, y, l);
            Font petite = Polices.Normale(9f);
            Texte(g, "RamWatch " + Programme.VERSION, petite, Charte.TexteSecond, x, y + S(14));
            FinDefilement(g, y + S(36));
        }

        // --- Général -----------------------------------------------------------

        private float DessinerGeneral(Graphics g, float x, float y, float largeur)
        {
            RectangleF carte = new RectangleF(x, y, largeur, S(48 + 5 * 56));
            Carte(g, carte, "Général");
            float yLigne = carte.Y + S(48);
            bool demarrage = Demarrage.EstActif();
            yLigne = LigneInterrupteur(g, "demarrage", carte, yLigne, "Lancer au démarrage de Windows",
                "RamWatch s'installe près de l'horloge à chaque session.", demarrage, delegate { Demarrage.Activer(!demarrage); });
            yLigne = LigneInterrupteur(g, "auto", carte, yLigne, "Mode automatique",
                "Dégonfle et ferme les applis inactives quand la mémoire sature.", _reglages.ModeAuto,
                delegate { _definirModeAuto(!_reglages.ModeAuto); });
            yLigne = LigneInterrupteur(g, "efficacite", carte, yLigne, "Mode efficacité",
                "Pendant un jeu ou une tâche lourde, ralentit les applis endormies en arrière-plan.", _reglages.ModeEfficacite,
                _basculerEfficacite);
            yLigne = LigneInterrupteur(g, "carte", carte, yLigne, "Libérer la carte graphique pour jouer",
                "Au début d'une partie, ComfyUI et Ollama rendent la mémoire de la carte qu'ils gardent au repos.",
                _reglages.LibererCartePourJouer,
                delegate { _reglages.LibererCartePourJouer = !_reglages.LibererCartePourJouer; _reglages.Enregistrer(); });
            LigneTheme(g, carte, yLigne);
            return carte.Bottom;
        }

        // Thème : trois choix côte à côte à droite, celui en cours en vert comme un interrupteur actif.
        private void LigneTheme(Graphics g, RectangleF carte, float y)
        {
            Texte(g, "Thème", Polices.Normale(10f), Charte.Texte, carte.X + S(16), y + S(6));
            Font petite = Polices.Normale(9f);
            Texte(g, "Automatique suit le mode clair ou sombre de Windows.", petite, Charte.TexteSecond, carte.X + S(16), y + S(27));

            string[] choix = { Charte.THEME_AUTO, Charte.THEME_CLAIR, Charte.THEME_SOMBRE };
            string enCours = _reglages.Theme ?? Charte.THEME_AUTO;
            Font police = Polices.Normale(9.5f);
            {
                float[] largeurs = choix.Select(c => TextRenderer.MeasureText(c, police).Width + S(24)).ToArray();
                float x = carte.Right - S(16) - largeurs.Sum() - S(4) * (choix.Length - 1);
                for (int i = 0; i < choix.Length; i++)
                {
                    RectangleF r = new RectangleF(x, y + S(10), largeurs[i], S(30));
                    string id = "theme:" + choix[i], valeur = choix[i];
                    bool actif = enCours == valeur;
                    Dessin.Remplir(g, actif ? Charte.Vert : Survol == id ? Charte.Nuit600 : Charte.Nuit700, r, S(15));
                    TextRenderer.DrawText(g, valeur, police, Rectangle.Round(r), actif ? Charte.EncreAplat : Charte.Texte,
                        TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding | TextFormatFlags.PreserveGraphicsClipping);
                    if (!actif) Cliquable(id, r, delegate { _definirTheme(valeur); });
                    x += largeurs[i] + S(4);
                }
            }
        }

        // Une ligne entière cliquable : le libellé, son explication, l'interrupteur à droite.
        private float LigneInterrupteur(Graphics g, string id, RectangleF carte, float y, string libelle, string explication,
            bool actif, Action clic)
        {
            RectangleF ligne = new RectangleF(carte.X + S(8), y, carte.Width - S(16), S(50));
            if (Survol == id) Dessin.Remplir(g, Charte.Nuit700, ligne, S(8));
            Texte(g, libelle, Polices.Normale(10f), Charte.Texte, carte.X + S(16), y + S(6));
            Texte(g, explication, Polices.Normale(9f), Charte.TexteSecond, carte.X + S(16), y + S(27));
            RectangleF rail = new RectangleF(carte.Right - S(16 + 40), y + S(14), S(40), S(22));
            Dessin.Remplir(g, actif ? Charte.Vert : Charte.Nuit600, rail, S(11));
            float r = S(8), cx = actif ? rail.Right - S(11) : rail.X + S(11);
            using (Brush blanc = new SolidBrush(Color.White)) g.FillEllipse(blanc, cx - r, rail.Y + S(3), 2 * r, 2 * r);
            Cliquable(id, ligne, clic);
            return y + S(56);
        }

        // --- Seuils ------------------------------------------------------------

        private float DessinerSeuils(Graphics g, float x, float y, float largeur)
        {
            RectangleF carte = new RectangleF(x, y, largeur, S(48 + 28 + 3 * 44 + 52));
            Carte(g, carte, "Seuils d'alerte");
            float xColonnes = carte.Right - S(16) - 3 * S(LARGEUR_PAS) - 2 * S(ECART_COLONNES) - S(36);

            // En-têtes : une pastille de la couleur du niveau devant chaque colonne.
            string[] noms = { "orange", "rouge", "critique" };
            Color[] couleurs = { Charte.Ambre, Charte.Rouge, Charte.Rouge };
            Font petite = Polices.Normale(9f);
            for (int i = 0; i < 3; i++)
            {
                float xc = xColonnes + i * S(LARGEUR_PAS + ECART_COLONNES);
                Size t = TextRenderer.MeasureText(noms[i], petite);
                float xt = xc + (S(LARGEUR_PAS) - t.Width - S(12)) / 2;
                using (Brush b = new SolidBrush(couleurs[i])) g.FillEllipse(b, xt, carte.Y + S(52), S(8), S(8));
                Texte(g, noms[i], petite, Charte.TexteSecond, xt + S(12), carte.Y + S(48));
            }

            ValeursSeuils v = _reglages.Seuils;
            float yLigne = carte.Y + S(76);
            yLigne = LigneSeuils(g, carte, xColonnes, yLigne, "Mémoire engagée", "%",
                new Func<int>[] { () => v.CommitOrange, () => v.CommitRouge, () => v.CommitCritique },
                new Action<int>[] { n => v.CommitOrange = n, n => v.CommitRouge = n, n => v.CommitCritique = n });
            yLigne = LigneSeuils(g, carte, xColonnes, yLigne, "RAM disponible", "%",
                new Func<int>[] { () => v.RamOrange, () => v.RamRouge },
                new Action<int>[] { n => v.RamOrange = n, n => v.RamRouge = n });
            yLigne = LigneSeuils(g, carte, xColonnes, yLigne, "Inactivité avant d'agir", "min",
                new Func<int>[] { () => v.InactiviteMin }, new Action<int>[] { n => v.InactiviteMin = n });

            Bouton(g, "retablir", "Rétablir les valeurs conseillées", carte.X + S(16), yLigne + S(4), false, true, delegate
            {
                _reglages.Seuils = new ValeursSeuils();
                Seuils.Utiliser(_reglages.Seuils);
                _reglages.Enregistrer();
            });
            return carte.Bottom;
        }

        private float LigneSeuils(Graphics g, RectangleF carte, float xColonnes, float y, string libelle, string unite,
            Func<int>[] lire, Action<int>[] ecrire)
        {
            Font police = Polices.Normale(10f);
            {
                Texte(g, libelle, police, Charte.Texte, carte.X + S(16), y + S(7));
                for (int i = 0; i < lire.Length; i++)
                    PasAPas(g, libelle + i, xColonnes + i * S(LARGEUR_PAS + ECART_COLONNES), y, lire[i], ecrire[i]);
                Texte(g, unite, police, Charte.TexteSecond, xColonnes + 3 * S(LARGEUR_PAS + ECART_COLONNES) - S(4), y + S(7));
            }
            return y + S(44);
        }

        // Champ « − valeur + » : un clic change la valeur d'un cran, enregistrée aussitôt.
        private void PasAPas(Graphics g, string id, float x, float y, Func<int> lire, Action<int> ecrire)
        {
            RectangleF champ = new RectangleF(x, y, S(LARGEUR_PAS), S(34));
            Dessin.Contour(g, Charte.Nuit700, champ, S(8), S(1));
            RectangleF moins = new RectangleF(champ.X, champ.Y, S(32), champ.Height);
            RectangleF plus = new RectangleF(champ.Right - S(32), champ.Y, S(32), champ.Height);
            if (Survol == id + "-") Dessin.Remplir(g, Charte.Nuit600, RectangleF.Inflate(moins, -S(3), -S(3)), S(6));
            if (Survol == id + "+") Dessin.Remplir(g, Charte.Nuit600, RectangleF.Inflate(plus, -S(3), -S(3)), S(6));
            Font police = Polices.Normale(10.5f);
            {
                TextRenderer.DrawText(g, "−", police, Rectangle.Round(moins), Charte.Texte, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.PreserveGraphicsClipping);
                TextRenderer.DrawText(g, "+", police, Rectangle.Round(plus), Charte.Texte, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.PreserveGraphicsClipping);
                TextRenderer.DrawText(g, lire().ToString(), police, Rectangle.Round(champ), Charte.Texte,
                    TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.PreserveGraphicsClipping);
            }
            Cliquable(id + "-", moins, delegate { ChangerSeuil(ecrire, lire() - 1); });
            Cliquable(id + "+", plus, delegate { ChangerSeuil(ecrire, lire() + 1); });
        }

        private void ChangerSeuil(Action<int> ecrire, int valeur)
        {
            ecrire(valeur);
            _reglages.Seuils.Corriger(); // garde l'ordre orange, rouge, critique : peut décaler les voisins
            _reglages.Enregistrer();
        }

        // --- Listes ------------------------------------------------------------

        private float DessinerListes(Graphics g, float x, float y, float largeur)
        {
            // Hauteur connue seulement une fois les puces placées : on dessine le fond d'abord, avec
            // la hauteur calculée à blanc par le même code (mesure sans dessin).
            float hauteur = Listes(g, x, y, largeur, false) - y;
            Carte(g, new RectangleF(x, y, largeur, hauteur), "Listes");
            Listes(g, x, y, largeur, true);
            return y + hauteur;
        }

        private float Listes(Graphics g, float x, float y, float largeur, bool dessiner)
        {
            float yBloc = y + S(48);
            yBloc = BlocListe(g, x, yBloc, largeur, "Jamais fermer", "Protégées, même quand la mémoire sature.", _reglages.Jamais, false, dessiner);
            yBloc = BlocListe(g, x, yBloc, largeur, "Fermer sans demander", "Avec un préavis de 10 s, que vous pouvez annuler.", _reglages.Sacrifiables, false, dessiner);
            yBloc = BlocListe(g, x, yBloc, largeur, "Applis à mettre de côté", "Fermées d'un clic, ou pour jouer, puis rouvertes.", _reglages.AvantDeJouer, true, dessiner);
            return yBloc + S(4);
        }

        private float BlocListe(Graphics g, float x, float y, float largeur, string titre, string explication,
            List<string> liste, bool sansLanceurs, bool dessiner)
        {
            if (dessiner)
            {
                Texte(g, titre, Polices.Normale(10f), Charte.Texte, x + S(16), y);
                Texte(g, explication, Polices.Normale(9f), Charte.TexteSecond, x + S(16), y + S(21));
            }
            float xPuce = x + S(16), yPuce = y + S(46), droite = x + largeur - S(16);
            Dictionary<string, string> libelles = LibellesEnCours();
            foreach (string nom in liste.OrderBy(n => n))
            {
                string libelle;
                if (!libelles.TryGetValue(nom, out libelle)) libelle = nom;
                string cible = nom;
                Puce(g, "puce:" + titre + ":" + nom, libelle + "  ✕", false, x + S(16), ref xPuce, ref yPuce, droite, dessiner,
                    delegate { _reglages.Retirer(liste, cible); });
            }
            Puce(g, "ajouter:" + titre, "+ Ajouter", true, x + S(16), ref xPuce, ref yPuce, droite, dessiner,
                delegate { ProposerAjout(liste, sansLanceurs); });
            return yPuce + S(30 + 18);
        }

        // Puce arrondie : une appli de la liste (clic : la retirer) ou « + Ajouter » en vert.
        private void Puce(Graphics g, string id, string texte, bool ajout, float xDebut, ref float x, ref float y, float droite, bool dessiner, Action clic)
        {
            Font police = Polices.Normale(9.5f);
            {
                float l = TextRenderer.MeasureText(texte, police).Width + S(24);
                // Passage à la ligne quand la puce ne tient plus, sauf en début de ligne (puce très longue).
                if (x + l > droite && x > xDebut) { x = xDebut; y += S(36); }
                RectangleF r = new RectangleF(x, y, l, S(30));
                if (dessiner)
                {
                    bool survole = Survol == id;
                    if (ajout) Dessin.Contour(g, survole ? Charte.VertClair : Charte.Vert, r, S(15), S(1));
                    else Dessin.Remplir(g, survole ? Charte.Nuit600 : Charte.Nuit700, r, S(15));
                    TextRenderer.DrawText(g, texte, police, Rectangle.Round(r), ajout ? Charte.VertClair : Charte.Texte,
                        TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding | TextFormatFlags.PreserveGraphicsClipping);
                    Cliquable(id, r, clic);
                }
                x += l + S(8);
            }
        }

        private void ProposerAjout(List<string> liste, bool sansLanceurs)
        {
            if (Hote == null) return;
            ContextMenuStrip menu = new ContextMenuStrip { ShowImageMargin = false, Renderer = new RenduMenu() };
            menu.BackColor = Charte.Nuit800;
            menu.ForeColor = Charte.Texte;
            IEnumerable<GroupeProcessus> candidats = (_groupes() ?? new List<GroupeProcessus>())
                .Where(a => a.Libelle != a.Nom || a.PriveeOctets >= 50L * 1024 * 1024) // les applis qui ont un nom lisible
                .Where(a => !Protections.EstUnJeu(a) && !Protections.EstComposantWindows(a) && !(sansLanceurs && Protections.EstLanceur(a)))
                .Where(a => !liste.Any(n => string.Equals(n, a.Nom, StringComparison.OrdinalIgnoreCase)))
                .Take(NB_APPLIS_PROPOSEES)
                .OrderBy(a => a.Libelle);
            foreach (GroupeProcessus a in candidats)
            {
                string nom = a.Nom;
                menu.Items.Add(a.Libelle, null, delegate { _reglages.Ajouter(liste, nom); Hote.Invalidate(); });
            }
            if (menu.Items.Count == 0) menu.Items.Add("Aucune autre appli ouverte").Enabled = false;
            menu.Show(Hote, Hote.PointToClient(Cursor.Position));
        }

        private Dictionary<string, string> LibellesEnCours()
        {
            Dictionary<string, string> libelles = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            foreach (GroupeProcessus a in _groupes() ?? new List<GroupeProcessus>()) libelles[a.Nom] = a.Libelle;
            return libelles;
        }

        // Menu déroulant aux couleurs de la charte : survol en Nuit 600, sans bordure claire.
        private sealed class RenduMenu : ToolStripProfessionalRenderer
        {
            protected override void OnRenderMenuItemBackground(ToolStripItemRenderEventArgs e)
            {
                Color fond = e.Item.Selected && e.Item.Enabled ? Charte.Nuit600 : Charte.Nuit800;
                using (Brush b = new SolidBrush(fond)) e.Graphics.FillRectangle(b, new Rectangle(Point.Empty, e.Item.Size));
            }

            protected override void OnRenderToolStripBorder(ToolStripRenderEventArgs e)
            {
                using (Pen p = new Pen(Charte.Nuit700)) e.Graphics.DrawRectangle(p, 0, 0, e.AffectedBounds.Width - 1, e.AffectedBounds.Height - 1);
            }

            protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e)
            {
                e.TextColor = e.Item.Enabled ? Charte.Texte : Charte.TexteSecond;
                base.OnRenderItemText(e);
            }
        }
    }
}
