// Veilleur du disque (cahier § 5.15, cadrage CADRAGE_DISQUE_DEMARRAGE.md piste A).
//
// Deux mesures, de coûts très différents :
//  - l'espace libre de chaque disque, une fois par heure : quasi gratuit (DriveInfo) ;
//  - la taille des dossiers du profil, une fois par jour : un parcours complet, donc lent. Il tourne
//    dans un fil en mode arrière-plan (priorité processeur ET disque abaissées par Windows), se met
//    en pause quand le PC travaille (processeur > 50 % ou jeu), et n'est enregistré que s'il est allé
//    au bout : un parcours partiel ferait croire qu'un dossier a maigri.
//
// Tout va dans %APPDATA%\RamWatch\disque.csv, séparateur « ; », une ligne par fait :
//   E;date;C:;libre;total            espace d'un disque
//   D;date;Videos\Montages;octets    taille d'un dossier du profil (profondeur 1 à 3, 50 Mo au moins)
//   F;date;secondes                  fin d'un parcours complet : ses lignes D valent quelque chose
//   R;date;catégorie;octets          place récupérée par le ménage (MenageDisque.cs)

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

namespace RamWatch
{
    internal sealed class EspaceDisque
    {
        public string Lettre, Nom;
        public long Libre, Total;
        public List<KeyValuePair<DateTime, long>> Courbe = new List<KeyValuePair<DateTime, long>>();  // libre, 30 jours
        public bool Alerte { get { return VeilleurDisque.SousLeSeuil(Libre, Total); } }
        public int JoursAvantPlein = -1;   // -1 : pas de tendance fiable, on ne prédit rien
    }

    internal sealed class Croissance
    {
        public string Dossier;   // relatif au profil : « Videos\Montages »
        public long Octets, Gain;
    }

    internal sealed class DonneesDisque
    {
        public List<EspaceDisque> Disques = new List<EspaceDisque>();
        public DateTime DernierParcours = DateTime.MinValue, ParcoursCompare = DateTime.MinValue;
        public Dictionary<string, long> Tailles = new Dictionary<string, long>(StringComparer.OrdinalIgnoreCase);
        public List<Croissance> Grossis = new List<Croissance>();
        public long RecupereCeMois;
    }

    internal static class VeilleurDisque
    {
        public const int SEUIL_POURCENT = 10;
        public const long SEUIL_OCTETS = 20L << 30;
        // Au-delà de 90 jours, la tendance d'une quinzaine ne vaut plus rien : on se tait (cahier § 5.15).
        public const int JOURS_PLEIN_MAX = 90;
        private const int JOURS_COURBE = 30, JOURS_PENTE = 14, JOURS_CONSERVES = 35, JOURS_RECUPERES = 400;
        private const int PROFONDEUR = 3;                    // AppData\Local\Docker : il faut 3 niveaux
        private const long MINI_LIGNE = 50L << 20;           // en dessous, un dossier n'intéresse personne
        public const long MINI_GAIN = 500L << 20;            // « a grossi » : au moins 500 Mo en une semaine
        private const int CHARGE_MAX = 50;
        private static readonly TimeSpan BUDGET_ACTIF = TimeSpan.FromMinutes(20);
        private static readonly TimeSpan ATTENTE_APRES_LANCEMENT = TimeSpan.FromMinutes(10);
        private const string FORMAT_DATE = "yyyy-MM-ddTHH:mm:ss";
        public static readonly string Chemin = Path.Combine(Reglages.Dossier, "disque.csv");

        private static readonly object _verrou = new object();
        private static DateTime _prochainEspace = DateTime.MinValue, _prochainEssai = DateTime.MinValue, _lancement = DateTime.MinValue;
        private static volatile bool _occupe, _enCours;

        // --- Relevé périodique (appelé toutes les 5 s par Programme.Relever) ---------------------

