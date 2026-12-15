// Page Disque de la grande fenêtre (cahier § 5.15, Windows 0.15.0 ; maquette validée par Cédric
// le 2026-12-15, maquettes/disque.html). Trois cartes, dans une zone qui défile :
// - vos disques : place libre, courbe de 30 jours, alerte seulement sous 10 % ou 20 Go ;
// - ce qui a grossi : parcours du jour comparé à celui d'il y a une semaine (VeilleurDisque) ;
// - ce qui peut partir sans risque (MenageDisque), chaque catégorie avec SON moyen de ménage.
// Ménage honnête : RamWatch ne supprime lui-même que la corbeille et les temporaires anciens,
// après une confirmation sur la ligne même ; le reste passe par l'outil concerné ou par vous.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Linq;
using System.Threading;

namespace RamWatch
{
    internal sealed class PageDisque : PageDessinee
    {
        private const int MARGE = 24, ECART = 12;
        private const int HAUTEUR_DISQUE = 60, HAUTEUR_GROSSI = 46, HAUTEUR_MENAGE = 52;
        private const int RELECTURE_S = 30;               // disque.csv relu au plus toutes les 30 s
        private const int REMESURE_MIN = 10;              // catégories remesurées au plus toutes les 10 min
        private const int JOURS_PREDICTION = 90;          // au-delà, « plein dans 200 jours » n'aide personne

        private DonneesDisque _donnees = new DonneesDisque();
        private DateTime _relecture = DateTime.MinValue;

        // Catégories de ménage : mesurées sur un fil d'arrière-plan (37 s sur le PC de Cédric,
        // surtout les téléchargements et les caches), seulement quand la page est regardée.
        private volatile List<CategorieMenage> _categories;
        private volatile bool _mesureEnCours;
        private DateTime _prochaineMesure = DateTime.MinValue;

        private string _aConfirmer;                       // catégorie dont la suppression attend un « oui »
        private volatile string _enCours;                 // catégorie en train d'être vidée, ou null
        private readonly Dictionary<string, string> _resultats = new Dictionary<string, string>();  // sous verrou

        public override bool Actualiser() { return false; }  // tout se relit au dessin, page visible

        protected override void DessinerPage(Graphics g, RectangleF zone)
        {
            Relire();
            float x = zone.X + S(MARGE), largeur = zone.Width - 2 * S(MARGE);
            TitrePage(g, "Disque", x, zone.Y + S(20));
            Texte(g, "Ce qui occupe vos disques, ce qui a grossi, et ce qui peut partir sans risque.",
                Polices.Normale(9.5f), Charte.TexteSecond, x, zone.Y + S(50));

            RectangleF visible = new RectangleF(x, zone.Y + S(78), largeur, zone.Bottom - S(MARGE) - zone.Y - S(78));
            float y = DebutDefilement(g, visible);
            float largeurCarte = largeur - S(12);   // place pour l'ascenseur
            y = DessinerDisques(g, x, y, largeurCarte) + S(ECART);
            y = DessinerGrossis(g, x, y, largeurCarte) + S(ECART);
            y = DessinerMenage(g, x, y, largeurCarte);
            FinDefilement(g, y);
        }

        private void Relire()
        {
            DateTime maintenant = DateTime.Now;
            if (maintenant >= _relecture)
            {
                _relecture = maintenant.AddSeconds(RELECTURE_S);
                _donnees = VeilleurDisque.Lire();
            }
            if (maintenant >= _prochaineMesure && !_mesureEnCours && _enCours == null)
            {
                _prochaineMesure = maintenant.AddMinutes(REMESURE_MIN);
                _mesureEnCours = true;
                Thread fil = new Thread(delegate ()
                {
                    try { _categories = MenageDisque.Mesurer(); }
                    finally { _mesureEnCours = false; }
                });
                fil.IsBackground = true;
                fil.Priority = ThreadPriority.BelowNormal;   // la page reste fluide pendant la mesure
                fil.Start();
            }
        }

        // --- Carte 1 : vos disques ------------------------------------------------------------

