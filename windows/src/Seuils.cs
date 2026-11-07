// Seuils de RamWatch (cahier § 3 et § 5.1). Les seuils d'alerte et d'inactivité
// se règlent dans la fenêtre Réglages et sont enregistrés avec les autres réglages ;
// le reste de l'appli les lit ici, sans savoir d'où ils viennent.

using System;

namespace RamWatch
{
    /// <summary>Valeurs réglables, enregistrées dans reglages.json.</summary>
    internal sealed class ValeursSeuils
    {
        // Mémoire engagée (commit) en % de la limite : risque de plantage.
        public int CommitOrange { get; set; }
        public int CommitRouge { get; set; }
        public int CommitCritique { get; set; }
        // RAM physique disponible en % du total : le PC rame.
        public int RamOrange { get; set; }
        public int RamRouge { get; set; }
        // Une appli n'est candidate au dégonflage ou à la fermeture qu'après ce délai sans activité.
        public int InactiviteMin { get; set; }

        /// <summary>Valeurs conseillées, validées avec Cédric le 2026-11-07.</summary>
        public ValeursSeuils()
        {
            CommitOrange = 70;
            CommitRouge = 85;
            CommitCritique = 95;
            RamOrange = 15;
            RamRouge = 10;
            InactiviteMin = 15;
        }

        /// <summary>Remet les seuils dans un ordre cohérent (orange avant rouge avant critique),
        /// quel que soit le champ que l'utilisateur vient de modifier.</summary>
        public void Corriger()
        {
            CommitOrange = Borner(CommitOrange, 30, 97);
            CommitRouge = Borner(CommitRouge, CommitOrange + 1, 98);
            CommitCritique = Borner(CommitCritique, CommitRouge + 1, 99);
            RamOrange = Borner(RamOrange, 3, 50);
            RamRouge = Borner(RamRouge, 1, RamOrange - 1);
            InactiviteMin = Borner(InactiviteMin, 1, 240);
        }

        private static int Borner(int valeur, int min, int max) { return Math.Max(min, Math.Min(max, valeur)); }
    }

    internal static class Seuils
    {
        private static ValeursSeuils _valeurs = new ValeursSeuils();

        /// <summary>Branche les seuils sur les réglages chargés (appelé au démarrage).</summary>
        public static void Utiliser(ValeursSeuils valeurs) { _valeurs = valeurs; }

        public static int CommitOrange { get { return _valeurs.CommitOrange; } }
        public static int CommitRouge { get { return _valeurs.CommitRouge; } }
        public static int CommitCritique { get { return _valeurs.CommitCritique; } }
        public static int RamOrange { get { return _valeurs.RamOrange; } }
        public static int RamRouge { get { return _valeurs.RamRouge; } }
        public static int InactiviteMin { get { return _valeurs.InactiviteMin; } }

        // Valeurs techniques, non réglables : les changer demande de comprendre l'algorithme.

        // Relevés consécutifs (toutes les 5 s) avant d'agir : on ignore les pics d'une seconde.
        public const int RELEVES_CONFIRMATION = 2;

        // Anticipation (cahier § 5.6) : une hausse de 10 points en 30 s (7 relevés)
        // fait agir sans attendre le seuil rouge, avant que le pic n'arrive.
        public const int ANTICIPATION_POINTS = 10;
        public const int ANTICIPATION_RELEVES = 7;

        // Tailles minimales pour qu'une action vaille la peine (retour de Cédric du 2026-11-07 :
        // le mode automatique proposait de fermer des services de 0,1 Go, sans effet sur la saturation).
        public const long TAILLE_MIN_FERMETURE_OCTETS = 500L * 1024 * 1024;
        public const long TAILLE_MIN_DEGONFLAGE_OCTETS = 200L * 1024 * 1024;
        public const long TAILLE_MIN_PRIORITE_OCTETS = 100L * 1024 * 1024;

        // Après une question refusée ou restée sans réponse, on attend avant d'en poser une autre :
        // enchaîner les demandes toutes les 5 s rendait le mode automatique invivable.
        public const int PAUSE_ENTRE_QUESTIONS_MIN = 5;
    }
}
