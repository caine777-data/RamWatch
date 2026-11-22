// Panneau ouvert au clic sur l'icône (refonte validée par Cédric le 2026-11-07).
//
// En haut, une jauge en anneau animée, la cause de l'alerte et deux pastilles
// (RAM libre, RAM installée). Au milieu, les trois plus grosses applis, chacune
// avec sa vraie icône, une barre de taille, et deux boutons-icônes : Dégonfler
// et Fermer. En bas, l'interrupteur du mode automatique, le journal et les réglages.
//
// Chaque clic donne un retour immédiat sur la ligne même : sablier pendant le
// dégonflage (fait en arrière-plan, le panneau ne fige plus), badge vert avec le
// résultat, compte à rebours pendant la fermeture, puis la ligne disparaît.

using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

namespace RamWatch
{
    internal sealed class Panneau : FenetreVolante
    {
        private const int LARGEUR = 340;
        private const int TAILLE_JAUGE = 92;
        private const int EPAISSEUR_JAUGE = 9;
        private const int HAUT_LISTE = 128;
        private const int HAUTEUR_LIGNE = 54;
        private const int NB_PROCESSUS = 3;
        private const int NB_LIGNES_JOURNAL = 7;
        private const int HAUTEUR_LIGNE_JOURNAL = 26;
        private const int DELAI_FERMETURE_S = 10;        // temps laissé à l'appli pour proposer d'enregistrer
        private const int DUREE_RESULTAT_MS = 3000;      // durée d'affichage du badge vert
        private const int DUREE_AVANT_RETRAIT_MS = 1500; // une appli fermée reste visible ce temps-là, puis s'efface
        private const int CONTROLE_FERMETURE_MS = 1000;
        private const int FERMETURES_AVANT_PROPOSITION = 3;
        private const int IMAGE_MS = 33;                 // environ 30 images par seconde pour les animations
        private const float VITESSE_JAUGE = 0.18f;

        private static readonly Color[] CouleursInitiales =
        {
            Color.FromArgb(0x37, 0x8A, 0xDD), Color.FromArgb(0xD8, 0x5A, 0x30),
            Color.FromArgb(0x7F, 0x77, 0xDD), Color.FromArgb(0xD4, 0x53, 0x7E)
        };

        private enum Mode { Normal, Degonflage, Resultat, Fermeture, Ferme, Resiste }

        // Ce qui se passe sur une ligne : survit aux rafraîchissements de la liste toutes les 5 s.
        private sealed class EtatLigne
        {
            public Mode Mode;
            public string Texte;
            public GroupeProcessus Groupe;
            public DateTime Depuis;
            public DateTime Jusqua;
            public DateTime DernierControle;
        }

        private readonly Action<string> _notifier;
        private readonly Reglages _reglages;
        private readonly Action _basculerModeAuto;
        private readonly Action _ouvrirReglages;
        /// <summary>Ouvre la fenêtre Bilan ; sans valeur (tests), le bouton n'apparaît pas.</summary>
        public Action OuvrirBilan;
        public Action OuvrirJournal;   // page Journal de la grande fenêtre ; sans elle, le fichier texte
        /// <summary>Ouvre la grande fenêtre ; sans valeur (tests), le bouton n'apparaît pas.</summary>
        public Action OuvrirPrincipale;
        private readonly System.Windows.Forms.Timer _animation = new System.Windows.Forms.Timer { Interval = IMAGE_MS };
        private readonly Dictionary<string, EtatLigne> _etats = new Dictionary<string, EtatLigne>(StringComparer.OrdinalIgnoreCase);
        private readonly HashSet<string> _retires = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private readonly Dictionary<string, Image> _icones = new Dictionary<string, Image>(StringComparer.OrdinalIgnoreCase);

        private EtatMemoire _etat;
        private List<GroupeProcessus> _top = new List<GroupeProcessus>();
        private float _jaugeAffichee;
        private bool _vueJournal;
        private string[] _lignesJournal = new string[0];
        private int _ligneSurvolee = -1;
        private string _message;
        private List<KeyValuePair<string, Action>> _actionsMessage = new List<KeyValuePair<string, Action>>();
        private float _yMessage, _hauteurMessage, _yPied;

