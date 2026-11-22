// « Ce n'est pas la mémoire » (cahier § 5.12) : quand le PC rame alors que la mémoire va bien,
// RamWatch dit ce qui sature à la place (disque, processeur bridé ou saturé, carte graphique pleine)
// au lieu de fermer des applis pour rien. Logique pure, sans compteur ni fenêtre : testable.
// Les relevés eux-mêmes sont dans SondesSysteme.cs.
//
// Garde-fou : quand la mémoire est en alerte, un disque saturé en est presque toujours la
// conséquence (Windows écrit sur le disque ce qui ne tient plus en mémoire). La cause n'est donc
// annoncée que mémoire au vert ; elle est notée dans l'historique dans tous les cas.

using System;
using System.Collections.Generic;
using System.Linq;

namespace RamWatch
{
    /// <summary>Un relevé (toutes les 5 s). -1 : grandeur inconnue (compteur absent sur ce PC).</summary>
    internal sealed class MesureInstant
    {
        public int Disque = -1;             // % d'occupation du disque le plus occupé
        public string AppliDisque = "";
        public int Limite = -1;             // % de la vitesse permise au processeur (100 : pas de bridage)
        public bool SurBatterie;
        public int Processeur = -1;         // % de tous les cœurs
        public string AppliProcesseur = "";
        public int Carte = -1;              // % de la mémoire de la carte graphique occupée
        public long DebordementOctets;      // mémoire ordinaire prise par la carte quand la sienne est pleine
        public string AppliCarte = "";
    }

    /// <summary>Ce qu'une minute d'historique retient du diagnostic.</summary>
    internal sealed class MinuteDiagnostic
    {
        public int Disque = -1, Limite = -1, Carte = -1;   // moyennes (carte : maximum)
        public string Cause = "", Appli = "";
    }

    internal static class Diagnostic
    {
        public const int SEUIL_DISQUE = 90;           // % d'occupation
        public const int SEUIL_LIMITE = 80;           // sous ce % de sa vitesse, le processeur est bridé
        public const int SEUIL_PROCESSEUR = 90;       // % de tous les cœurs
        public const int SEUIL_CARTE = 95;            // % de la mémoire de la carte graphique
        public const long DEBORDEMENT_MIN = 1024L * 1024 * 1024; // en dessous, Windows en met toujours un peu
        public static readonly TimeSpan DUREE_MIN = TimeSpan.FromMinutes(2); // un à-coup plus court ne se raconte pas

        public const string DISQUE = "disque", BRIDE_SECTEUR = "bridé-secteur", BRIDE_BATTERIE = "bridé-batterie",
            PROCESSEUR = "processeur", CARTE = "carte";

        /// <summary>Ce qui sature à ce relevé, ou "" : la carte d'abord (un débordement ralentit tout
        /// d'un facteur dix), puis le disque, le bridage et le processeur.</summary>
        public static string Cause(MesureInstant m)
        {
            if (m.Carte >= SEUIL_CARTE && m.DebordementOctets >= DEBORDEMENT_MIN) return CARTE;
            if (m.Disque >= SEUIL_DISQUE) return DISQUE;
            if (m.Limite >= 0 && m.Limite < SEUIL_LIMITE) return m.SurBatterie ? BRIDE_BATTERIE : BRIDE_SECTEUR;
            if (m.Processeur >= SEUIL_PROCESSEUR) return PROCESSEUR;
            return "";
        }

        /// <summary>L'appli en cause pour cette cause, ou "" (un bridage n'a pas d'appli).</summary>
        public static string Appli(string cause, MesureInstant m)
        {
            switch (cause)
            {
                case DISQUE: return m.AppliDisque ?? "";
                case PROCESSEUR: return m.AppliProcesseur ?? "";
                case CARTE: return m.AppliCarte ?? "";
                default: return "";
            }
        }

        /// <summary>Version courte pour l'Accueil, qui n'a qu'une ligne : « disque saturé (svchost) ».</summary>
        public static string Bref(string cause, string appli)
        {
            string par = string.IsNullOrEmpty(appli) ? "" : " (" + appli + ")";
            switch (cause)
            {
                case DISQUE: return "disque saturé" + par;
                case PROCESSEUR: return "processeur saturé" + par;
                case BRIDE_SECTEUR: return "processeur bridé, sans doute la chaleur";
                case BRIDE_BATTERIE: return "processeur bridé, économie d'énergie";
                case CARTE: return "carte graphique pleine" + par;
                default: return "";
            }
        }

