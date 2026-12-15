// Page Démarrage de la grande fenêtre (cahier § 5.14, Windows 0.14.0 ; maquette validée par
// Cédric le 2026-12-14, maquettes/demarrage.html). Trois cartes, dans une zone qui défile :
// - le dernier démarrage (mesuré par SuiviDemarrage), la tendance, le gain constaté ;
// - ce qui démarre avec Windows, avec ce que chaque entrée coûte et un interrupteur réversible ;
// - les applis installées que vous n'ouvrez plus, avec un renvoi vers les Paramètres.
// Ménage honnête : RamWatch mesure et propose ; il ne supprime rien et ne touche qu'aux
// entrées de l'utilisateur, exactement comme le Gestionnaire des tâches.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;

namespace RamWatch
{
    internal sealed class PageDemarrage : PageDessinee
    {
        private const int MARGE = 24, ECART = 12;
        private const int HAUTEUR_RANGEE = 50;
        private const int RELECTURE_ENTREES_S = 30;
        private const int RELECTURE_DORMANTES_MIN = 10;
        private const int NB_BARRES = 10;
        private const string PARAMETRES_DEMARRAGE = "ms-settings:startupapps";
        private const string PARAMETRES_APPLIS = "ms-settings:appsfeatures";

        private readonly SuiviDemarrage _suivi;
        private readonly Func<List<GroupeProcessus>> _groupes;
        private List<EntreeDemarrage> _entrees = new List<EntreeDemarrage>();
        private List<AppliInstallee> _dormantes = new List<AppliInstallee>();
        private DateTime _relectureEntrees = DateTime.MinValue, _relectureDormantes = DateTime.MinValue;
        private string _aChercher;                                  // appli à chercher dans les Paramètres
        private readonly Dictionary<string, Bitmap> _icones = new Dictionary<string, Bitmap>(StringComparer.OrdinalIgnoreCase);

        public PageDemarrage(SuiviDemarrage suivi, Func<List<GroupeProcessus>> groupes)
        {
            _suivi = suivi;
            _groupes = groupes;
        }

        public override bool Actualiser()
        {
            DateTime maintenant = DateTime.Now;
            if (maintenant >= _relectureEntrees)
            {
                _relectureEntrees = maintenant.AddSeconds(RELECTURE_ENTREES_S);
                _entrees = EntreesDemarrage.Lire();
            }
            if (maintenant >= _relectureDormantes)
            {
                _relectureDormantes = maintenant.AddMinutes(RELECTURE_DORMANTES_MIN);
                _dormantes = AppliDormantes.Trouver(_suivi.DerniereVue, _suivi.Donnees.TemoinDepuis);
            }
            return false;
        }

        protected override void DessinerPage(Graphics g, RectangleF zone)
        {
            float x = zone.X + S(MARGE), largeur = zone.Width - 2 * S(MARGE);
            TitrePage(g, "Démarrage", x, zone.Y + S(20));
            Texte(g, "Ce qui se lance avec Windows, et ce que cela vous coûte à chaque ouverture de session.",
                Polices.Normale(9.5f), Charte.TexteSecond, x, zone.Y + S(50));

            RectangleF visible = new RectangleF(x, zone.Y + S(78), largeur, zone.Bottom - S(MARGE) - zone.Y - S(78));
            float y = DebutDefilement(g, visible);
            float largeurCarte = largeur - S(12);   // place pour l'ascenseur
            y = DessinerDernier(g, x, y, largeurCarte) + S(ECART);
            y = DessinerEntrees(g, x, y, largeurCarte) + S(ECART);
            y = DessinerDormantes(g, x, y, largeurCarte);
            FinDefilement(g, y);
        }

        // --- Carte 1 : le dernier démarrage ----------------------------------------------------