        /// <summary>Heure du dernier masquage : sert à ignorer le clic sur l'icône qui vient de le provoquer.</summary>
        public DateTime DernierMasquage { get; private set; }

        public Panneau(Action<string> notifier, Reglages reglages, Action basculerModeAuto, Action ouvrirReglages)
        {
            _notifier = notifier;
            _reglages = reglages;
            _basculerModeAuto = basculerModeAuto;
            _ouvrirReglages = ouvrirReglages;
            KeyPreview = true;
            _animation.Tick += SurImage;
        }

        public void Afficher(EtatMemoire etat, List<GroupeProcessus> groupes)
        {
            AppliquerTheme();
            _jaugeAffichee = 0; // la jauge se remplit à l'ouverture
            _vueJournal = false;
            MettreAJour(etat, groupes);
            Show();
            Activate();
            Natif.SetForegroundWindow(Handle);
            _animation.Start();
        }

        public void MettreAJour(EtatMemoire etat, List<GroupeProcessus> groupes)
        {
            _etat = etat;
            // Une appli fermée reste masquée tant qu'elle apparaît encore dans les relevés.
            _retires.RemoveWhere(nom => !groupes.Any(g => string.Equals(g.Nom, nom, StringComparison.OrdinalIgnoreCase)));
            _top = groupes.Where(g => !_retires.Contains(g.Nom)).Take(NB_PROCESSUS).ToList();
            if (_vueJournal) _lignesJournal = Journal.DernieresLignes(NB_LIGNES_JOURNAL);
            Disposer();
            Invalidate();
        }

        protected override void OnDeactivate(EventArgs e)
        {
            base.OnDeactivate(e);
            Hide();
            DernierMasquage = DateTime.Now;
        }

        protected override void OnKeyDown(KeyEventArgs e)
        {
            base.OnKeyDown(e);
            if (e.KeyCode == Keys.Escape) Hide();
        }

        // --- Mise en page ------------------------------------------------------

        private float YLigne(int i) { return S(HAUT_LISTE + 22) + i * S(HAUTEUR_LIGNE); }

        private EtatLigne EtatDe(GroupeProcessus g)
        {
            EtatLigne etat;
            return _etats.TryGetValue(g.Nom, out etat) ? etat : null;
        }