        public static void Relever(int processeur, bool jeu)
        {
            DateTime maintenant = Horloge.Maintenant();
            if (_lancement == DateTime.MinValue) { _lancement = maintenant; Purger(); }
            _occupe = processeur > CHARGE_MAX || jeu;

            if (maintenant >= _prochainEspace)
            {
                _prochainEspace = maintenant.AddHours(1);
                StringBuilder lignes = new StringBuilder();
                foreach (DriveInfo d in DisquesFixes())
                    lignes.AppendLine(string.Join(";", "E", Date(maintenant), d.Name.TrimEnd('\\'), d.AvailableFreeSpace, d.TotalSize));
                Ajouter(lignes.ToString());
            }

            // Un parcours par jour, jamais dans les 10 premières minutes : c'est le moment où le PC démarre.
            if (_enCours || maintenant < _prochainEssai || maintenant - _lancement < ATTENTE_APRES_LANCEMENT) return;
            _prochainEssai = maintenant.AddHours(2);
            if (DernierParcours().Date == maintenant.Date) return;
            _enCours = true;
            Thread fil = new Thread(Parcourir) { IsBackground = true, Name = "Veilleur du disque", Priority = ThreadPriority.Lowest };
            fil.Start();
        }

        /// <summary>Disques internes prêts (ni clé USB, ni lecteur réseau, ni DVD).</summary>
        public static IEnumerable<DriveInfo> DisquesFixes()
        {
            foreach (DriveInfo d in DriveInfo.GetDrives())
            {
                bool pret;
                try { pret = d.DriveType == DriveType.Fixed && d.IsReady && d.TotalSize > 0; }
                catch (IOException) { pret = false; }
                if (pret) yield return d;
            }
        }

        // --- Parcours quotidien du profil -------------------------------------------------------

        [DllImport("kernel32.dll")] private static extern IntPtr GetCurrentThread();
        [DllImport("kernel32.dll")] private static extern bool SetThreadPriority(IntPtr fil, int priorite);
        private const int THREAD_MODE_BACKGROUND_BEGIN = 0x00010000, THREAD_MODE_BACKGROUND_END = 0x00020000;

        // Fichiers dont le contenu est dans le nuage (OneDrive « à la demande ») : leur taille n'occupe
        // pas le disque, les compter mentirait.
        private const FileAttributes DANS_LE_NUAGE = FileAttributes.Offline | (FileAttributes)0x00040000 | (FileAttributes)0x00400000;

        private static void Parcourir()
        {
            // Mode arrière-plan : Windows abaisse aussi la priorité des lectures disque de ce fil.
            SetThreadPriority(GetCurrentThread(), THREAD_MODE_BACKGROUND_BEGIN);
            try
            {
                string profil = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
                Stopwatch actif = Stopwatch.StartNew();
                Dictionary<string, long> tailles = Mesurer(profil, delegate
                {
                    while (_occupe) { actif.Stop(); Thread.Sleep(5000); actif.Start(); }
                    return actif.Elapsed < BUDGET_ACTIF;
                });
                if (tailles == null)
                {
                    Journal.Ecrire("Veilleur du disque", "", "parcours du profil trop long, abandonné pour aujourd'hui");
                    _prochainEssai = Horloge.Maintenant().Date.AddDays(1);
                    return;
                }
                string date = Date(Horloge.Maintenant());
                StringBuilder lignes = new StringBuilder();
                foreach (KeyValuePair<string, long> t in tailles.Where(t => t.Value >= MINI_LIGNE))
                    lignes.AppendLine(string.Join(";", "D", date, t.Key.Replace(';', ','), t.Value));
                lignes.AppendLine(string.Join(";", "F", date, (int)actif.Elapsed.TotalSeconds));
                Ajouter(lignes.ToString());
            }
            catch (Exception ex)
            {
                // Le veilleur ne doit jamais faire tomber RamWatch : on note, on réessaiera.
                Journal.Ecrire("Veilleur du disque", "", "parcours interrompu : " + ex.Message);
            }
            finally
            {
                SetThreadPriority(GetCurrentThread(), THREAD_MODE_BACKGROUND_END);
                _enCours = false;
            }
        }

