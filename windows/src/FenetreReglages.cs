// Fenêtre Réglages, harmonisée avec le panneau (version 0.5.1) : trois cartes
// arrondies (Général, Seuils, Listes), de vrais interrupteurs, des champs « − valeur + »
// et des puces arrondies, dessinés par les contrôles maison de Controles.cs.
//
// Chaque changement est enregistré aussitôt : il n'y a pas de bouton « Enregistrer » à oublier.

using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;

namespace RamWatch
{
    internal sealed class FenetreReglages : Form
    {
        private const int LARGEUR = 500;
        private const int HAUTEUR = 700;               // hauteur de départ, ajustée ensuite au contenu
        private const double PART_MAX_ECRAN = 0.9;
        private const int MARGE = 20;
        private const int NB_APPLIS_PROPOSEES = 20;
        private const int DWMWA_USE_IMMERSIVE_DARK_MODE = 20;

        // Seuils rangés en trois colonnes (orange, rouge, critique) alignées d'une ligne à l'autre.
        private const int NB_COLONNES_SEUILS = 3;
        private const int LARGEUR_PAS = 72;
        private const int ECART_COLONNES = 6;

        private sealed class LienSeuil
        {
            public PasAPas Champ;
            public Func<ValeursSeuils, int> Lire;
            public Action<ValeursSeuils, int> Ecrire;
        }

        private readonly Reglages _reglages;
        private readonly Action<bool> _definirModeAuto;
        private readonly Func<List<GroupeProcessus>> _groupesEnCours;
        private readonly Theme.Palette _palette = Theme.Courante();
        private readonly float _echelle;
        private readonly Font _policeIcones;
        private readonly FlowLayoutPanel _contenu;
        private readonly List<LienSeuil> _seuils = new List<LienSeuil>();
        private readonly List<Action> _rafraichirListes = new List<Action>();
        private bool _enChargement;

        public FenetreReglages(Reglages reglages, Action<bool> definirModeAuto, Func<List<GroupeProcessus>> groupesEnCours)
        {
            _reglages = reglages;
            _definirModeAuto = definirModeAuto;
            _groupesEnCours = groupesEnCours;

            Text = "Réglages de RamWatch";
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); // le hibou, embarqué dans l'exe
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            Font = new Font("Segoe UI", 10f);
            BackColor = _palette.Fond;
            ForeColor = _palette.Texte;
            using (Graphics g = CreateGraphics()) _echelle = g.DpiX / 96f;
            _policeIcones = new Font(Glyphes.NomPolice(), 8f);
            ClientSize = new Size(S(LARGEUR), S(HAUTEUR));

            _contenu = new FlowLayoutPanel
            {
                Dock = DockStyle.Fill,
                FlowDirection = FlowDirection.TopDown,
                WrapContents = false,
                AutoScroll = true,
                Padding = new Padding(S(MARGE), S(18), S(MARGE), S(12))
            };
            Controls.Add(_contenu);
            // Barre de défilement sombre en mode sombre (thème interne de l'Explorateur, Windows 10 1809 et plus).
            // Fait ici, une fois _contenu créé : dans OnHandleCreated, il n'existait pas encore (plantage du 2026-11-07).
            if (EstSombre) Natif.SetWindowTheme(_contenu.Handle, "DarkMode_Explorer", null);
            Construire();
            AjusterHauteur();
        }

        // Toute la fenêtre tient sans défilement quand l'écran le permet ; sinon 90 % de sa hauteur.
        private void AjusterHauteur()
        {
            _contenu.PerformLayout();
            Control dernier = _contenu.Controls[_contenu.Controls.Count - 1];
            int voulue = dernier.Bottom + dernier.Margin.Bottom + _contenu.Padding.Bottom;
            int maximum = (int)(Screen.FromPoint(Cursor.Position).WorkingArea.Height * PART_MAX_ECRAN);
            ClientSize = new Size(ClientSize.Width, Math.Min(voulue, maximum));
        }

        private int S(float valeur) { return (int)(valeur * _echelle); }

        // Largeur d'une carte : la fenêtre moins ses marges et la place d'une barre de défilement.
        private int LargeurCarte { get { return S(LARGEUR - 2 * MARGE) - SystemInformation.VerticalScrollBarWidth; } }