        private float DessinerDernier(Graphics g, float x, float y, float largeur)
        {
            DonneesDemarrage d = _suivi.Donnees;
            Font petite = Polices.Normale(9f);
            MesureDemarrage dernier = d.Demarrages.LastOrDefault();
            RectangleF carte = new RectangleF(x, y, largeur, S(dernier == null ? 84 : 150));
            Carte(g, carte, "Votre dernier démarrage");
            if (dernier == null)
            {
                string attente = _suivi.MesureEnCours
                    ? "Mesure en cours : RamWatch attend que le processeur et le disque se calment."
                    : "Le premier relevé se fera au prochain démarrage de Windows, si RamWatch démarre avec lui.";
                Paragraphe(g, attente, Polices.Normale(10f), Charte.TexteSecond,
                    new RectangleF(carte.X + S(16), carte.Y + S(46), carte.Width - S(32), S(30)));
                return carte.Bottom;
            }

            float apresTitre = carte.X + S(16) + TextRenderer_Largeur("Votre dernier démarrage", Polices.Grasse(10.5f)) + S(8);
            Texte(g, QuandLisible(dernier.Date), petite, Charte.TexteSecond, apresTitre, carte.Y + S(16));

            float gx = carte.X + S(16);
            string chiffre = dernier.Secondes < 0 ? "plus de 10 min" : dernier.Secondes + " s";
            Texte(g, chiffre, Polices.Grasse(20f), Charte.Texte, gx, carte.Y + S(42));
            Texte(g, "jusqu'à un PC utilisable (processeur et disque au calme)", petite, Charte.TexteSecond, gx, carte.Y + S(78));
            List<int> mesures = d.Demarrages.Where(m => m.Secondes >= 0).Select(m => m.Secondes).ToList();
            if (mesures.Count >= 2)
            {
                List<int> dix = mesures.Skip(Math.Max(0, mesures.Count - NB_BARRES)).ToList();
                Texte(g, "Moyenne des " + dix.Count + " derniers : " + (int)Math.Round(dix.Average()) + " s", petite, Charte.TexteSecond, gx, carte.Y + S(98));
            }
            GainDemarrage gain = SuiviDemarrage.Gain(d);
            if (gain != null)
            {
                string montant = (gain.Secondes > 0 ? gain.Secondes + " s et " : "") + Format.Taille(gain.Octets) + " gagnés";
                Font grasse = Polices.Grasse(9f);
                Texte(g, montant, grasse, Charte.OrTexte, gx, carte.Y + S(120));
                Texte(g, "depuis que " + gain.Libelle + " ne démarre plus", petite, Charte.TexteSecond,
                    gx + TextRenderer_Largeur(montant, grasse) + S(6), carte.Y + S(120));
            }
            DessinerBarres(g, d, new RectangleF(carte.Right - S(16 + 250), carte.Y + S(46), S(250), S(64)));
            return carte.Bottom;
        }

        // Les 10 derniers démarrages, le plus récent à droite et en vert ; hauteur relative au plus long.
        private void DessinerBarres(Graphics g, DonneesDemarrage d, RectangleF r)
        {
            List<MesureDemarrage> derniers = d.Demarrages.Skip(Math.Max(0, d.Demarrages.Count - NB_BARRES)).ToList();
            if (derniers.Count < 2) return;
            int max = Math.Max(1, derniers.Max(m => m.Secondes < 0 ? SuiviDemarrage.ABANDON_S : m.Secondes));
            float pas = S(20), largeurBarre = S(14);
            float x0 = r.Right - pas * (NB_BARRES - 1) - largeurBarre;
            for (int i = 0; i < derniers.Count; i++)
            {
                int s = derniers[i].Secondes < 0 ? SuiviDemarrage.ABANDON_S : derniers[i].Secondes;
                float h = Math.Max(S(4), r.Height * s / max);
                float bx = x0 + pas * (NB_BARRES - derniers.Count + i);
                Dessin.Remplir(g, i == derniers.Count - 1 ? Charte.Vert : Charte.Nuit700, new RectangleF(bx, r.Bottom - h, largeurBarre, h), S(3));
            }
            Font petite = Polices.Normale(8f);
            Texte(g, "il y a " + derniers.Count + " démarrages", petite, Charte.TexteSecond, x0, r.Bottom + S(6));
            TexteADroite(g, "le dernier", petite, Charte.TexteSecond, r.Right, r.Bottom + S(6));
        }

