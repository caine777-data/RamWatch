// Relevés du diagnostic « ce n'est pas la mémoire » (cahier § 5.12) : disque, bridage du
// processeur, mémoire de la carte graphique, par les compteurs de performance de Windows (PDH).
//
// Les compteurs sont nommés en anglais (PdhAddEnglishCounter) : ils marchent sur un Windows
// français, là où les noms traduits casseraient d'une langue à l'autre. Un compteur absent
// (désactivé, pilote graphique sans compteurs) donne -1 : la grandeur est ignorée, jamais fatale.
//
// Coût : la requête principale (4 compteurs) est relevée toutes les 5 s. Les deux requêtes par
// processus (465 instances sur le PC de Cédric) ne le sont que quand le disque ou la carte sature.
// Limite connue : le compteur d'entrées-sorties par processus compte aussi le réseau ; il désigne
// l'appli la plus active, ce qui suffit à nommer le coupable d'un disque saturé.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Runtime.InteropServices;
using Microsoft.Win32;

namespace RamWatch
{
    internal sealed class SondesSysteme
    {
        private const string CLE_CARTES = @"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}";

        private readonly IntPtr _requete, _requeteEs, _requeteCarte;
        private readonly IntPtr _inactiviteDisques, _limite, _carteDediee, _cartePartagee, _esProcessus, _carteProcessus;
        private readonly long _carteTotale;     // mémoire de la carte graphique la mieux dotée, 0 si inconnue
        private bool _esAmorce;                 // un débit se calcule entre deux relevés : le premier ne fait qu'amorcer
        private string _luidCarte = "";         // carte suivie : celle qui a le plus de mémoire dédiée occupée

        public SondesSysteme()
        {
            if (Natif.PdhOpenQuery(null, IntPtr.Zero, out _requete) != 0) _requete = IntPtr.Zero;
            _inactiviteDisques = Ajouter(_requete, @"\PhysicalDisk(*)\% Idle Time");
            _limite = Ajouter(_requete, @"\Processor Information(_Total)\% Performance Limit");
            _carteDediee = Ajouter(_requete, @"\GPU Adapter Memory(*)\Dedicated Usage");
            _cartePartagee = Ajouter(_requete, @"\GPU Adapter Memory(*)\Shared Usage");
            if (Natif.PdhOpenQuery(null, IntPtr.Zero, out _requeteEs) != 0) _requeteEs = IntPtr.Zero;
            _esProcessus = Ajouter(_requeteEs, @"\Process(*)\IO Data Bytes/sec");
            if (Natif.PdhOpenQuery(null, IntPtr.Zero, out _requeteCarte) != 0) _requeteCarte = IntPtr.Zero;
            _carteProcessus = Ajouter(_requeteCarte, @"\GPU Process Memory(*)\Dedicated Usage");
            _carteTotale = LireCarteTotale();
            if (_requete != IntPtr.Zero) Natif.PdhCollectQueryData(_requete);   // amorce : les pourcentages se calculent entre deux relevés
        }

        /// <summary>Un relevé. processeur : occupation totale déjà mesurée par MesureProcesseur.</summary>
        public MesureInstant Relever(int processeur, List<GroupeProcessus> groupes)
        {
            MesureInstant m = new MesureInstant { Processeur = processeur };
            GroupeProcessus chaud = groupes.OrderByDescending(g => g.Coeurs).FirstOrDefault();
            if (chaud != null && chaud.Coeurs >= 0.5) m.AppliProcesseur = chaud.Libelle;
            Natif.SYSTEM_POWER_STATUS alimentation;
            m.SurBatterie = Natif.GetSystemPowerStatus(out alimentation) && alimentation.ACLineStatus == 0;
            if (_requete == IntPtr.Zero || Natif.PdhCollectQueryData(_requete) != 0) return m;

            // Le disque le plus occupé : « _Total » ferait la moyenne d'un C: saturé et d'un D: au repos.
            List<KeyValuePair<string, double>> disques = Valeurs(_inactiviteDisques).Where(v => v.Key != "_Total").ToList();
            if (disques.Count > 0) m.Disque = Borne(100 - disques.Min(v => v.Value));
            List<KeyValuePair<string, double>> limite = Valeurs(_limite);
            if (limite.Count > 0) m.Limite = Borne(limite[0].Value);

            List<KeyValuePair<string, double>> dediee = Valeurs(_carteDediee);
            if (dediee.Count > 0 && _carteTotale > 0)
            {
                KeyValuePair<string, double> principale = dediee.OrderByDescending(v => v.Value).First();
                _luidCarte = Luid(principale.Key);
                m.Carte = Borne(100.0 * principale.Value / _carteTotale);
                m.DebordementOctets = (long)Valeurs(_cartePartagee).Where(v => Luid(v.Key) == _luidCarte).Select(v => v.Value).DefaultIfEmpty(0).Max();
            }

            if (m.Disque >= Diagnostic.SEUIL_DISQUE) m.AppliDisque = PlusActiveSurDisque(groupes);
            else _esAmorce = false;
            if (m.Carte >= Diagnostic.SEUIL_CARTE)
            {
                KeyValuePair<int, long> top = CarteParProcessus().OrderByDescending(kv => kv.Value).FirstOrDefault();
                if (top.Value > 0) m.AppliCarte = Libelle(top.Key, groupes);
            }
            return m;
        }

