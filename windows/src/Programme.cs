// Point d'entrée de RamWatch pour Windows.
//
// L'appli n'a pas de fenêtre principale : elle vit dans la zone de notification.
// Une minuterie relit la mémoire toutes les 5 s et redessine l'icône. Les processus
// sont relevés toutes les 30 s seulement, car les parcourir coûte plus cher qu'un
// simple appel système, sauf quand le panneau est ouvert ou que la mémoire est
// tendue en mode automatique : là, on veut des données fraîches pour décider.

using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Drawing;
using System.Linq;
using System.Threading;
using System.Windows.Forms;

namespace RamWatch
{
    internal static class Programme
    {
        public const string VERSION = "0.15.0";
        public const string EDITEUR = "Icare & Dédale";

        [STAThread]
        private static void Main(string[] arguments)
        {
            // Une seule instance : relancer l'exe ne doit pas empiler les icônes.
            bool estPremiere;
            using (Mutex verrou = new Mutex(true, "RamWatch-instance-unique", out estPremiere))
            {
                if (!estPremiere) return;
                Natif.SetProcessDPIAware(); // avant toute fenêtre, sinon texte flou à 125-150 %
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                // --panneau : ouvre le panneau dès le lancement, pour les captures de vérification.
                // --fenetre : ouvre la grande fenêtre dès le lancement, même usage ; --fenetre=Démarrage
                // l'ouvre sur cette page.
                bool ouvrirPanneau = Array.IndexOf(arguments, "--panneau") >= 0;
                string fenetre = Array.Find(arguments, a => a.StartsWith("--fenetre"));
                Application.Run(new ContexteRamWatch(ouvrirPanneau, fenetre));
            }
        }
    }

    internal sealed class ContexteRamWatch : ApplicationContext
    {
        private const int INTERVALLE_MS = 5000;
        private const int RELEVES_PAR_ECHANTILLON = 6; // processus relevés toutes les 30 s au calme
        private const int DELAI_DOUBLE_CLIC_MS = 300;

        private readonly NotifyIcon _icone = new NotifyIcon();
        private readonly System.Windows.Forms.Timer _minuterie = new System.Windows.Forms.Timer();
        private readonly SuiviProcessus _suivi = new SuiviProcessus();
        private readonly Reglages _reglages;
        private const int NB_APPLIS_AVANT_DE_JOUER = 12;
        private const int RELEVES_ESSAI_EPINGLAGE = 24; // Windows crée l'entrée de l'icône en quelques secondes ; on essaie 2 min

        private readonly Arbitre _arbitre;
        private readonly MiseDeCote _deCote;
        private readonly ModeJeu _modeJeu;
        private readonly Panneau _panneau;
        private readonly ToolStripMenuItem _menuModeAuto;
        private readonly ToolStripMenuItem _menuDeCote;
        private readonly ToolStripMenuItem _menuAvantDeJouer;

        private FenetreAPropos _fenetreAPropos;

        private FenetrePrincipale _fenetrePrincipale;
        private EtatMemoire _etat;
        private List<GroupeProcessus> _groupes = new List<GroupeProcessus>();
        private readonly MesureProcesseur _processeur = new MesureProcesseur();
        private readonly SondesSysteme _sondes = new SondesSysteme();   // disque, bridage, carte graphique (§ 5.12)
        private readonly SuiviCauses _causes = new SuiviCauses();
        private readonly SuiviDemarrage _suiviDemarrage = new SuiviDemarrage();   // temps de démarrage et coûts (§ 5.14)
        private int _nbReleves;
        private int _dernierPourcent = -1;
        private int _dernierNiveau = -1;
        private int _derniereTaille = -1;
        private DateTime _jourResume = Horloge.Maintenant().Date;   // dernier jour où resume.csv a été tenu à jour