        private float DessinerDisques(Graphics g, float x, float y, float largeur)
        {
            List<EspaceDisque> disques = _donnees.Disques;
            RectangleF carte = new RectangleF(x, y, largeur, S(44) + Math.Max(1, disques.Count) * S(HAUTEUR_DISQUE) + S(8));
            Carte(g, carte, "Vos disques");
            Font petite = Polices.Normale(9f);
            Texte(g, "espace libre sur 30 jours", petite, Charte.TexteSecond,
                carte.X + S(16) + Largeur("Vos disques", Polices.Grasse(10.5f)) + S(8), carte.Y + S(16));

            string systeme = Path.GetPathRoot(Environment.SystemDirectory).TrimEnd('\\');
            float ry = carte.Y + S(44);
            float xBarre = carte.X + S(200), largeurCourbe = S(150);   // 200 : « D: Disque Secondaire » tient
            float largeurBarre = carte.Right - S(16) - largeurCourbe - S(24) - xBarre;
            foreach (EspaceDisque d in disques)
            {
                string nom = !string.IsNullOrEmpty(d.Nom) ? d.Nom
                    : string.Equals(d.Lettre, systeme, StringComparison.OrdinalIgnoreCase) ? "Windows" : "Disque local";
                TexteCoupe(g, d.Lettre + " " + nom, Polices.Grasse(10f), Charte.Texte,
                    new RectangleF(carte.X + S(16), ry + S(8), xBarre - carte.X - S(28), S(20)));
                Texte(g, Format.Taille(d.Total), petite, Charte.TexteSecond, carte.X + S(16), ry + S(28));

                // Barre de la place occupée, ambre seulement sous le seuil (charte : la couleur alerte).
                RectangleF piste = new RectangleF(xBarre, ry + S(12), largeurBarre, S(8));
                Dessin.Remplir(g, Charte.Nuit700, piste, S(4));
                float occupe = d.Total > 0 ? (float)(d.Total - d.Libre) / d.Total : 0;
                if (occupe * piste.Width >= S(2))
                    Dessin.Remplir(g, d.Alerte ? Charte.Ambre : Charte.Vert, new RectangleF(piste.X, piste.Y, occupe * piste.Width, piste.Height), S(4));

                string libre = Format.Taille(d.Libre) + " libres";
                Font grasse = Polices.Grasse(9f);
                Texte(g, libre, d.Alerte ? grasse : petite, d.Alerte ? Charte.AmbreTexte : Charte.TexteSecond, xBarre, ry + S(28));
                string suite = Prediction(d.JoursAvantPlein);
                if (suite != null)
                    Texte(g, " · " + suite, petite, Charte.TexteSecond, xBarre + Largeur(libre, d.Alerte ? grasse : petite), ry + S(28));

                DessinerCourbe(g, d, new RectangleF(carte.Right - S(16) - largeurCourbe, ry + S(4), largeurCourbe, S(36)));
                ry += S(HAUTEUR_DISQUE);
            }
            if (disques.Count == 0)
                Texte(g, "Aucun disque interne lisible pour l'instant.", Polices.Normale(10f), Charte.TexteSecond, carte.X + S(16), ry + S(8));
            return carte.Bottom;
        }

        private static string Prediction(int jours)
        {
            if (jours < 0 || jours > JOURS_PREDICTION) return null;
            if (jours <= 1) return "plein d'ici un jour à ce rythme";
            return "plein dans environ " + jours + " jours à ce rythme";
        }

        // Place libre sur 30 jours : le haut est le plus libre ; une courbe qui descend se remplit.
        private void DessinerCourbe(Graphics g, EspaceDisque d, RectangleF r)
        {
            // Moins d'un jour de relevés : un point isolé, pas une tendance ; on attend.
            if (d.Courbe.Count < 2 || (d.Courbe[d.Courbe.Count - 1].Key - d.Courbe[0].Key).TotalHours < 24) return;
            DateTime fin = Horloge.Maintenant(), debut = fin.AddDays(-30);
            long min = d.Courbe.Min(p => p.Value), max = d.Courbe.Max(p => p.Value);
            // Écart minimal d'un Go : sans lui, quelques Mo de va-et-vient dessineraient des falaises.
            long ecart = Math.Max(max - min, 1L << 30);
            long milieu = (max + min) / 2;
            PointF[] points = d.Courbe.Select(p => new PointF(
                r.X + r.Width * (float)((p.Key - debut).TotalSeconds / (fin - debut).TotalSeconds),
                r.Y + r.Height / 2 - r.Height * 0.9f * (float)(p.Value - milieu) / ecart)).ToArray();
            SmoothingMode avant = g.SmoothingMode;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            using (Pen trait = new Pen(d.Alerte ? Charte.Ambre : Charte.Vert, S(2)))
                g.DrawLines(trait, points);
            g.SmoothingMode = avant;
        }

        // --- Carte 2 : ce qui a grossi --------------------------------------------------------