        private void Disposer()
        {
            Boutons.Clear();
            float droite = S(LARGEUR - MARGE);
            float y;

            if (!_vueJournal)
            {
                for (int i = 0; i < _top.Count; i++)
                {
                    GroupeProcessus cible = _top[i];
                    EtatLigne etat = EtatDe(cible);
                    float yb = YLigne(i) + S(12);
                    if (etat != null && etat.Mode == Mode.Resiste)
                    {
                        AjouterBoutonADroite("Forcer", droite, yb + S(3), delegate { Forcer(cible); }, false);
                        continue;
                    }
                    bool occupe = etat != null && etat.Mode != Mode.Resultat;
                    Bouton fermer = AjouterBoutonIcone(Glyphes.Fermer, "Fermer " + cible.Libelle, droite - S(30), yb, delegate { Fermer(cible); });
                    Bouton degonfler = AjouterBoutonIcone(Glyphes.Degonfler, "Dégonfler : rendre sa mémoire inutilisée",
                        droite - S(66), yb, delegate { Degonfler(cible); });
                    fermer.Inactif = degonfler.Inactif = occupe;
                }
                y = YLigne(_top.Count);
            }
            else
            {
                y = S(HAUT_LISTE + 22) + Math.Max(1, _lignesJournal.Length) * S(HAUTEUR_LIGNE_JOURNAL) + S(6);
                AjouterBoutonAGauche("Ouvrir le journal complet", S(MARGE), y, delegate
                {
                    if (OuvrirJournal == null) { Journal.Ouvrir(); return; }
                    Hide();
                    OuvrirJournal();
                });
                y += S(30);
            }

            if (_message != null)
            {
                _yMessage = y + S(6);
                _hauteurMessage = HauteurTexte(_message, PolicePetite, LARGEUR - 2 * MARGE - 20) + S(16);
                y = _yMessage + _hauteurMessage;
                if (_actionsMessage.Count > 0)
                {
                    float x = droite;
                    foreach (KeyValuePair<string, Action> action in _actionsMessage)
                        x = AjouterBoutonADroite(action.Key, x, y + S(6), action.Value, x == droite) - S(6);
                    y += S(34);
                }
            }

            _yPied = y + S(10);
            float yRangee = _yPied + S(12);
            int premierBouton = Boutons.Count;
            AjouterBoutonIcone(Glyphes.Reglages, "Réglages", droite - S(30), yRangee, delegate { Hide(); _ouvrirReglages(); });
            AjouterBoutonIcone(_vueJournal ? Glyphes.Retour : Glyphes.Journal, _vueJournal ? "Revenir aux applis" : "Dernières actions",
                droite - S(66), yRangee, BasculerJournal);
            if (OuvrirBilan != null)
                AjouterBoutonIcone(Glyphes.Bilan, "Bilan de la journée", droite - S(102), yRangee, delegate { Hide(); OuvrirBilan(); });
            if (OuvrirPrincipale != null)
                AjouterBoutonIcone(Glyphes.Principale, "Ouvrir RamWatch", droite - S(138), yRangee, delegate { Hide(); OuvrirPrincipale(); });

            // L'interrupteur et son libellé forment une seule zone cliquable, dessinée dans OnPaint.
            // Elle s'arrête avant le bouton le plus à gauche : avec ses 190 points d'origine, elle
            // recouvrait « Ouvrir RamWatch », et un clic sur ce bouton basculait le mode automatique.
            float gaucheBoutons = Boutons.Skip(premierBouton).Min(b => b.Zone.Left);
            Boutons.Add(new Bouton { Zone = new RectangleF(S(MARGE), yRangee, Math.Min(S(190), gaucheBoutons - S(MARGE) - S(8)), S(30)),
                Clic = delegate { _basculerModeAuto(); Invalidate(); },
                Infobulle = "Laisser RamWatch agir seul quand la mémoire sature" });

            PlacerEnBasADroite(LARGEUR, yRangee + S(30) + S(14));
        }

        private void BasculerJournal()
        {
            _vueJournal = !_vueJournal;
            if (_vueJournal) _lignesJournal = Journal.DernieresLignes(NB_LIGNES_JOURNAL);
            Disposer();
            Invalidate();
        }

        // --- Dessin ------------------------------------------------------------

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            if (_etat == null) return;
            DessinerCadre(g);
            g.SmoothingMode = SmoothingMode.AntiAlias;

            DessinerJauge(g);
            DessinerEntete(g);

            Ecrire(g, _vueJournal ? "Dernières actions" : "Plus gros consommateurs", PolicePetite, Palette.TexteSecondaire,
                S(MARGE + 8), S(HAUT_LISTE));
            if (_vueJournal) DessinerJournal(g);
            else for (int i = 0; i < _top.Count; i++) DessinerLigne(g, _top[i], i);

            if (_message != null)
            {
                RectangleF bandeau = new RectangleF(S(MARGE), _yMessage, S(LARGEUR - 2 * MARGE), _hauteurMessage - S(4));
                RemplirArrondi(g, Palette.Survol, bandeau, S(10));
                EcrireParagraphe(g, _message, PolicePetite, Palette.Texte, _yMessage + S(7), _hauteurMessage, LARGEUR - 20);
            }

            Separateur(g, _yPied, LARGEUR);
            DessinerInterrupteur(g, _yPied + S(12));
            DessinerBoutons(g);
        }