        /// <param name="fenetre">null, « --fenetre » ou « --fenetre=Page » : grande fenêtre à ouvrir au lancement.</param>
        public ContexteRamWatch(bool ouvrirPanneau, string fenetre)
        {
            _reglages = Reglages.Charger();
            Seuils.Utiliser(_reglages.Seuils);
            // Avant toute fenêtre : le panneau lit ses couleurs à sa construction.
            Charte.Appliquer(_reglages.Theme);
            Microsoft.Win32.SystemEvents.UserPreferenceChanged += SurPreferencesWindows;
            Journal.Purger();
            // Résumer avant de purger : les jours qui vont quitter l'historique passent dans resume.csv.
            Resume.MettreAJour(_reglages.Seuils, Horloge.Maintenant(), Resume.RamInstallee());
            Historique.Purger();
            _arbitre = new Arbitre(_reglages, Notifier);
            _deCote = new MiseDeCote(_reglages);
            _modeJeu = new ModeJeu(_deCote, Notifier, LibererCartePourJouer);
            _panneau = new Panneau(Notifier, _reglages, BasculerModeAuto, OuvrirReglages);
            _panneau.OuvrirBilan = OuvrirBilan;
            _panneau.OuvrirJournal = delegate { OuvrirPrincipale("Journal"); };
            _panneau.OuvrirPrincipale = delegate { OuvrirPrincipale(); };

            ContextMenuStrip menu = new ContextMenuStrip();
            ToolStripMenuItem principale = new ToolStripMenuItem("Ouvrir RamWatch", null, delegate { OuvrirPrincipale(); });
            principale.Font = new Font(principale.Font, FontStyle.Bold); // l'entrée principale, comme dans les menus de Windows
            menu.Items.Add(principale);
            menu.Items.Add("Ouvrir le panneau", null, delegate { OuvrirPanneau(); });
            _menuModeAuto = new ToolStripMenuItem("Mode automatique", null, delegate { BasculerModeAuto(); });
            _menuModeAuto.Checked = _reglages.ModeAuto;
            menu.Items.Add(_menuModeAuto);
            // Titre et état recalculés à l'ouverture du menu : le compte des candidates demande une analyse des protections.
            _menuDeCote = new ToolStripMenuItem("Mettre de côté", null, delegate { BasculerDeCote(); });
            _menuDeCote.Enabled = false;
            menu.Items.Add(_menuDeCote);
            menu.Opening += delegate { MettreAJourMenuDeCote(); };
            _menuAvantDeJouer = new ToolStripMenuItem("Applis à mettre de côté");
            _menuAvantDeJouer.DropDownItems.Add("…"); // sans élément, la flèche du sous-menu n'apparaît pas
            _menuAvantDeJouer.DropDownOpening += delegate { RemplirAvantDeJouer(); };
            menu.Items.Add(_menuAvantDeJouer);
            menu.Items.Add("Bilan de la journée", null, delegate { OuvrirBilan(); });
            menu.Items.Add("Réglages", null, delegate { OuvrirReglages(); });
            menu.Items.Add("Journal", null, delegate { OuvrirPrincipale("Journal"); });
            menu.Items.Add("À propos de RamWatch", null, delegate { AfficherAPropos(); });
            menu.Items.Add(new ToolStripSeparator());
            menu.Items.Add("Quitter", null, delegate { Quitter(); });
            _icone.ContextMenuStrip = menu;
            _icone.MouseClick += SurClicIcone;

            Relever();
            _groupes = _suivi.Echantillonner();
            _icone.Visible = true;

            _minuterie.Interval = INTERVALLE_MS;
            _minuterie.Tick += delegate { Relever(); };
            _minuterie.Start();

            if (ouvrirPanneau) OuvrirPanneau();
            if (fenetre != null) OuvrirPrincipale(fenetre.StartsWith("--fenetre=") ? fenetre.Substring(10) : null);
        }