        private float DessinerGrossis(Graphics g, float x, float y, float largeur)
        {
            DonneesDisque d = _donnees;
            List<Croissance> grossis = d.Grossis;
            float hauteur = S(44) + (grossis.Count == 0 ? S(40) : S(24) + grossis.Count * S(HAUTEUR_GROSSI)) + S(8);
            RectangleF carte = new RectangleF(x, y, largeur, hauteur);
            Carte(g, carte, "Ce qui a grossi cette semaine");
            Font petite = Polices.Normale(9f);
            Texte(g, "relevé chaque jour, quand le PC est au calme", petite, Charte.TexteSecond,
                carte.X + S(16) + Largeur("Ce qui a grossi cette semaine", Polices.Grasse(10.5f)) + S(8), carte.Y + S(16));
            float ry = carte.Y + S(46);

            if (grossis.Count == 0)
            {
                Paragraphe(g, Attente(d), Polices.Normale(10f), Charte.TexteSecond, new RectangleF(carte.X + S(16), ry, carte.Width - S(32), S(40)));
                return carte.Bottom;
            }

            float xNom = carte.X + S(24), xAujourdhui = carte.X + carte.Width * 0.62f, xGain = carte.X + carte.Width * 0.80f, xLien = carte.Right - S(24);
            int jours = (int)Math.Round((d.DernierParcours - d.ParcoursCompare).TotalDays);
            Texte(g, "Dossier", petite, Charte.TexteSecond, xNom, ry);
            TexteADroite(g, "Aujourd'hui", petite, Charte.TexteSecond, xAujourdhui, ry);
            TexteADroite(g, "En " + jours + " jours", petite, Charte.TexteSecond, xGain, ry);
            ry += S(24);
            string profil = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            using (Pen filet = new Pen(Charte.Nuit700))
                foreach (Croissance c in grossis)
                {
                    g.DrawLine(filet, carte.X + S(16), ry, carte.Right - S(16), ry);
                    TexteCoupe(g, NomLisible(c.Dossier), Polices.Grasse(10f), Charte.Texte, new RectangleF(xNom, ry + S(6), xAujourdhui - xNom - S(90), S(20)));
                    TexteCoupe(g, @"C:\Users\…\" + c.Dossier, petite, Charte.TexteSecond, new RectangleF(xNom, ry + S(25), xAujourdhui - xNom - S(90), S(18)));
                    TexteADroite(g, Format.Taille(c.Octets), Polices.Normale(9.5f), Charte.Texte, xAujourdhui, ry + S(14));
                    TexteADroite(g, "+ " + Format.Taille(c.Gain), Polices.Grasse(9.5f), Charte.OrTexte, xGain, ry + S(14));
                    string chemin = Path.Combine(profil, c.Dossier);
                    Lien(g, "gro:" + c.Dossier, "Ouvrir", xLien, ry + S(14), delegate { Ouvrir(chemin); });
                    ry += S(HAUTEUR_GROSSI);
                }
            return carte.Bottom;
        }

        // Rien à comparer encore : on dit pourquoi et quand, comme la page Démarrage.
        private static string Attente(DonneesDisque d)
        {
            if (d.DernierParcours == DateTime.MinValue)
                return "Le premier relevé se fera aujourd'hui, quand le PC sera au calme. La comparaison viendra une semaine plus tard.";
            if (d.ParcoursCompare == DateTime.MinValue)
                return "Premier relevé fait le " + d.DernierParcours.ToString("dd/MM") + ". RamWatch pourra comparer à partir du "
                    + d.DernierParcours.AddDays(5).ToString("dd/MM") + ".";
            return "Aucun dossier n'a pris plus de " + Format.Taille(VeilleurDisque.MINI_GAIN) + " depuis le " + d.ParcoursCompare.ToString("dd/MM") + ".";
        }

        // « Videos\Montages » devient « Vidéos\Montages » : les dossiers du profil ont un nom français
        // dans l'Explorateur, c'est celui que l'utilisateur reconnaît.
        private static readonly Dictionary<string, string> NOMS_FRANCAIS = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            { "Videos", "Vidéos" }, { "Downloads", "Téléchargements" }, { "Pictures", "Images" },
            { "Music", "Musique" }, { "Desktop", "Bureau" }, { "Documents", "Documents" }
        };

