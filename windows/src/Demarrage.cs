// Intégration à Windows : lancement à l'ouverture de session et épinglage de
// l'icône près de l'horloge. Tout se passe dans HKCU : aucun droit administrateur.

using System;
using System.Windows.Forms;
using Microsoft.Win32;

namespace RamWatch
{
    internal static class Demarrage
    {
        private const string CLE_RUN = @"Software\Microsoft\Windows\CurrentVersion\Run";
        private const string NOM_VALEUR = "RamWatch";

        // Chemin entre guillemets : le dossier d'installation peut contenir des espaces.
        private static string Commande { get { return "\"" + Application.ExecutablePath + "\""; } }

        /// <summary>Vrai si Windows lance cet exe-ci à l'ouverture de session.</summary>
        public static bool EstActif()
        {
            using (RegistryKey cle = Registry.CurrentUser.OpenSubKey(CLE_RUN))
            {
                object valeur = cle == null ? null : cle.GetValue(NOM_VALEUR);
                return valeur is string && string.Equals((string)valeur, Commande, StringComparison.OrdinalIgnoreCase);
            }
        }

        public static void Activer(bool actif)
        {
            using (RegistryKey cle = Registry.CurrentUser.CreateSubKey(CLE_RUN))
            {
                if (actif) cle.SetValue(NOM_VALEUR, Commande);
                else if (cle.GetValue(NOM_VALEUR) != null) cle.DeleteValue(NOM_VALEUR);
            }
        }
    }

    internal static class Epinglage
    {
        // Windows 11 range chaque icône de notification dans une sous-clé de celle-ci,
        // créée la première fois que l'icône s'affiche. IsPromoted = 1 la sort du menu « ^ ».
        // C'est la valeur que modifie Paramètres > Personnalisation > Barre des tâches.
        private const string CLE_ICONES = @"Control Panel\NotifyIconSettings";

        /// <summary>Met l'icône de RamWatch en évidence. Renvoie faux si Windows n'a pas
        /// encore créé son entrée (l'icône vient d'apparaître) : réessayer plus tard.</summary>
        public static bool Epingler()
        {
            using (RegistryKey icones = Registry.CurrentUser.OpenSubKey(CLE_ICONES))
            {
                if (icones == null) return false;
                foreach (string id in icones.GetSubKeyNames())
                {
                    using (RegistryKey icone = icones.OpenSubKey(id, true))
                    {
                        object chemin = icone == null ? null : icone.GetValue("ExecutablePath");
                        if (!(chemin is string) || !string.Equals((string)chemin, Application.ExecutablePath, StringComparison.OrdinalIgnoreCase))
                            continue;
                        icone.SetValue("IsPromoted", 1, RegistryValueKind.DWord);
                        return true;
                    }
                }
            }
            return false;
        }
    }
}