        private void Relever()
        {
            try { _etat = EtatMemoire.Lire(); }
            catch (Win32Exception ex)
            {
                _icone.Text = "RamWatch : lecture impossible (" + ex.NativeErrorCode + ")";
                return;
            }
            MettreAJourIcone();
            _processeur.Relever();

            _nbReleves++;
            EpinglerUneFois();
            bool tendu = _reglages.ModeAuto && (Arbitre.EstTendu(_etat) || _arbitre.AttendUnePartie);
            // Grande fenêtre ouverte : relevé à chaque tour (13 ms), pour que les pages Applis et
            // Processeur montrent le processeur à 5 s près et non à 30 s.
            bool fenetreOuverte = _fenetrePrincipale != null && !_fenetrePrincipale.IsDisposed && _fenetrePrincipale.EstAffichee;
            bool groupesFrais = _panneau.Visible || fenetreOuverte || tendu || _nbReleves % RELEVES_PAR_ECHANTILLON == 0;
            if (groupesFrais) _groupes = _suivi.Echantillonner();

            MesureInstant mesure = _sondes.Relever(_processeur.Total, _groupes);
            _causes.Enregistrer(mesure, _etat.Niveau);
            _suiviDemarrage.Relever(_processeur.Total, mesure.Disque, _groupes, groupesFrais);
            // Espace libre une fois par heure, taille des dossiers une fois par jour, en arrière-plan.
            VeilleurDisque.Relever(_processeur.Total, Protections.JeuEnCours(_groupes));
            Historique.Mesurer(_etat, _groupes, _processeur, _causes);
            if (Horloge.Maintenant().Date != _jourResume)   // minuit passé : la veille est complète
            {
                _jourResume = Horloge.Maintenant().Date;
                Resume.MettreAJour(_reglages.Seuils, Horloge.Maintenant(), _etat.TotalPhysiqueOctets);
            }
            if (_panneau.Visible) _panneau.MettreAJour(_etat, _groupes);
            if (groupesFrais) _modeJeu.Suivre(_groupes);
            _arbitre.Surveiller(_etat, _groupes, groupesFrais, _reglages.ModeAuto);
        }

        // Début d'une partie : ComfyUI et Ollama rendent la carte graphique qu'ils gardent au repos (§ 5.12).
        private void LibererCartePourJouer(List<GroupeProcessus> groupes)
        {
            if (!_reglages.LibererCartePourJouer) return;
            Dictionary<int, long> parPid = _sondes.CarteParProcessus();
            List<string> liberes = _arbitre.Pilotes.LibererCarte(groupes, delegate(GroupeProcessus g)
            {
                long total = 0, octets;
                foreach (int pid in g.Ids) if (parPid.TryGetValue(pid, out octets)) total += octets;
                return total;
            });
            if (liberes.Count > 0) Notifier("Partie : " + string.Join(" et ", liberes) + " libèrent la carte graphique.");
        }

        private void EpinglerUneFois()
        {
            if (_nbReleves > RELEVES_ESSAI_EPINGLAGE) return;
            if (string.Equals(_reglages.IconeEpingleePour, Application.ExecutablePath, StringComparison.OrdinalIgnoreCase)) return;
            if (!Epinglage.Epingler()) return;
            _reglages.IconeEpingleePour = Application.ExecutablePath;
            _reglages.Enregistrer();
        }

        private void MettreAJourIcone()
        {
            int pourcent = _etat.PourcentCommit;
            int niveau = _etat.Niveau;
            int taille = SystemInformation.SmallIconSize.Width;
            // Infobulle : 63 caractères au plus, limite imposée par Windows.
            _icone.Text = "Mémoire engagée " + pourcent + " %, " + Format.Go(_etat.DisponibleOctets) + " de RAM libre";

            if (pourcent == _dernierPourcent && niveau == _dernierNiveau && taille == _derniereTaille) return;
            _dernierPourcent = pourcent;
            _dernierNiveau = niveau;
            _derniereTaille = taille;

            Icon ancienne = _icone.Icon;
            _icone.Icon = IconeAnneau.Dessiner(pourcent, Theme.CouleurNiveau(niveau), taille);
            if (ancienne != null) ancienne.Dispose();
        }

        // « Mettre de côté (4 applis) », ou « Reprendre (4 applis) » tant que quelque chose est de côté.
        // Sans candidate, la ligne reste grisée et sans compte.
        private void MettreAJourMenuDeCote()
        {
            int deCote = _deCote.Applis.Count;
            if (deCote > 0)
            {
                _menuDeCote.Text = "Reprendre (" + MiseDeCote.Compte(deCote) + ")";
                _menuDeCote.Enabled = true;
                return;
            }
            int candidates = _deCote.Candidates(_groupes).Count;
            _menuDeCote.Text = candidates > 0 ? "Mettre de côté (" + MiseDeCote.Compte(candidates) + ")" : "Mettre de côté";
            _menuDeCote.Enabled = candidates > 0;
        }