        private static string NomLisible(string relatif)
        {
            if (relatif.StartsWith(@"AppData\Local\Temp", StringComparison.OrdinalIgnoreCase)) return "Fichiers temporaires";
            string[] parties = relatif.Split('\\');
            string francais;
            if (NOMS_FRANCAIS.TryGetValue(parties[0], out francais)) parties[0] = francais;
            return string.Join(@"\", parties);
        }

        // --- Carte 3 : ce qui peut partir sans risque -----------------------------------------

        private float DessinerMenage(Graphics g, float x, float y, float largeur)
        {
            List<CategorieMenage> categories = _categories;
            int n = categories == null ? 0 : categories.Count;
            DonneesDisque d = _donnees;
            float hauteur = S(44) + (n == 0 ? S(36) : n * S(HAUTEUR_MENAGE)) + S(48) + (d.RecupereCeMois > 0 ? S(26) : 0);
            RectangleF carte = new RectangleF(x, y, largeur, hauteur);
            Carte(g, carte, "Ce qui peut partir sans risque");
            Font petite = Polices.Normale(9f);
            float apresTitre = carte.X + S(16) + Largeur("Ce qui peut partir sans risque", Polices.Grasse(10.5f)) + S(8);
            float ry = carte.Y + S(44);

            if (categories == null)
            {
                Texte(g, "mesure en cours", petite, Charte.TexteSecond, apresTitre, carte.Y + S(16));
                Paragraphe(g, "RamWatch mesure la corbeille, les fichiers temporaires et les caches. Cela prend une minute environ.",
                    Polices.Normale(10f), Charte.TexteSecond, new RectangleF(carte.X + S(16), ry, carte.Width - S(32), S(36)));
                ry += S(36);
            }
            else
            {
                // Le total ne compte que ce qui part sans tri : vos vieux téléchargements restent à vous.
                long total = categories.Where(c => c.Octets > 0 && (c.Action == ActionMenage.RamWatchSupprime || c.Action == ActionMenage.OutilOfficiel)).Sum(c => c.Octets);
                if (total > 0) Texte(g, Format.Taille(total) + " à récupérer", petite, Charte.TexteSecond, apresTitre, carte.Y + S(16));
                if (n == 0)
                {
                    Paragraphe(g, "Rien à faire : corbeille vide, pas de vieux fichiers temporaires.", Polices.Normale(10f), Charte.TexteSecond,
                        new RectangleF(carte.X + S(16), ry, carte.Width - S(32), S(36)));
                    ry += S(36);
                }
                // Tous les boutons alignés à droite sur le plus large : les tailles forment une colonne.
                float largeurBoutons = categories.Count == 0 ? 0 : categories.Max(c => LargeurBouton(c.Bouton));
                largeurBoutons = Math.Max(largeurBoutons, LargeurBouton("Confirmer") + S(8) + LargeurBouton("Annuler"));
                float xTaille = carte.Right - S(16) - largeurBoutons - S(20);
                using (Pen filet = new Pen(Charte.Nuit700))
                    foreach (CategorieMenage c in categories)
                    {
                        if (ry > carte.Y + S(44)) g.DrawLine(filet, carte.X + S(16), ry, carte.Right - S(16), ry);
                        DessinerCategorie(g, c, carte, ry, xTaille);
                        ry += S(HAUTEUR_MENAGE);
                    }
            }

            Paragraphe(g, "RamWatch ne supprime lui-même que la corbeille et les temporaires anciens, après votre accord. Le reste passe par l'outil concerné ou par vous.",
                petite, Charte.TexteSecond, new RectangleF(carte.X + S(16), ry + S(10), carte.Width - S(32), S(36)));
            ry += S(48);
            if (d.RecupereCeMois > 0)
            {
                string montant = Format.Taille(d.RecupereCeMois) + " récupérés ce mois-ci";
                Font grasse = Polices.Grasse(9.5f);
                Texte(g, montant, grasse, Charte.OrTexte, carte.X + S(16), ry);
                Texte(g, "mesurés avant et après chaque ménage", petite, Charte.TexteSecond, carte.X + S(16) + Largeur(montant, grasse) + S(8), ry + S(1));
            }
            return carte.Bottom;
        }

        private void DessinerCategorie(Graphics g, CategorieMenage c, RectangleF carte, float ry, float xTaille)
        {
            Font petite = Polices.Normale(9f);
            float xNom = carte.X + S(24), largeurTexte = xTaille - xNom - S(80);
            TexteCoupe(g, c.Nom, Polices.Grasse(10f), Charte.Texte, new RectangleF(xNom, ry + S(8), largeurTexte, S(20)));

            // Seconde ligne : l'explication, ou la question de confirmation, ou le résultat du ménage.
            string resultat;
            lock (_resultats) _resultats.TryGetValue(c.Id, out resultat);
            bool confirmer = _aConfirmer == c.Id;
            string seconde = confirmer
                ? (c.Id == "corbeille" ? "Vider la corbeille ? Ces fichiers ne pourront plus être récupérés." : "Supprimer ces fichiers ? Ils ne pourront plus être récupérés.")
                : resultat ?? c.Explication;
            Color encre = confirmer ? Charte.AmbreTexte : resultat != null ? Charte.OrTexte : Charte.TexteSecond;
            TexteCoupe(g, seconde, petite, encre, new RectangleF(xNom, ry + S(28), xTaille - xNom, S(18)));

            TexteADroite(g, c.Octets < 0 ? "à voir" : Format.Taille(c.Octets), Polices.Normale(9.5f),
                c.Octets < 0 ? Charte.TexteSecond : Charte.Texte, xTaille, ry + S(17));

            float droite = carte.Right - S(16), yBouton = ry + S(10);
            if (_enCours == c.Id)
            {
                TexteADroite(g, "En cours…", petite, Charte.TexteSecond, droite, ry + S(18));
                return;
            }
            bool libre = _enCours == null;   // un seul ménage à la fois
            if (confirmer)
            {
                float annuler = LargeurBouton("Annuler");
                Bouton(g, "men:non", "Annuler", droite - annuler, yBouton, false, true, delegate { _aConfirmer = null; });
                Bouton(g, "men:oui", "Confirmer", droite - annuler - S(8) - LargeurBouton("Confirmer"), yBouton, true, libre,
                    delegate { _aConfirmer = null; Lancer(c); });
                return;
            }
            bool supprime = c.Action == ActionMenage.RamWatchSupprime;
            Bouton(g, "men:" + c.Id, c.Bouton, droite - LargeurBouton(c.Bouton), yBouton, supprime, libre, delegate
            {
                if (supprime) _aConfirmer = c.Id;   // jamais de suppression sur un seul clic
                else if (c.Action == ActionMenage.OutilOfficiel) Lancer(c);
                else MenageDisque.Executer(c);       // Paramètres ou dossier : s'ouvre, rien n'est touché
            });
        }

        // Vidage sur un fil d'arrière-plan : pip et npm peuvent mettre une minute. À la fin, le
        // résultat s'affiche sur la ligne et les catégories sont remesurées.
        private void Lancer(CategorieMenage c)
        {
            if (_enCours != null) return;
            _enCours = c.Id;
            Thread fil = new Thread(delegate ()
            {
                string message;
                try
                {
                    long gain = MenageDisque.Executer(c);
                    message = gain > 0 ? Format.Taille(gain) + " récupérés"
                        : gain < 0 ? (c.Id == "npm" ? "npm" : "pip") + " ne répond pas sur ce PC : rien n'a été touché."
                        : "Rien à récupérer : les fichiers restants sont encore utilisés.";
                }
                catch (Exception ex)
                {
                    // Un échec du ménage ne doit jamais faire tomber RamWatch : on le dit sur la ligne.
                    message = "Ménage interrompu : " + ex.Message;
                }
                lock (_resultats) _resultats[c.Id] = message;
                _enCours = null;
                _relecture = DateTime.MinValue;       // la place récupérée du mois change
                _prochaineMesure = DateTime.MinValue; // et les tailles aussi
            });
            fil.IsBackground = true;
            fil.Start();
        }

        // --- Outils ---------------------------------------------------------------------------

        // Lien de la charte : texte vert clair, cliquable, aligné à droite.
        private void Lien(Graphics g, string id, string texte, float droite, float y, Action clic)
        {
            Font police = Polices.Normale(9.5f);
            float largeur = Largeur(texte, police);
            Texte(g, texte, police, Survol == id ? Charte.Texte : Charte.VertClair, droite - largeur, y);
            Cliquable(id, new RectangleF(droite - largeur - S(4), y - S(4), largeur + S(8), S(24)), clic);
        }

        private float LargeurBouton(string texte)
        {
            return Largeur(texte, Polices.Normale(9.5f)) + S(28);
        }

        private static float Largeur(string texte, Font police)
        {
            return System.Windows.Forms.TextRenderer.MeasureText(texte, police).Width;
        }

        private static void Ouvrir(string chemin)
        {
            try { if (Directory.Exists(chemin)) Process.Start("explorer.exe", "\"" + chemin + "\""); }
            catch (System.ComponentModel.Win32Exception) { }
        }
    }
}