        // --- Carte 2 : ce qui démarre ---------------------------------------------------------

        private sealed class Ligne
        {
            public EntreeDemarrage Entree;
            public long Octets;          // -1 si l'appli ne tourne pas
            public double Processeur;    // -1 si inconnu (pas de mesure de démarrage)
            public Desactivation Coupee; // coupée depuis RamWatch, ou null
        }

        private float DessinerEntrees(Graphics g, float x, float y, float largeur)
        {
            List<Ligne> lignes = Lignes();
            float hauteur = S(44 + 24) + lignes.Count * S(HAUTEUR_RANGEE) + S(40);
            RectangleF carte = new RectangleF(x, y, largeur, hauteur);
            Carte(g, carte, "Ce qui démarre avec Windows");
            Font petite = Polices.Normale(9f);
            long total = lignes.Where(l => l.Entree.Actif && l.Octets > 0).Sum(l => l.Octets);
            DonneesDemarrage d = _suivi.Donnees;
            bool couts = d.Couts.Count > 0;
            string sousTitre = Format.Taille(total) + " de mémoire au total, " + (couts ? "mesurés " + QuandLisible(d.DateCouts) : "mesurés maintenant");
            Texte(g, sousTitre, petite, Charte.TexteSecond,
                carte.X + S(16) + TextRenderer_Largeur("Ce qui démarre avec Windows", Polices.Grasse(10.5f)) + S(8), carte.Y + S(16));

            // Colonnes : appli, mémoire (à droite), processeur (barre et niveau), état (à droite).
            float xAppli = carte.X + S(24), xMemoire = carte.X + carte.Width * 0.58f, xProc = xMemoire + S(16), xEtat = carte.Right - S(24);
            float yEntete = carte.Y + S(46);
            Texte(g, "Appli", petite, Charte.TexteSecond, xAppli, yEntete);
            TexteADroite(g, "Mémoire", petite, Charte.TexteSecond, xMemoire, yEntete);
            Texte(g, couts ? "Processeur (2 premières min)" : "Processeur", petite, Charte.TexteSecond, xProc, yEntete);
            TexteADroite(g, "Au démarrage", petite, Charte.TexteSecond, xEtat, yEntete);

            float ry = yEntete + S(24);
            Font nom = Polices.Grasse(10f);
            using (Pen filet = new Pen(Charte.Nuit700))
                foreach (Ligne l in lignes)
                {
                    EntreeDemarrage e = l.Entree;
                    RectangleF rangee = new RectangleF(carte.X + S(16), ry, carte.Width - S(32), S(HAUTEUR_RANGEE));
                    g.DrawLine(filet, rangee.Left, rangee.Top, rangee.Right, rangee.Top);
                    Color encre = e.Actif ? Charte.Texte : Charte.TexteSecond;
                    DessinerIcone(g, e.Chemin, xAppli - S(8), ry + S(14));
                    float xTexte = xAppli + S(24);
                    TexteCoupe(g, e.Libelle, nom, encre, new RectangleF(xTexte, ry + S(8), xMemoire - xTexte - S(70), S(20)));
                    TexteCoupe(g, SousLigne(l), petite, Charte.TexteSecond, new RectangleF(xTexte, ry + S(27), xMemoire - xTexte - S(70), S(18)));

                    float milieu = ry + S(17);
                    TexteADroite(g, e.Actif && l.Octets > 0 ? Format.Taille(l.Octets) : "–", Polices.Normale(9.5f), encre, xMemoire, milieu);
                    if (!e.Actif) Texte(g, "ne démarre plus", petite, Charte.TexteSecond, xProc, milieu + S(1));
                    else if (l.Processeur >= 0)
                    {
                        RectangleF piste = new RectangleF(xProc, milieu + S(5), S(70), S(6));
                        Dessin.Remplir(g, Charte.Nuit700, piste, S(3));
                        string niveau = SuiviDemarrage.NiveauProcesseur(l.Processeur);
                        float part = (float)Math.Min(1, l.Processeur / 15.0);
                        if (part * piste.Width >= S(2))
                            Dessin.Remplir(g, niveau == "élevé" ? Charte.Ambre : Charte.Vert, new RectangleF(piste.X, piste.Y, part * piste.Width, piste.Height), S(3));
                        Texte(g, niveau, petite, Charte.TexteSecond, piste.Right + S(8), milieu + S(1));
                    }
                    else Texte(g, "au prochain démarrage", petite, Charte.TexteSecond, xProc, milieu + S(1));

                    DessinerEtat(g, l, xEtat, ry + S(14));
                    ry += S(HAUTEUR_RANGEE);
                }

            Paragraphe(g, "Désactiver ne désinstalle rien : l'appli reste là, elle ne s'ouvre plus toute seule. Réversible ici ou dans les Paramètres de Windows.",
                petite, Charte.TexteSecond, new RectangleF(carte.X + S(16), ry + S(12), carte.Width - S(32), S(24)));
            return carte.Bottom;
        }