        // Un seul clic pour les deux sens : ce qui est de côté se reprend, sinon on met de côté.
        // Relevé frais : le menu a pu rester ouvert plus de 30 s depuis le dernier.
        private void BasculerDeCote()
        {
            _groupes = _suivi.Echantillonner();
            if (_deCote.Applis.Count > 0)
            {
                List<string> reprises = _deCote.Reprendre(_groupes, "reprise");
                if (reprises.Count > 0) Notifier("Repris : " + string.Join(", ", reprises) + ".");
                return;
            }
            List<string> misesDeCote = _deCote.MettreDeCote(_groupes, MiseDeCote.A_LA_MAIN);
            if (misesDeCote.Count > 0)
                Notifier("Mis de côté : " + string.Join(", ", misesDeCote) + ". « Reprendre » les rouvrira.");
        }

        // Sous-menu à cocher : les plus grosses applis ouvertes, plus celles déjà choisies
        // même si elles sont fermées en ce moment. Les lanceurs et les jeux n'y figurent pas.
        private void RemplirAvantDeJouer()
        {
            _menuAvantDeJouer.DropDownItems.Clear();
            ToolStripMenuItem explication = new ToolStripMenuItem("Fermées d'un clic, ou pour jouer, puis rouvertes.");
            explication.Enabled = false;
            _menuAvantDeJouer.DropDownItems.Add(explication);
            _menuAvantDeJouer.DropDownItems.Add(new ToolStripSeparator());

            Dictionary<string, string> choix = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            foreach (string nom in _reglages.AvantDeJouer) choix[nom] = nom;
            foreach (GroupeProcessus g in _groupes)
            {
                if (choix.Count >= NB_APPLIS_AVANT_DE_JOUER + _reglages.AvantDeJouer.Count) break;
                if (Protections.EstLanceur(g) || Protections.EstUnJeu(g)) continue;
                choix[g.Nom] = g.Libelle;
            }

            foreach (KeyValuePair<string, string> c in choix.OrderBy(c => c.Value))
            {
                string nom = c.Key;
                ToolStripMenuItem element = new ToolStripMenuItem(c.Value);
                element.Checked = _reglages.EstAvantDeJouer(nom);
                element.Click += delegate { _reglages.BasculerAvantDeJouer(nom); };
                _menuAvantDeJouer.DropDownItems.Add(element);
            }
        }

        private void BasculerModeAuto() { DefinirModeAuto(!_reglages.ModeAuto); }

        // Couper le mode efficacité rend tout de suite leur vitesse aux applis ralenties (au relevé suivant).
        private void BasculerEfficacite()
        {
            _reglages.ModeEfficacite = !_reglages.ModeEfficacite;
            _reglages.Enregistrer();
            Journal.Ecrire("Réglage", "Mode efficacité", _reglages.ModeEfficacite ? "activé" : "désactivé");
        }

        private void DefinirTheme(string choix)
        {
            _reglages.Theme = choix;
            _reglages.Enregistrer();
            Charte.Appliquer(choix);
            RafraichirTheme(); // même sans changement de couleurs : la page Réglages montre le nouveau choix
        }

        // Windows passe en mode clair ou sombre : en thème automatique, RamWatch suit.
        private void SurPreferencesWindows(object sender, Microsoft.Win32.UserPreferenceChangedEventArgs e)
        {
            if (e.Category == Microsoft.Win32.UserPreferenceCategory.General && Charte.Appliquer(_reglages.Theme)) RafraichirTheme();
        }

        // Panneau et avis relisent leurs couleurs à chaque ouverture ; seule la grande fenêtre reste ouverte.
        private void RafraichirTheme()
        {
            if (_fenetrePrincipale != null && !_fenetrePrincipale.IsDisposed) _fenetrePrincipale.AppliquerTheme();
        }