        /// <summary>Taille de chaque dossier de profondeur 1 à 3 sous racine (clé relative).
        /// continuer est appelé régulièrement ; s'il répond non, le parcours s'arrête et rend null.
        /// Les jonctions et liens ne sont pas suivis : ils mènent ailleurs, parfois en boucle.</summary>
        public static Dictionary<string, long> Mesurer(string racine, Func<bool> continuer)
        {
            Dictionary<string, long> tailles = new Dictionary<string, long>(StringComparer.OrdinalIgnoreCase);
            Stack<string> pile = new Stack<string>();
            pile.Push(racine);
            int dossiers = 0;
            while (pile.Count > 0)
            {
                if (++dossiers % 200 == 0 && continuer != null && !continuer()) return null;
                string dossier = pile.Pop();
                long ici = 0;
                try
                {
                    foreach (FileSystemInfo info in new DirectoryInfo(dossier).EnumerateFileSystemInfos())
                    {
                        if ((info.Attributes & FileAttributes.ReparsePoint) != 0) continue;
                        if ((info.Attributes & FileAttributes.Directory) != 0) pile.Push(info.FullName);
                        else if ((info.Attributes & DANS_LE_NUAGE) == 0) ici += ((FileInfo)info).Length;
                    }
                }
                catch (UnauthorizedAccessException) { }
                catch (IOException) { }
                catch (System.Security.SecurityException) { }
                if (ici == 0) continue;
                string relatif = dossier.Length > racine.Length ? dossier.Substring(racine.Length).Trim('\\') : "";
                foreach (string cle in Ancetres(relatif))
                {
                    long t;
                    tailles.TryGetValue(cle, out t);
                    tailles[cle] = t + ici;
                }
            }
            return tailles;
        }

        /// <summary>« a\b\c\d » → « a », « a\b », « a\b\c » : les clés qui reçoivent la taille d'un dossier.</summary>
        public static IEnumerable<string> Ancetres(string relatif)
        {
            if (string.IsNullOrEmpty(relatif)) yield break;
            string[] morceaux = relatif.Split('\\');
            for (int n = 1; n <= Math.Min(PROFONDEUR, morceaux.Length); n++)
                yield return string.Join("\\", morceaux, 0, n);
        }

        // --- Règles pures (testées) ---------------------------------------------------------

        /// <summary>Alerte sous 10 % libres ou 20 Go, le plus bas des deux : un grand disque n'alerte
        /// pas à 200 Go libres, un petit pas à 20 Go sur 64.</summary>
        public static bool SousLeSeuil(long libre, long total)
        {
            if (total <= 0) return false;
            return libre < Math.Min(total * SEUIL_POURCENT / 100, SEUIL_OCTETS);
        }

        /// <summary>Jours avant que le disque soit plein, d'après la pente des 14 derniers jours.
        /// -1 si la place ne baisse pas, si l'historique couvre moins de 7 jours, si le plein est à plus de 90 jours, ou si les points
        /// s'écartent trop d'une droite (R² < 0,7) : une prédiction instable ferait peur pour rien.</summary>
        public static int JoursAvantPlein(IList<KeyValuePair<DateTime, long>> points, DateTime maintenant)
        {
            List<KeyValuePair<DateTime, long>> recents = points.Where(p => p.Key >= maintenant.AddDays(-JOURS_PENTE)).ToList();
            if (recents.Count < 24 || (maintenant - recents[0].Key).TotalDays < 7) return -1;
            double n = recents.Count, sx = 0, sy = 0, sxx = 0, sxy = 0, syy = 0;
            foreach (KeyValuePair<DateTime, long> p in recents)
            {
                double x = (p.Key - maintenant).TotalDays, y = p.Value / 1e9;
                sx += x; sy += y; sxx += x * x; sxy += x * y; syy += y * y;
            }
            double vx = n * sxx - sx * sx, vy = n * syy - sy * sy;
            if (vx <= 0 || vy <= 0) return -1;
            double pente = (n * sxy - sx * sy) / vx;              // Go par jour
            double r2 = Math.Pow(n * sxy - sx * sy, 2) / (vx * vy);
            if (pente >= 0 || r2 < 0.7) return -1;
            double libre = recents[recents.Count - 1].Value / 1e9;
            double jours = libre / -pente;
            return jours > JOURS_PLEIN_MAX ? -1 : (int)Math.Ceiling(jours);
        }