        // Interrupteur pour les entrées de l'utilisateur ; sinon une pastille qui dit pourquoi.
        private void DessinerEtat(Graphics g, Ligne l, float droite, float y)
        {
            EntreeDemarrage e = l.Entree;
            if (e.Modifiable)
            {
                RectangleF rail = new RectangleF(droite - S(36), y, S(36), S(20));
                bool survole = Survol == "dem:" + e.Cle;
                Dessin.Remplir(g, e.Actif ? (survole ? Charte.VertClair : Charte.Vert) : (survole ? Charte.Nuit600 : Charte.Nuit700), rail, S(10));
                float r = S(8), cx = e.Actif ? rail.Right - S(10) : rail.X + S(10);
                using (Brush blanc = new SolidBrush(Color.White)) g.FillEllipse(blanc, cx - r, rail.Y + S(2), 2 * r, 2 * r);
                Cliquable("dem:" + e.Cle, RectangleF.Inflate(rail, S(6), S(6)), delegate { Basculer(l); });
                return;
            }
            string pastille = e.Protection != null ? "protégé" : e.Source == SourceDemarrage.Store ? "Paramètres" : "tous les comptes";
            Font police = Polices.Normale(8.5f);
            float largeurPastille = TextRenderer_Largeur(pastille, police) + S(16);
            float px = droite - largeurPastille;
            Pastille(g, pastille, px, y - S(1), Charte.VertClair);
            // Entrées de la machine ou du Store : Windows seul peut les basculer, on y mène.
            if (e.Protection == null)
                Cliquable("dem:" + e.Cle, new RectangleF(px, y - S(1), largeurPastille, S(22)), delegate { Ouvrir(PARAMETRES_DEMARRAGE); });
        }

        private string SousLigne(Ligne l)
        {
            EntreeDemarrage e = l.Entree;
            if (l.Coupee != null && !e.Actif)
                return "désactivé le " + l.Coupee.Date.ToString("dd/MM") + (l.Coupee.Octets > 0 ? ", " + Format.Taille(l.Coupee.Octets) + " rendus" : "");
            if (e.Protection != null) return e.Protection;
            if (e.Source == SourceDemarrage.Store) return "appli du Store, réglable dans les Paramètres";
            if (!e.Modifiable) return (e.Editeur.Length > 0 ? e.Editeur + ", " : "") + "pour tous les comptes du PC";
            return e.Editeur.Length > 0 ? e.Editeur : Path.GetFileName(e.Chemin);
        }