        private int LargeurDansCarte { get { return LargeurCarte - S(28); } }

        // Barre de titre sombre quand Windows est en mode sombre, comme les applis natives.
        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            int sombre = EstSombre ? 1 : 0;
            Natif.DwmSetWindowAttribute(Handle, DWMWA_USE_IMMERSIVE_DARK_MODE, ref sombre, sizeof(int));
            // Ne pas toucher à _contenu ici : CreateGraphics(), dans le constructeur, déclenche cette
            // méthode AVANT que _contenu existe. Sa barre de défilement est réglée dans le constructeur.
        }

        private bool EstSombre { get { return _palette.Fond.GetBrightness() < 0.5f; } }

        private void Construire()
        {
            _contenu.Controls.Add(Entete());

            Carte general = NouvelleCarte("Général");
            Interrupteur demarrage = new Interrupteur("Lancer au démarrage de Windows", "RamWatch s'installe près de l'horloge à chaque session.",
                Demarrage.EstActif(), LargeurDansCarte, _echelle, _palette);
            demarrage.ChangementEtat += delegate { Demarrage.Activer(demarrage.Active); };
            Interrupteur auto = new Interrupteur("Mode automatique", "Dégonfle et ferme les applis inactives quand la mémoire sature.",
                _reglages.ModeAuto, LargeurDansCarte, _echelle, _palette);
            auto.ChangementEtat += delegate { _definirModeAuto(auto.Active); };
            general.Controls.Add(demarrage);
            general.Controls.Add(auto);

            Carte seuils = NouvelleCarte("Seuils d'alerte");
            seuils.Controls.Add(LigneEntetes());
            seuils.Controls.Add(LigneSeuils("Mémoire engagée", "%",
                Lien(v => v.CommitOrange, (v, x) => v.CommitOrange = x),
                Lien(v => v.CommitRouge, (v, x) => v.CommitRouge = x),
                Lien(v => v.CommitCritique, (v, x) => v.CommitCritique = x)));
            seuils.Controls.Add(LigneSeuils("RAM disponible", "%",
                Lien(v => v.RamOrange, (v, x) => v.RamOrange = x),
                Lien(v => v.RamRouge, (v, x) => v.RamRouge = x)));
            seuils.Controls.Add(LigneSeuils("Inactivité avant d'agir", "min",
                Lien(v => v.InactiviteMin, (v, x) => v.InactiviteMin = x)));
            seuils.Controls.Add(LienRetablir());

            Carte listes = NouvelleCarte("Listes");
            BlocListe(listes, "Jamais fermer", "Protégées, même quand la mémoire sature.", _reglages.Jamais, false);
            BlocListe(listes, "Fermer sans demander", "Avec un préavis de 10 s, que vous pouvez annuler.", _reglages.Sacrifiables, false);
            BlocListe(listes, "Fermer avant de jouer", "Relancées à la fin de la partie.", _reglages.AvantDeJouer, true);

            _contenu.Controls.Add(Etiquette("Chaque changement s'enregistre aussitôt.", PolicePetite(), _palette.TexteSecondaire, 0));
        }

        // --- Briques ------------------------------------------------------------

        private Font PolicePetite() { return new Font("Segoe UI", 8.5f); }

        private Control Entete()
        {
            Panel entete = new Panel { Width = LargeurCarte, Height = S(52), Margin = new Padding(0, 0, 0, S(10)) };
            PictureBox hibou = new PictureBox
            {
                Image = new Icon(Icon, S(40), S(40)).ToBitmap(),
                SizeMode = PictureBoxSizeMode.Zoom,
                Size = new Size(S(40), S(40)),
                Location = new Point(0, S(4))
            };
            entete.Controls.Add(hibou);
            entete.Controls.Add(new Label { Text = "Réglages", Font = new Font("Segoe UI Semibold", 15f), ForeColor = _palette.Texte, AutoSize = true, Location = new Point(S(52), 0) });
            entete.Controls.Add(new Label { Text = "RamWatch " + Programme.VERSION, Font = PolicePetite(), ForeColor = _palette.TexteSecondaire, AutoSize = true, Location = new Point(S(54), S(31)) });
            return entete;
        }

        private Carte NouvelleCarte(string titre)
        {
            Carte carte = new Carte(LargeurCarte, _echelle, _palette);
            carte.Controls.Add(Etiquette(titre, new Font("Segoe UI Semibold", 10.5f), _palette.Texte, S(6)));
            _contenu.Controls.Add(carte);
            return carte;
        }

        private Label Etiquette(string texte, Font police, Color couleur, int margeBasse)
        {
            return new Label
            {
                Text = texte, Font = police, ForeColor = couleur, AutoSize = true, BackColor = Color.Transparent,
                MaximumSize = new Size(LargeurDansCarte, 0), Margin = new Padding(0, 0, 0, margeBasse), UseMnemonic = false
            };
        }

        // --- Seuils -------------------------------------------------------------

        private int LargeurLibelleSeuil
        {
            get { return LargeurDansCarte - NB_COLONNES_SEUILS * S(LARGEUR_PAS + ECART_COLONNES) - S(30); }
        }

        private int XColonne(int i) { return LargeurLibelleSeuil + i * S(LARGEUR_PAS + ECART_COLONNES); }

        private static LienSeuil Lien(Func<ValeursSeuils, int> lire, Action<ValeursSeuils, int> ecrire)
        {
            return new LienSeuil { Lire = lire, Ecrire = ecrire };
        }

        // Pastille de couleur devant chaque en-tête : on voit d'un coup d'œil à quel niveau d'alerte correspond la colonne.
        private Control LigneEntetes()
        {
            string[] noms = { "orange", "rouge", "critique" };
            Color[] couleurs = { Theme.Orange, Theme.Rouge, Color.FromArgb(0xA3, 0x2D, 0x2D) };
            Panel ligne = new Panel { Width = LargeurDansCarte, Height = S(20), BackColor = Color.Transparent, Margin = new Padding(0, 0, 0, S(2)) };
            ligne.Paint += delegate(object sender, PaintEventArgs e)
            {
                e.Graphics.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
                Font police = PolicePetite();
                for (int i = 0; i < noms.Length; i++)
                {
                    int largeurTexte = TextRenderer.MeasureText(noms[i], police, Size.Empty, TextFormatFlags.NoPadding).Width;
                    int x = XColonne(i) + (S(LARGEUR_PAS) - largeurTexte - S(10)) / 2;
                    using (Brush point = new SolidBrush(couleurs[i])) e.Graphics.FillEllipse(point, x, S(6), S(7), S(7));
                    TextRenderer.DrawText(e.Graphics, noms[i], police, new Point(x + S(10), S(2)), _palette.TexteSecondaire, TextFormatFlags.NoPadding);
                }
            };
            return ligne;
        }

        private Control LigneSeuils(string libelle, string unite, params LienSeuil[] liens)
        {
            Panel ligne = new Panel { Width = LargeurDansCarte, Height = S(36), BackColor = Color.Transparent, Margin = new Padding(0) };
            ligne.Controls.Add(new Label
            {
                Text = libelle, ForeColor = _palette.Texte, BackColor = Color.Transparent, AutoSize = false,
                Width = LargeurLibelleSeuil, Height = S(30), TextAlign = ContentAlignment.MiddleLeft, Location = Point.Empty
            });
            for (int i = 0; i < liens.Length; i++)
            {
                LienSeuil courant = liens[i];
                courant.Champ = new PasAPas(1, 240, courant.Lire(_reglages.Seuils), S(LARGEUR_PAS), _echelle, _palette)
                {
                    Location = new Point(XColonne(i), 0),
                    AccessibleName = libelle + ", seuil " + (i == 0 ? "orange" : i == 1 ? "rouge" : "critique")
                };
                courant.Champ.ChangementValeur += delegate { ChangerSeuil(courant); };
                ligne.Controls.Add(courant.Champ);
                _seuils.Add(courant);
            }
            ligne.Controls.Add(new Label
            {
                Text = unite, ForeColor = _palette.TexteSecondaire, BackColor = Color.Transparent, AutoSize = true,
                Location = new Point(XColonne(NB_COLONNES_SEUILS) - S(2), S(6))
            });
            return ligne;
        }

        private Control LienRetablir()
        {
            LinkLabel retablir = new LinkLabel
            {
                Text = "Rétablir les valeurs conseillées", AutoSize = true, BackColor = Color.Transparent,
                LinkColor = Dessin.Accent, ActiveLinkColor = Dessin.Accent, LinkBehavior = LinkBehavior.HoverUnderline,
                Font = PolicePetite(), Margin = new Padding(0, S(4), 0, S(4))
            };
            retablir.LinkClicked += delegate
            {
                _reglages.Seuils = new ValeursSeuils();
                Seuils.Utiliser(_reglages.Seuils);
                _reglages.Enregistrer();
                RafraichirSeuils();
            };
            return retablir;
        }

        private void ChangerSeuil(LienSeuil lien)
        {
            if (_enChargement) return;
            lien.Ecrire(_reglages.Seuils, lien.Champ.Valeur);
            _reglages.Seuils.Corriger();
            _reglages.Enregistrer();
            RafraichirSeuils(); // Corriger a pu décaler les autres seuils pour garder l'ordre
        }

        private void RafraichirSeuils()
        {
            _enChargement = true;
            foreach (LienSeuil lien in _seuils) lien.Champ.Afficher(lien.Lire(_reglages.Seuils));
            _enChargement = false;
        }

        // --- Listes -------------------------------------------------------------

        private void BlocListe(Carte carte, string titre, string explication, List<string> liste, bool sansLanceurs)
        {
            carte.Controls.Add(Etiquette(titre, Font, _palette.Texte, 0));
            carte.Controls.Add(Etiquette(explication, PolicePetite(), _palette.TexteSecondaire, S(6)));
            FlowLayoutPanel puces = new FlowLayoutPanel
            {
                AutoSize = true, WrapContents = true, BackColor = Color.Transparent,
                MinimumSize = new Size(LargeurDansCarte, 0), MaximumSize = new Size(LargeurDansCarte, 0),
                Margin = new Padding(0, 0, 0, S(8))
            };
            carte.Controls.Add(puces);

            Action remplir = delegate
            {
                puces.SuspendLayout();
                puces.Controls.Clear();
                Dictionary<string, string> libelles = LibellesEnCours();
                foreach (string nom in liste.OrderBy(n => n))
                {
                    string cible = nom;
                    string libelle;
                    if (!libelles.TryGetValue(nom, out libelle)) libelle = nom;
                    Puce puce = new Puce(libelle, false, _echelle, _palette, _policeIcones);
                    puce.Click += delegate { _reglages.Retirer(liste, cible); RafraichirListes(); };
                    puces.Controls.Add(puce);
                }
                Puce ajouter = new Puce("+ Ajouter", true, _echelle, _palette, _policeIcones);
                ajouter.Click += delegate { ProposerAjout(ajouter, liste, sansLanceurs); };
                puces.Controls.Add(ajouter);
                puces.ResumeLayout();
            };
            _rafraichirListes.Add(remplir);
            remplir();
        }

        // Ajouter à « jamais » retire de « sacrifiable » et inversement : on redessine les trois.
        private void RafraichirListes()
        {
            foreach (Action remplir in _rafraichirListes) remplir();
        }

        private void ProposerAjout(Control sous, List<string> liste, bool sansLanceurs)
        {
            ContextMenuStrip menu = new ContextMenuStrip();
            IEnumerable<GroupeProcessus> candidats = _groupesEnCours()
                .Where(g => !Protections.EstUnJeu(g) && !(sansLanceurs && Protections.EstLanceur(g)))
                .Where(g => !liste.Any(n => string.Equals(n, g.Nom, StringComparison.OrdinalIgnoreCase)))
                .Take(NB_APPLIS_PROPOSEES)
                .OrderBy(g => g.Libelle);
            foreach (GroupeProcessus g in candidats)
            {
                string nom = g.Nom;
                menu.Items.Add(g.Libelle, null, delegate { _reglages.Ajouter(liste, nom); RafraichirListes(); });
            }
            if (menu.Items.Count == 0) menu.Items.Add("Aucune autre appli ouverte").Enabled = false;
            menu.Show(sous, new Point(0, sous.Height));
        }

        private Dictionary<string, string> LibellesEnCours()
        {
            Dictionary<string, string> libelles = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            foreach (GroupeProcessus g in _groupesEnCours()) libelles[g.Nom] = g.Libelle;
            return libelles;
        }
    }
}