        /// <summary>Les dossiers qui ont le plus grossi, sans doublon : si un sous-dossier explique à lui
        /// seul 80 % de la hausse de son parent, c'est lui qu'on montre (plus parlant) ; un dossier dont
        /// le parent ou l'enfant est déjà listé est sauté.</summary>
        public static List<Croissance> Grossis(Dictionary<string, long> avant, Dictionary<string, long> apres, int maximum)
        {
            Dictionary<string, long> gains = new Dictionary<string, long>(StringComparer.OrdinalIgnoreCase);
            foreach (KeyValuePair<string, long> t in apres)
            {
                long vieux;
                avant.TryGetValue(t.Key, out vieux);
                if (t.Value - vieux >= MINI_GAIN) gains[t.Key] = t.Value - vieux;
            }
            List<string> candidats = gains.Keys.Where(cle => !gains.Any(g =>
                g.Key.StartsWith(cle + "\\", StringComparison.OrdinalIgnoreCase) && g.Value >= gains[cle] * 0.8)).ToList();
            List<Croissance> retenus = new List<Croissance>();
            foreach (string cle in candidats.OrderByDescending(c => gains[c]))
            {
                if (retenus.Any(r => Parente(r.Dossier, cle))) continue;
                retenus.Add(new Croissance { Dossier = cle, Octets = apres[cle], Gain = gains[cle] });
                if (retenus.Count == maximum) break;
            }
            return retenus;
        }

        private static bool Parente(string a, string b)
        {
            return a.StartsWith(b + "\\", StringComparison.OrdinalIgnoreCase) || b.StartsWith(a + "\\", StringComparison.OrdinalIgnoreCase);
        }

        // --- Lecture pour la page ---------------------------------------------------------------

        /// <summary>Tout ce que la page affiche : disques et courbes, dernier parcours comparé à celui
        /// d'au moins 5 jours plus tôt (le plus proche de 7 jours), place récupérée ce mois-ci.</summary>
        public static DonneesDisque Lire()
        {
            DonneesDisque d = new DonneesDisque();
            DateTime maintenant = Horloge.Maintenant();
            Dictionary<string, EspaceDisque> disques = new Dictionary<string, EspaceDisque>(StringComparer.OrdinalIgnoreCase);
            Dictionary<DateTime, Dictionary<string, long>> parcours = new Dictionary<DateTime, Dictionary<string, long>>();
            HashSet<DateTime> complets = new HashSet<DateTime>();

            foreach (string[] c in Lignes())
            {
                DateTime quand;
                if (c.Length < 3 || !DateTime.TryParseExact(c[1], FORMAT_DATE, CultureInfo.InvariantCulture, DateTimeStyles.None, out quand)) continue;
                long a, b;
                if (c[0] == "E" && c.Length >= 5 && long.TryParse(c[3], out a) && long.TryParse(c[4], out b))
                {
                    EspaceDisque e;
                    if (!disques.TryGetValue(c[2], out e)) disques[c[2]] = e = new EspaceDisque { Lettre = c[2] };
                    e.Libre = a; e.Total = b;
                    if (quand >= maintenant.AddDays(-JOURS_COURBE)) e.Courbe.Add(new KeyValuePair<DateTime, long>(quand, a));
                }
                else if (c[0] == "D" && c.Length >= 4 && long.TryParse(c[3], out a))
                {
                    Dictionary<string, long> p;
                    if (!parcours.TryGetValue(quand, out p)) parcours[quand] = p = new Dictionary<string, long>(StringComparer.OrdinalIgnoreCase);
                    p[c[2]] = a;
                }
                else if (c[0] == "F") complets.Add(quand);
                else if (c[0] == "R" && c.Length >= 4 && long.TryParse(c[3], out a) && quand.Year == maintenant.Year && quand.Month == maintenant.Month)
                    d.RecupereCeMois += a;
            }

            // L'espace du moment prime sur la dernière ligne (jusqu'à une heure de retard).
            foreach (DriveInfo vivant in DisquesFixes())
            {
                string lettre = vivant.Name.TrimEnd('\\');
                EspaceDisque e;
                if (!disques.TryGetValue(lettre, out e)) disques[lettre] = e = new EspaceDisque { Lettre = lettre };
                e.Libre = vivant.AvailableFreeSpace; e.Total = vivant.TotalSize;
                try { e.Nom = vivant.VolumeLabel; } catch (IOException) { }
            }
            foreach (EspaceDisque e in disques.Values.Where(x => x.Nom != null).OrderBy(x => x.Lettre))
            {
                e.JoursAvantPlein = JoursAvantPlein(e.Courbe, maintenant);
                d.Disques.Add(e);
            }

            List<DateTime> dates = complets.Where(parcours.ContainsKey).OrderBy(x => x).ToList();
            if (dates.Count > 0)
            {
                d.DernierParcours = dates[dates.Count - 1];
                d.Tailles = parcours[d.DernierParcours];
                List<DateTime> anciens = dates.Where(x => (d.DernierParcours - x).TotalDays >= 5).ToList();
                if (anciens.Count > 0)
                {
                    d.ParcoursCompare = anciens.OrderBy(x => Math.Abs((d.DernierParcours - x).TotalDays - 7)).First();
                    d.Grossis = Grossis(parcours[d.ParcoursCompare], d.Tailles, 5);
                }
            }
            return d;
        }