        // Entrées affichées : les actives, puis les entrées de l'utilisateur coupées (pour pouvoir les
        // remettre). Les entrées de la machine ou du Store déjà coupées n'apprennent rien : masquées.
        private List<Ligne> Lignes()
        {
            List<GroupeProcessus> groupes = _groupes() ?? new List<GroupeProcessus>();
            DonneesDemarrage d = _suivi.Donnees;
            HashSet<string> dejaComptes = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            List<Ligne> lignes = new List<Ligne>();
            foreach (EntreeDemarrage e in _entrees)
            {
                Desactivation coupee = d.Desactivations.FirstOrDefault(x => x.Cle == e.Cle);
                if (!e.Actif && !e.Modifiable && coupee == null) continue;
                Ligne l = new Ligne { Entree = e, Octets = -1, Processeur = -1, Coupee = coupee };
                GroupeProcessus groupe = GroupeDe(e, groupes);
                // Une même appli lancée par deux entrées (OneDrive et Lists) n'est comptée qu'une fois.
                if (groupe != null && dejaComptes.Add(groupe.Nom))
                {
                    CoutDemarrage cout;
                    if (d.Couts.TryGetValue(groupe.Nom, out cout)) { l.Octets = cout.Octets; l.Processeur = cout.Processeur; }
                    else l.Octets = groupe.PriveeOctets;
                }
                lignes.Add(l);
            }
            return lignes.OrderByDescending(l => l.Entree.Actif).ThenBy(l => l.Entree.Protection != null)
                .ThenByDescending(l => l.Octets).ToList();
        }

        private static GroupeProcessus GroupeDe(EntreeDemarrage e, List<GroupeProcessus> groupes)
        {
            if (e.Source == SourceDemarrage.Store)
            {
                // Les applis du Store vivent dans WindowsApps\<Nom>_<version>_… : on reconnaît le nom du paquet.
                string paquet = @"\windowsapps\" + e.Nom.Split('_')[0].ToLowerInvariant() + "_";
                return groupes.FirstOrDefault(gr => gr.Chemin != null && gr.Chemin.ToLowerInvariant().Contains(paquet));
            }
            if (string.IsNullOrEmpty(e.Chemin)) return null;
            string exe = Path.GetFileNameWithoutExtension(e.Chemin);
            return groupes.FirstOrDefault(gr => string.Equals(gr.Nom, exe, StringComparison.OrdinalIgnoreCase));
        }

        private void Basculer(Ligne l)
        {
            bool actif = !l.Entree.Actif;
            if (!EntreesDemarrage.Basculer(l.Entree, actif)) return;
            if (actif) _suivi.NoterReactivation(l.Entree);
            else _suivi.NoterDesactivation(l.Entree, Math.Max(0, l.Octets));
        }

        // --- Carte 3 : applis dormantes -------------------------------------------------------

        private float DessinerDormantes(Graphics g, float x, float y, float largeur)
        {
            int n = _dormantes.Count;
            float hauteur = S(44) + (n == 0 ? S(40) : S(24) + n * S(40)) + S(40);
            RectangleF carte = new RectangleF(x, y, largeur, hauteur);
            Carte(g, carte, "Applis que vous n'ouvrez plus");
            Font petite = Polices.Normale(9f);
            Texte(g, "aucune ouverture depuis " + AppliDormantes.JOURS + " jours", petite, Charte.TexteSecond,
                carte.X + S(16) + TextRenderer_Largeur("Applis que vous n'ouvrez plus", Polices.Grasse(10.5f)) + S(8), carte.Y + S(16));
            float ry = carte.Y + S(46);
            if (n == 0)
            {
                // Avant 90 jours d'observation, RamWatch ne peut pas juger : il le dit, avec la date.
                DateTime depuis = _suivi.Donnees.TemoinDepuis, maintenant = Horloge.Maintenant();
                string vide = AppliDormantes.ObservationSuffisante(maintenant, depuis)
                    ? "Aucune : vos applis ont toutes servi ces " + AppliDormantes.JOURS + " derniers jours."
                    : "RamWatch note les applis que vous ouvrez depuis le " + depuis.ToString("dd/MM") + ". La liste apparaîtra à partir du "
                      + depuis.AddDays(AppliDormantes.JOURS).ToString("dd/MM/yyyy") + ", pour ne jamais vous proposer une appli dont vous vous servez.";
                Paragraphe(g, vide, Polices.Normale(10f), Charte.TexteSecond, new RectangleF(carte.X + S(16), ry, carte.Width - S(32), S(40)));
                ry += S(40);
            }
            else
            {
                float xNom = carte.X + S(24), xQuand = carte.X + carte.Width * 0.48f, xTaille = carte.X + carte.Width * 0.80f;
                Texte(g, "Appli", petite, Charte.TexteSecond, xNom, ry);
                Texte(g, "Dernière ouverture", petite, Charte.TexteSecond, xQuand, ry);
                TexteADroite(g, "Sur le disque", petite, Charte.TexteSecond, xTaille, ry);
                ry += S(24);
                Font nom = Polices.Grasse(10f);
                DateTime maintenant = Horloge.Maintenant();
                using (Pen filet = new Pen(Charte.Nuit700))
                    foreach (AppliInstallee a in _dormantes)
                    {
                        g.DrawLine(filet, carte.X + S(16), ry, carte.Right - S(16), ry);
                        TexteCoupe(g, a.Nom, nom, Charte.Texte, new RectangleF(xNom, ry + S(11), xQuand - xNom - S(12), S(20)));
                        Texte(g, AppliDormantes.DepuisQuand(a, maintenant), petite, Charte.TexteSecond, xQuand, ry + S(13));
                        TexteADroite(g, a.Octets > 0 ? Format.Taille(a.Octets) : "–", Polices.Normale(9.5f), Charte.Texte, xTaille, ry + S(12));
                        string nomAppli = a.Nom;
                        Bouton(g, "dor:" + a.Nom, "Désinstaller…", carte.Right - S(16) - BoutonLargeur("Désinstaller…"), ry + S(4), false, true,
                            delegate { _aChercher = nomAppli; Ouvrir(PARAMETRES_APPLIS); });
                        ry += S(40);
                    }
            }
            string pied = _aChercher != null
                ? "Dans les Paramètres, cherchez « " + _aChercher + " », puis choisissez Désinstaller."
                : "« Désinstaller… » ouvre les applis installées dans les Paramètres de Windows. RamWatch ne supprime rien lui-même.";
            Paragraphe(g, pied, petite, _aChercher != null ? Charte.Texte : Charte.TexteSecond,
                new RectangleF(carte.X + S(16), ry + S(12), carte.Width - S(32), S(24)));
            return carte.Bottom;
        }