        /// <summary>« le disque était saturé, surtout par svchost » (passé, récits) ou « est saturé » (présent).</summary>
        public static string Phrase(string cause, string appli, bool present)
        {
            string etre = present ? "est" : "était";
            string par = string.IsNullOrEmpty(appli) ? "" : ", surtout par " + appli;
            switch (cause)
            {
                case DISQUE: return "le disque " + etre + " saturé" + par;
                case PROCESSEUR: return "le processeur " + etre + " saturé" + par;
                case BRIDE_SECTEUR: return "le processeur " + etre + " bridé, sans doute par la chaleur";
                case BRIDE_BATTERIE: return "le processeur " + etre + " bridé, sans doute par l'économie d'énergie sur batterie";
                case CARTE:
                    return "la carte graphique " + etre + " pleine et " + (present ? "déborde" : "débordait") + " sur la mémoire ordinaire"
                        + (string.IsNullOrEmpty(appli) ? "" : ", surtout à cause de " + appli);
                default: return "";
            }
        }
    }

    /// <summary>Suit les relevés : cause en cours (pour l'Accueil) et résumé de chaque minute (pour l'historique).</summary>
    internal sealed class SuiviCauses
    {
        private string _cause = "";
        private string _appli = "";
        private DateTime _depuis = DateTime.MinValue;
        private int _niveauMemoire;
        private readonly List<MesureInstant> _minute = new List<MesureInstant>();

        /// <summary>À chaque relevé. niveauMemoire : 0 vert, 1 orange, 2 rouge.</summary>
        public void Enregistrer(MesureInstant m, int niveauMemoire)
        {
            _minute.Add(m);
            _niveauMemoire = niveauMemoire;
            string cause = Diagnostic.Cause(m);
            if (cause != _cause) { _cause = cause; _depuis = Horloge.Maintenant(); }
            if (cause.Length > 0) _appli = Diagnostic.Appli(cause, m);
        }

        /// <summary>La phrase de l'Accueil (« Ce n'est pas la mémoire : … ») si une cause dure depuis
        /// au moins 2 min mémoire au vert ; sinon null.</summary>
        public string AnnonceEnCours
        {
            get
            {
                if (_cause.Length == 0 || _niveauMemoire > 0 || Horloge.Maintenant() - _depuis < Diagnostic.DUREE_MIN) return null;
                return "Ce n'est pas la mémoire : " + Diagnostic.Bref(_cause, _appli) + ".";
            }
        }

        /// <summary>Résume les relevés depuis l'appel précédent (une fois par minute) puis repart à zéro.
        /// La cause de la minute est celle d'au moins la moitié des relevés : un pic de 5 s n'en fait pas une.</summary>
        public MinuteDiagnostic ResumerMinute()
        {
            MinuteDiagnostic r = new MinuteDiagnostic();
            if (_minute.Count == 0) return r;
            r.Disque = Moyenne(_minute.Select(m => m.Disque));
            r.Limite = Moyenne(_minute.Select(m => m.Limite));
            r.Carte = _minute.Max(m => m.Carte);
            var majoritaire = _minute.Select(m => Diagnostic.Cause(m)).Where(c => c.Length > 0)
                .GroupBy(c => c).OrderByDescending(g => g.Count()).FirstOrDefault();
            if (majoritaire != null && majoritaire.Count() * 2 >= _minute.Count)
            {
                r.Cause = majoritaire.Key;
                r.Appli = _minute.Where(m => Diagnostic.Cause(m) == r.Cause).Select(m => Diagnostic.Appli(r.Cause, m))
                    .Where(a => a.Length > 0).GroupBy(a => a).OrderByDescending(g => g.Count()).Select(g => g.Key).FirstOrDefault() ?? "";
            }
            _minute.Clear();
            return r;
        }

        // Moyenne des valeurs connues (≥ 0) ; -1 si aucune ne l'est.
        private static int Moyenne(IEnumerable<int> valeurs)
        {
            List<int> connues = valeurs.Where(v => v >= 0).ToList();
            return connues.Count == 0 ? -1 : (int)Math.Round(connues.Average());
        }
    }
}