        private static DateTime DernierParcours()
        {
            DateTime dernier = DateTime.MinValue, quand;
            foreach (string[] c in Lignes())
                if (c[0] == "F" && c.Length >= 2 && DateTime.TryParseExact(c[1], FORMAT_DATE, CultureInfo.InvariantCulture, DateTimeStyles.None, out quand) && quand > dernier)
                    dernier = quand;
            return dernier;
        }

        // --- Fichier ----------------------------------------------------------------------------

        /// <summary>Note une place récupérée par le ménage (MenageDisque).</summary>
        public static void NoterRecupere(string categorie, long octets)
        {
            if (octets > 0) Ajouter(string.Join(";", "R", Date(Horloge.Maintenant()), categorie.Replace(';', ','), octets) + Environment.NewLine);
        }

        /// <summary>Retire les relevés de plus de 35 jours ; la place récupérée se garde 400 jours.</summary>
        private static void Purger()
        {
            if (!File.Exists(Chemin)) return;
            try
            {
                string limite = Date(Horloge.Maintenant().AddDays(-JOURS_CONSERVES));
                string limiteR = Date(Horloge.Maintenant().AddDays(-JOURS_RECUPERES));
                string[] lignes;
                lock (_verrou) lignes = File.ReadAllLines(Chemin, Encoding.UTF8);
                // « E;2026-12-14T… » : la date commence au 3e caractère et se compare comme du texte.
                string[] gardees = lignes.Where(l => l.Length > 2
                    && string.CompareOrdinal(l.Substring(2), l[0] == 'R' ? limiteR : limite) >= 0).ToArray();
                if (gardees.Length != lignes.Length)
                    lock (_verrou) File.WriteAllLines(Chemin, gardees, new UTF8Encoding(false));
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        private static List<string[]> Lignes()
        {
            string[] lignes;
            try { lock (_verrou) lignes = File.Exists(Chemin) ? File.ReadAllLines(Chemin, Encoding.UTF8) : new string[0]; }
            catch (IOException) { lignes = new string[0]; }   // fichier pris un instant : page vide, pas d'erreur
            return lignes.Select(l => l.Split(';')).ToList();
        }

        // Le fil du parcours et celui de l'interface écrivent tous deux : le verrou évite les lignes mêlées.
        private static void Ajouter(string lignes)
        {
            if (string.IsNullOrEmpty(lignes)) return;
            try
            {
                Directory.CreateDirectory(Reglages.Dossier);
                lock (_verrou) File.AppendAllText(Chemin, lignes, new UTF8Encoding(false));
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }

        private static string Date(DateTime quand) { return quand.ToString(FORMAT_DATE, CultureInfo.InvariantCulture); }
    }
}