        // --- Outils ---------------------------------------------------------------------------

        private void DessinerIcone(Graphics g, string chemin, float x, float y)
        {
            float taille = S(22);
            Bitmap image = Icone(chemin);
            if (image != null) g.DrawImage(image, x, y, taille, taille);
            else Dessin.Remplir(g, Charte.Nuit700, new RectangleF(x, y, taille, taille), S(5));
        }

        // Icône de l'exe, gardée pour la vie de la page : la relire à chaque image coûterait un accès disque.
        private Bitmap Icone(string chemin)
        {
            if (string.IsNullOrEmpty(chemin)) return null;
            Bitmap image;
            if (_icones.TryGetValue(chemin, out image)) return image;
            try
            {
                if (File.Exists(chemin))
                    using (Icon icone = Icon.ExtractAssociatedIcon(chemin)) image = icone == null ? null : icone.ToBitmap();
            }
            catch (ArgumentException) { image = null; }
            catch (IOException) { image = null; }
            _icones[chemin] = image;
            return image;
        }

        private float BoutonLargeur(string texte)
        {
            return TextRenderer_Largeur(texte, Polices.Normale(9.5f)) + S(28);
        }

        private static float TextRenderer_Largeur(string texte, Font police)
        {
            return System.Windows.Forms.TextRenderer.MeasureText(texte, police).Width;
        }

        // « ce matin à 8 h 12 », « hier à 18 h 03 », « le 12/12 à 9 h 40 ».
        private static string QuandLisible(DateTime date)
        {
            DateTime aujourdhui = Horloge.Maintenant().Date;
            string heure = date.Hour + " h " + date.Minute.ToString("00");
            if (date.Date == aujourdhui) return (date.Hour < 12 ? "ce matin" : date.Hour < 18 ? "cet après-midi" : "ce soir") + " à " + heure;
            if (date.Date == aujourdhui.AddDays(-1)) return "hier à " + heure;
            return "le " + date.ToString("dd/MM") + " à " + heure;
        }

        private static void Ouvrir(string adresse)
        {
            try { Process.Start(adresse); }
            catch (System.ComponentModel.Win32Exception) { }
        }
    }
}