        private void DefinirModeAuto(bool actif)
        {
            if (actif == _reglages.ModeAuto) return;
            _reglages.ModeAuto = actif;
            _reglages.Enregistrer();
            _menuModeAuto.Checked = _reglages.ModeAuto;
            if (!_reglages.ModeAuto) _arbitre.Desactiver();
            Journal.Ecrire("Réglage", "Mode automatique", _reglages.ModeAuto ? "activé" : "désactivé");
        }

        private void SurClicIcone(object sender, MouseEventArgs e)
        {
            if (e.Button != MouseButtons.Left) return;
            if (_panneau.Visible) { _panneau.Hide(); return; }
            // Le clic qui vient de fermer le panneau (perte du focus) ne doit pas le rouvrir.
            if ((DateTime.Now - _panneau.DernierMasquage).TotalMilliseconds < DELAI_DOUBLE_CLIC_MS) return;
            OuvrirPanneau();
        }

        private void OuvrirPanneau()
        {
            if (_etat == null) return;
            _groupes = _suivi.Echantillonner();
            _panneau.Afficher(_etat, _groupes);
        }

        private void Notifier(string texte)
        {
            _icone.ShowBalloonTip(8000, "RamWatch", texte, ToolTipIcon.Info);
        }

        // Depuis la 0.9.0, Bilan, Conseils, Journal et Réglages sont des pages de la grande fenêtre :
        // le menu de l'icône et le panneau y mènent directement.
        private void OuvrirReglages() { OuvrirPrincipale("Réglages"); }

        private void OuvrirBilan() { OuvrirPrincipale("Bilan"); }

        // Une seule grande fenêtre : un second appel ramène celle déjà ouverte, sur la page demandée.
        private void OuvrirPrincipale(string page = null)
        {
            if (_fenetrePrincipale == null || _fenetrePrincipale.IsDisposed)
            {
                Func<List<GroupeProcessus>> groupes = delegate { return _groupes; };
                Func<EtatMemoire> etat = delegate { return _etat; };
                PageConseils conseils = new PageConseils(groupes, etat);
                Dictionary<string, IPage> pages = new Dictionary<string, IPage>
                {
                    { "Accueil", new PageAccueil(etat, groupes, delegate { return _arbitre.Profil; }, _reglages, BasculerModeAuto,
                        delegate { return _causes.AnnonceEnCours; }, delegate { _fenetrePrincipale.Montrer("Disque"); }) },
                    { "Applis", new PageApplis(groupes, _reglages, _arbitre) },
                    { "Processeur", new PageProcesseur(groupes, _processeur, _reglages, _arbitre, BasculerEfficacite) },
                    { "Démarrage", new PageDemarrage(_suiviDemarrage, groupes) },
                    { "Disque", new PageDisque() },
                    { "Bilan", new PageBilan(_reglages) },
                    { "Conseils", conseils },
                    { "Journal", new PageJournal() },
                    { "Réglages", new PageReglages(_reglages, DefinirModeAuto, BasculerEfficacite, DefinirTheme, groupes) }
                };
                _fenetrePrincipale = new FenetrePrincipale(pages, delegate { return conseils.Nombre; }, AfficherAPropos);
            }
            if (page != null) _fenetrePrincipale.Montrer(page);
            _fenetrePrincipale.Show();
            if (_fenetrePrincipale.WindowState == FormWindowState.Minimized) _fenetrePrincipale.WindowState = FormWindowState.Normal;
            _fenetrePrincipale.Activate();
        }

        private void AfficherAPropos()
        {
            if (_fenetreAPropos == null || _fenetreAPropos.IsDisposed) _fenetreAPropos = new FenetreAPropos();
            _fenetreAPropos.Show();
            _fenetreAPropos.Activate();
        }

        private void Quitter()
        {
            _minuterie.Stop();
            // Événement statique : sans ce retrait, Windows garderait une référence vers RamWatch.
            Microsoft.Win32.SystemEvents.UserPreferenceChanged -= SurPreferencesWindows;
            _arbitre.Desactiver(); // rend leur priorité mémoire normale aux applis
            _icone.Visible = false; // sinon l'icône reste affichée jusqu'au survol de la souris
            _icone.Dispose();
            ExitThread();
        }
    }
}