        private void DessinerJauge(Graphics g)
        {
            float ep = S(EPAISSEUR_JAUGE);
            RectangleF cercle = new RectangleF(S(MARGE) + ep / 2, S(MARGE) + ep / 2, S(TAILLE_JAUGE) - ep, S(TAILLE_JAUGE) - ep);
            using (Pen piste = new Pen(Palette.Piste, ep)) g.DrawEllipse(piste, cercle);
            using (Pen arc = new Pen(Theme.CouleurNiveau(_etat.Niveau), ep))
            {
                arc.StartCap = arc.EndCap = LineCap.Round;
                float balayage = 360f * Math.Min(100, _jaugeAffichee) / 100f;
                if (balayage > 0.5f) g.DrawArc(arc, cercle, -90, balayage);
            }
            Rectangle centre = new Rectangle((int)S(MARGE), (int)(S(MARGE) - S(6)), (int)S(TAILLE_JAUGE), (int)S(TAILLE_JAUGE));
            TextRenderer.DrawText(g, ((int)Math.Round(_jaugeAffichee)).ToString(), PoliceGrand, centre, Palette.Texte,
                TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
            TextRenderer.DrawText(g, "% engagée", PolicePetite,
                new Rectangle(centre.X, (int)(S(MARGE) + S(56)), centre.Width, (int)S(16)), Palette.TexteSecondaire,
                TextFormatFlags.HorizontalCenter | TextFormatFlags.NoPadding);
        }

        private void DessinerEntete(Graphics g)
        {
            float x = S(MARGE + TAILLE_JAUGE + 14), droite = S(LARGEUR - MARGE);
            Color couleurCause = Charte.NiveauTexte(_etat.Niveau);
            Ecrire(g, _etat.CauseCourte, PoliceTitre, couleurCause, x, S(20));

            float largeurPastille = (droite - x - S(6)) / 2;
            DessinerPastille(g, new RectangleF(x, S(48), largeurPastille, S(46)), Format.Go(_etat.DisponibleOctets), "RAM libre");
            DessinerPastille(g, new RectangleF(x + largeurPastille + S(6), S(48), largeurPastille, S(46)),
                Format.Go(_etat.TotalPhysiqueOctets), "installée");
        }

        private void DessinerPastille(Graphics g, RectangleF zone, string valeur, string libelle)
        {
            RemplirArrondi(g, Palette.Survol, zone, S(8));
            Ecrire(g, valeur, PoliceTitre, Palette.Texte, zone.X + S(10), zone.Y + S(6));
            Ecrire(g, libelle, PolicePetite, Palette.TexteSecondaire, zone.X + S(10), zone.Y + S(26));
        }

        private void DessinerLigne(Graphics g, GroupeProcessus p, int i)
        {
            float y = YLigne(i), gauche = S(MARGE), xTexte = S(MARGE + 40), finTexte = S(LARGEUR - MARGE - 74);
            EtatLigne etat = EtatDe(p);

            if (i == _ligneSurvolee) RemplirArrondi(g, Palette.Survol, new RectangleF(S(8), y, S(LARGEUR - 16), S(HAUTEUR_LIGNE - 4)), S(10));
            DessinerIcone(g, p, new RectangleF(gauche, y + S(12), S(30), S(30)));

            TextRenderer.DrawText(g, p.Libelle, PoliceTexte, new Rectangle((int)xTexte, (int)(y + S(6)), (int)(finTexte - xTexte), (int)S(22)),
                Palette.Texte, TextFormatFlags.EndEllipsis | TextFormatFlags.NoPadding);

            // Barre de taille, relative à la plus grosse appli de la liste.
            long plusGros = Math.Max(1, _top[0].PriveeOctets);
            RectangleF barre = new RectangleF(xTexte, y + S(28), finTexte - xTexte, S(4));
            RemplirArrondi(g, Palette.Piste, barre, S(2));
            Color couleurBarre = etat != null && etat.Mode == Mode.Resiste ? Theme.Orange : Accent;
            RemplirArrondi(g, couleurBarre, new RectangleF(barre.X, barre.Y, barre.Width * p.PriveeOctets / plusGros, barre.Height), S(2));

            float ySous = y + S(35);
            if (etat == null) Ecrire(g, Format.Go(p.PriveeOctets) + " · " + Format.Inactivite(p), PolicePetite, Palette.TexteSecondaire, xTexte, ySous);
            else if (etat.Mode == Mode.Resultat || etat.Mode == Mode.Ferme) DessinerBadge(g, etat.Texte, xTexte, ySous);
            else Ecrire(g, etat.Texte, PolicePetite, etat.Mode == Mode.Degonflage ? Palette.TexteSecondaire : Charte.AmbreTexte, xTexte, ySous);

            if (etat != null && etat.Mode == Mode.Degonflage) DessinerSablier(g, new RectangleF(S(LARGEUR - MARGE - 66), y + S(12), S(30), S(30)));
        }

        // Vraie icône de l'appli, lue dans son exe ; à défaut, son initiale sur un carré de couleur.
        private void DessinerIcone(Graphics g, GroupeProcessus p, RectangleF zone)
        {
            Image icone = IconeDe(p);
            if (icone != null)
            {
                g.InterpolationMode = InterpolationMode.HighQualityBicubic;
                float marge = S(2);
                g.DrawImage(icone, zone.X + marge, zone.Y + marge, zone.Width - 2 * marge, zone.Height - 2 * marge);
                return;
            }
            Color couleur = CouleursInitiales[Math.Abs(p.Nom.GetHashCode()) % CouleursInitiales.Length];
            RemplirArrondi(g, couleur, zone, S(8));
            TextRenderer.DrawText(g, p.Libelle.Substring(0, 1).ToUpperInvariant(), PoliceTitre, Rectangle.Round(zone), Color.White,
                TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
        }

        private Image IconeDe(GroupeProcessus p)
        {
            Image icone;
            if (_icones.TryGetValue(p.Nom, out icone)) return icone;
            icone = null;
            if (!string.IsNullOrEmpty(p.Chemin))
            {
                try
                {
                    using (Icon extraite = Icon.ExtractAssociatedIcon(p.Chemin)) icone = extraite.ToBitmap();
                }
                catch (ArgumentException) { }       // exe inaccessible : repli sur l'initiale
                catch (FileNotFoundException) { }
            }
            _icones[p.Nom] = icone;
            return icone;
        }

        private void DessinerBadge(Graphics g, string texte, float x, float y)
        {
            Size taille = TextRenderer.MeasureText(texte, PolicePetite, Size.Empty, TextFormatFlags.NoPadding);
            RectangleF fond = new RectangleF(x - S(6), y - S(2), taille.Width + S(12), taille.Height + S(4));
            // Pastille de profil de la charte (§ 7) : fond Nuit 700, texte Vert clair.
            RemplirArrondi(g, Charte.Nuit700, fond, S(6));
            Ecrire(g, texte, PolicePetite, Charte.VertClair, x, y);
        }

        // Arc qui tourne à la place du bouton Dégonfler pendant le travail en arrière-plan.
        private void DessinerSablier(Graphics g, RectangleF zone)
        {
            float rayon = S(8);
            RectangleF cercle = new RectangleF(zone.X + zone.Width / 2 - rayon, zone.Y + zone.Height / 2 - rayon, 2 * rayon, 2 * rayon);
            using (Pen piste = new Pen(Palette.Piste, S(2))) g.DrawEllipse(piste, cercle);
            using (Pen arc = new Pen(Accent, S(2)))
            {
                arc.StartCap = arc.EndCap = LineCap.Round;
                g.DrawArc(arc, cercle, (Environment.TickCount / 3) % 360, 100);
            }
        }

        private void DessinerJournal(Graphics g)
        {
            float y = S(HAUT_LISTE + 22);
            if (_lignesJournal.Length == 0)
            {
                Ecrire(g, "Aucune action pour l'instant.", PolicePetite, Palette.TexteSecondaire, S(MARGE + 8), y + S(4));
                return;
            }
            foreach (string ligne in _lignesJournal)
            {
                // « 2026-11-07 10:12:03  Fermeture     Claude : … » : on garde l'heure et le reste, espaces resserrés.
                string heure = ligne.Length >= 16 ? ligne.Substring(11, 5) : "";
                string texte = ligne.Length > 21 ? Regex.Replace(ligne.Substring(21).Trim(), @"\s{2,}", " ") : ligne;
                Ecrire(g, heure, PolicePetite, Palette.TexteSecondaire, S(MARGE + 8), y + S(5));
                TextRenderer.DrawText(g, texte, PolicePetite,
                    new Rectangle((int)S(MARGE + 52), (int)(y + S(5)), (int)S(LARGEUR - 2 * MARGE - 60), (int)S(18)),
                    Palette.Texte, TextFormatFlags.EndEllipsis | TextFormatFlags.NoPadding);
                y += S(HAUTEUR_LIGNE_JOURNAL);
                using (Pen filet = new Pen(Palette.Piste)) g.DrawLine(filet, S(MARGE + 8), y - S(2), S(LARGEUR - MARGE - 8), y - S(2));
            }
        }

        private void DessinerInterrupteur(Graphics g, float y)
        {
            RectangleF rail = new RectangleF(S(MARGE), y + S(5), S(36), S(20));
            RemplirArrondi(g, _reglages.ModeAuto ? Accent : Palette.Bordure, rail, S(10));
            float rayon = S(8);
            float cx = _reglages.ModeAuto ? rail.Right - S(10) : rail.X + S(10);
            using (Brush bouton = new SolidBrush(Color.White)) g.FillEllipse(bouton, cx - rayon, rail.Y + S(2), 2 * rayon, 2 * rayon);
            // Même libellé que la grande fenêtre : l'interrupteur dit déjà s'il est activé, et « activé »
            // débordait sous les boutons-icônes.
            Ecrire(g, "Mode automatique", PolicePetite, Palette.Texte, S(MARGE + 46), y + S(8));
        }

        // --- Animation ---------------------------------------------------------

        private void SurImage(object sender, EventArgs e)
        {
            bool aRedessiner = false, aDisposer = false;

            if (_etat != null && Math.Abs(_etat.PourcentCommit - _jaugeAffichee) > 0.2f)
            {
                _jaugeAffichee += (_etat.PourcentCommit - _jaugeAffichee) * VITESSE_JAUGE;
                aRedessiner = true;
            }

            DateTime maintenant = DateTime.Now;
            foreach (EtatLigne etat in _etats.Values.ToList())
            {
                switch (etat.Mode)
                {
                    case Mode.Degonflage:
                        aRedessiner = true;
                        break;
                    case Mode.Fermeture:
                        aDisposer |= SuivreFermeture(etat, maintenant);
                        aRedessiner = true;
                        break;
                    case Mode.Resultat:
                        if (maintenant >= etat.Jusqua) { _etats.Remove(etat.Groupe.Nom); aDisposer = true; }
                        break;
                    case Mode.Ferme:
                        if (maintenant >= etat.Jusqua) { _etats.Remove(etat.Groupe.Nom); _retires.Add(etat.Groupe.Nom); RetirerDuTop(etat.Groupe); aDisposer = true; }
                        break;
                }
            }

            if (aDisposer) Disposer();
            if (aRedessiner || aDisposer) Invalidate();
            // Panneau caché et plus rien en cours : on arrête le minuteur pour ne rien consommer.
            if (!Visible && _etats.Values.All(et => et.Mode == Mode.Resiste)) _animation.Stop();
        }

        private void RetirerDuTop(GroupeProcessus g)
        {
            _top.RemoveAll(t => string.Equals(t.Nom, g.Nom, StringComparison.OrdinalIgnoreCase));
        }

        // Renvoie vrai si l'état de la ligne a changé de nature (boutons à redisposer).
        private bool SuivreFermeture(EtatLigne etat, DateTime maintenant)
        {
            int restant = DELAI_FERMETURE_S - (int)(maintenant - etat.Depuis).TotalSeconds;
            etat.Texte = "Fermeture… " + Math.Max(0, restant) + " s";
            if ((maintenant - etat.DernierControle).TotalMilliseconds < CONTROLE_FERMETURE_MS) return false;
            etat.DernierControle = maintenant;

            if (Actions.CompterVivants(etat.Groupe) == 0)
            {
                Journal.Ecrire("Fermé", etat.Groupe.Libelle, Format.Go(etat.Groupe.PriveeOctets) + " libérés");
                Historique.Gain("Fermeture", etat.Groupe.Libelle, etat.Groupe.PriveeOctets, true);
                Terminer(etat, Mode.Ferme, "Fermé · " + Format.Go(etat.Groupe.PriveeOctets) + " libérés", DUREE_AVANT_RETRAIT_MS);
                RelireMemoire();
                ProposerAutorisation(etat.Groupe);
                return true;
            }
            // Vivante mais plus aucune fenêtre : l'appli s'est cachée près de l'horloge (Telegram,
            // Discord, Razer…). Sans fenêtre, elle n'attend aucun enregistrement : on la ferme vraiment.
            if ((maintenant - etat.Depuis).TotalSeconds >= Actions.DELAI_AVANT_CACHEE_S && !Actions.AUneFenetreVisible(etat.Groupe))
            {
                Actions.Forcer(etat.Groupe);
                Journal.Ecrire("Fermé", etat.Groupe.Libelle, Format.Go(etat.Groupe.PriveeOctets)
                    + " libérés, il se cachait près de l'horloge : fermeture complète");
                Historique.Gain("Fermeture", etat.Groupe.Libelle, etat.Groupe.PriveeOctets, true);
                Terminer(etat, Mode.Ferme, "Fermé complètement · " + Format.Go(etat.Groupe.PriveeOctets), DUREE_AVANT_RETRAIT_MS);
                RelireMemoire();
                ProposerAutorisation(etat.Groupe);
                return true;
            }
            if (restant > 0) return false;

            Terminer(etat, Mode.Resiste, "Ne se ferme pas : un enregistrement en attente ?", 0);
            if (!Visible) _notifier(etat.Groupe.Libelle + " ne s'est pas fermé. Ouvrez RamWatch pour forcer la fermeture.");
            return true;
        }

        private static void Terminer(EtatLigne etat, Mode mode, string texte, int dureeMs)
        {
            etat.Mode = mode;
            etat.Texte = texte;
            etat.Jusqua = DateTime.Now.AddMilliseconds(dureeMs);
        }

        // La jauge et la RAM libre bougent tout de suite après une action, sans attendre le relevé suivant.
        private void RelireMemoire()
        {
            try { _etat = EtatMemoire.Lire(); }
            catch (Win32Exception) { } // relecture de confort : le relevé suivant corrigera
        }

        // --- Souris ------------------------------------------------------------

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            int ligne = -1;
            if (!_vueJournal)
                for (int i = 0; i < _top.Count; i++)
                    if (e.Y >= YLigne(i) && e.Y < YLigne(i) + S(HAUTEUR_LIGNE - 4)) ligne = i;
            if (ligne == _ligneSurvolee) return;
            _ligneSurvolee = ligne;
            Invalidate();
        }

        protected override void OnMouseLeave(EventArgs e)
        {
            base.OnMouseLeave(e);
            _ligneSurvolee = -1;
        }

        // --- Actions -----------------------------------------------------------

        private EtatLigne NouvelEtat(GroupeProcessus cible, Mode mode, string texte)
        {
            EtatLigne etat = new EtatLigne { Groupe = cible, Mode = mode, Texte = texte, Depuis = DateTime.Now };
            _etats[cible.Nom] = etat;
            Disposer();
            Invalidate();
            _animation.Start();
            return etat;
        }

        private void Degonfler(GroupeProcessus cible)
        {
            EtatLigne etat = NouvelEtat(cible, Mode.Degonflage, "Dégonflage…");
            // En arrière-plan : vider des dizaines de processus prend une à deux secondes,
            // et le panneau doit continuer de répondre pendant ce temps.
            ThreadPool.QueueUserWorkItem(delegate
            {
                string erreur = null;
                long libere = 0;
                try { libere = Actions.Degonfler(cible); }
                catch (Exception ex) { erreur = ex.Message; } // remonté sur la ligne et au journal, pas avalé
                BeginInvoke((Action)delegate { TerminerDegonflage(etat, libere, erreur); });
            });
        }

        private void TerminerDegonflage(EtatLigne etat, long libere, string erreur)
        {
            if (erreur != null)
            {
                Journal.Ecrire("Échec", etat.Groupe.Libelle, "dégonflage impossible : " + erreur);
                Terminer(etat, Mode.Resiste, "Dégonflage impossible", 0);
                _etats.Remove(etat.Groupe.Nom);
                Annoncer(etat.Groupe.Libelle + " n'a pas pu être dégonflé : " + erreur);
                return;
            }
            Journal.Ecrire("Dégonflé", etat.Groupe.Libelle, Format.Go(libere) + " rendus à la RAM, à la main");
            Historique.Gain("Dégonflage", etat.Groupe.Libelle, libere, false);
            Terminer(etat, Mode.Resultat, "−" + Format.Go(libere) + " de RAM rendus", DUREE_RESULTAT_MS);
            RelireMemoire();
            Disposer();
            Invalidate();
        }

        private void Fermer(GroupeProcessus cible)
        {
            if (Actions.DemanderFermeture(cible) == 0)
            {
                NouvelEtat(cible, Mode.Resiste, "Pas de fenêtre : forcer peut perdre du travail");
                return;
            }
            Journal.Ecrire("Fermeture", cible.Libelle, Format.Go(cible.PriveeOctets) + ", à la main");
            NouvelEtat(cible, Mode.Fermeture, "Fermeture… " + DELAI_FERMETURE_S + " s");
        }

        private void Forcer(GroupeProcessus cible)
        {
            Actions.Forcer(cible);
            Journal.Ecrire("Forcé", cible.Libelle, "fermeture forcée à la main");
            EtatLigne etat = NouvelEtat(cible, Mode.Ferme, "Fermeture forcée");
            etat.Jusqua = DateTime.Now.AddMilliseconds(DUREE_AVANT_RETRAIT_MS);
            RelireMemoire();
        }

        // Apprentissage (cahier § 5.6) : une appli fermée trois fois à la main est proposée
        // pour la liste « sacrifiable ».
        private void ProposerAutorisation(GroupeProcessus cible)
        {
            int total = _reglages.CompterFermetureManuelle(cible.Nom);
            if (total < FERMETURES_AVANT_PROPOSITION || _reglages.EstSacrifiable(cible.Nom)
                || _reglages.EstJamais(cible.Nom) || _reglages.PropositionRefusee(cible.Nom)) return;

            Annoncer("Vous avez fermé " + cible.Libelle + " " + total + " fois à la main. "
                + "Le mode automatique peut s'en charger quand la mémoire sature.",
                new KeyValuePair<string, Action>("Autoriser", delegate
                {
                    _reglages.AjouterSacrifiable(cible.Nom);
                    Journal.Ecrire("Autorisé", cible.Libelle, "ajouté à la liste « sacrifiable » après " + total + " fermetures à la main");
                    Annoncer(cible.Libelle + " sera fermé automatiquement si la mémoire sature, avec un préavis de 10 s.");
                }),
                new KeyValuePair<string, Action>("Non merci", delegate
                {
                    _reglages.RefuserProposition(cible.Nom);
                    Annoncer(null);
                }));
        }

        // Boutons donnés de droite à gauche, le premier étant l'action principale.
        private void Annoncer(string message, params KeyValuePair<string, Action>[] actions)
        {
            _message = message;
            _actionsMessage = actions.ToList();
            Disposer();
            Invalidate();
        }
    }
}