        /// <summary>Mémoire de la carte graphique tenue par chaque processus (identifiant → octets).
        /// Un seul relevé suffit : c'est une quantité, pas un débit.</summary>
        public Dictionary<int, long> CarteParProcessus()
        {
            Dictionary<int, long> parPid = new Dictionary<int, long>();
            if (_requeteCarte == IntPtr.Zero || Natif.PdhCollectQueryData(_requeteCarte) != 0) return parPid;
            foreach (KeyValuePair<string, double> v in Valeurs(_carteProcessus))
            {
                // « pid_2300_luid_0x00000000_0x000167B7_phys_0 »
                if (_luidCarte.Length > 0 && Luid(v.Key) != _luidCarte) continue;
                string[] morceaux = v.Key.Split('_');
                int pid;
                if (morceaux.Length < 2 || !int.TryParse(morceaux[1], out pid)) continue;
                long deja;
                parPid.TryGetValue(pid, out deja);
                parPid[pid] = deja + (long)v.Value;
            }
            return parPid;
        }

        // --- Détails ----------------------------------------------------------------

        private string PlusActiveSurDisque(List<GroupeProcessus> groupes)
        {
            if (_requeteEs == IntPtr.Zero || Natif.PdhCollectQueryData(_requeteEs) != 0) return "";
            if (!_esAmorce) { _esAmorce = true; return ""; }
            // Instances « svchost », « svchost#3 »… : additionnées par nom d'exécutable.
            var parNom = Valeurs(_esProcessus).Where(v => v.Key != "_Total" && v.Key != "Idle")
                .GroupBy(v => v.Key.Split('#')[0], StringComparer.OrdinalIgnoreCase)
                .Select(g => new KeyValuePair<string, double>(g.Key, g.Sum(v => v.Value)))
                .OrderByDescending(kv => kv.Value).FirstOrDefault();
            if (parNom.Key == null || parNom.Value <= 0) return "";
            GroupeProcessus groupe = groupes.FirstOrDefault(g => string.Equals(g.Nom, parNom.Key, StringComparison.OrdinalIgnoreCase));
            return groupe != null ? groupe.Libelle : parNom.Key;
        }

        private static string Libelle(int pid, List<GroupeProcessus> groupes)
        {
            GroupeProcessus groupe = groupes.FirstOrDefault(g => g.Ids.Contains(pid));
            if (groupe != null) return groupe.Libelle;
            try { using (Process p = Process.GetProcessById(pid)) return p.ProcessName; }
            catch (ArgumentException) { return ""; }      // processus terminé entre-temps
            catch (InvalidOperationException) { return ""; }
        }

        private static string Luid(string instance)
        {
            int debut = instance.IndexOf("luid_", StringComparison.Ordinal);
            int fin = instance.IndexOf("_phys", StringComparison.Ordinal);
            return debut < 0 || fin < debut ? "" : instance.Substring(debut, fin - debut);
        }

        private static int Borne(double v) { return Math.Max(0, Math.Min(100, (int)Math.Round(v))); }

        private static IntPtr Ajouter(IntPtr requete, string chemin)
        {
            IntPtr compteur;
            if (requete == IntPtr.Zero || Natif.PdhAddEnglishCounter(requete, chemin, IntPtr.Zero, out compteur) != 0) return IntPtr.Zero;
            return compteur;
        }

        // Valeurs de toutes les instances d'un compteur ; liste vide si le compteur manque ou n'a pas de valeur.
        private static List<KeyValuePair<string, double>> Valeurs(IntPtr compteur)
        {
            List<KeyValuePair<string, double>> valeurs = new List<KeyValuePair<string, double>>();
            if (compteur == IntPtr.Zero) return valeurs;
            uint taille = 0, nombre;
            Natif.PdhGetFormattedCounterArray(compteur, Natif.PDH_FMT_DOUBLE, ref taille, out nombre, IntPtr.Zero);
            if (taille == 0) return valeurs;
            IntPtr tampon = Marshal.AllocHGlobal((int)taille);
            try
            {
                if (Natif.PdhGetFormattedCounterArray(compteur, Natif.PDH_FMT_DOUBLE, ref taille, out nombre, tampon) != 0) return valeurs;
                int pas = Marshal.SizeOf(typeof(Natif.PDH_FMT_COUNTERVALUE_ITEM));
                for (int i = 0; i < nombre; i++)
                {
                    Natif.PDH_FMT_COUNTERVALUE_ITEM element = (Natif.PDH_FMT_COUNTERVALUE_ITEM)Marshal.PtrToStructure(
                        new IntPtr(tampon.ToInt64() + i * pas), typeof(Natif.PDH_FMT_COUNTERVALUE_ITEM));
                    if (element.Statut == 0) valeurs.Add(new KeyValuePair<string, double>(Marshal.PtrToStringUni(element.Nom), element.Valeur));
                }
            }
            finally { Marshal.FreeHGlobal(tampon); }
            return valeurs;
        }

        // Taille de la mémoire de la carte la mieux dotée, lue là où le pilote l'écrit.
        // On garde le maximum : sur un portable, la carte intégrée n'a pas de mémoire propre.
        private static long LireCarteTotale()
        {
            long meilleure = 0;
            try
            {
                using (RegistryKey classe = Registry.LocalMachine.OpenSubKey(CLE_CARTES))
                {
                    if (classe == null) return 0;
                    foreach (string nom in classe.GetSubKeyNames().Where(n => n.All(char.IsDigit)))
                        using (RegistryKey carte = classe.OpenSubKey(nom))
                        {
                            object valeur = carte == null ? null : carte.GetValue("HardwareInformation.qwMemorySize");
                            long octets = valeur is long ? (long)valeur : valeur is byte[] && ((byte[])valeur).Length == 8 ? BitConverter.ToInt64((byte[])valeur, 0) : 0;
                            meilleure = Math.Max(meilleure, octets);
                        }
                }
            }
            catch (System.Security.SecurityException) { }   // sous-clé protégée : on garde ce qu'on a déjà lu
            catch (UnauthorizedAccessException) { }
            return meilleure;
        }
    }
}
