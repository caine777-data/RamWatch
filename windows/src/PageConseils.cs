// Page Conseils de la grande fenêtre (0.9.0, étape 3 ; cahier § 5.8) : seulement ce qui est vrai
// sur ce PC (RAM à ajouter, fichier d'échange, nettoyeur de mémoire, appli lourde au démarrage, WSL).
// RamWatch explique, ne modifie rien. Le nombre de conseils s'affiche en pastille dans le menu.

using System;
using System.Collections.Generic;
using System.Drawing;

namespace RamWatch
{
    internal sealed class PageConseils : PageDessinee
    {
        private const int MARGE = 24, ECART = 12;
        private const int RECALCUL_S = 60;              // l'historique gagne une mesure par minute

        private readonly Func<List<GroupeProcessus>> _groupes;
        private readonly Func<EtatMemoire> _etat;
        private List<Conseil> _conseils = new List<Conseil>();
        private DateTime _recalcul = DateTime.MinValue;

        public PageConseils(Func<List<GroupeProcessus>> groupes, Func<EtatMemoire> etat)
        {
            _groupes = groupes;
            _etat = etat;
        }

        /// <summary>Nombre de conseils en ce moment, pour la pastille du menu.</summary>
        public int Nombre { get { return _conseils.Count; } }

        public override bool Actualiser()
        {
            if (DateTime.Now < _recalcul || _etat() == null) return false;
            _recalcul = DateTime.Now.AddSeconds(RECALCUL_S);
            List<PointHistorique> semaine;
            List<GainHistorique> gains;
            Historique.Lire(DateTime.Now.AddDays(-7), out semaine, out gains);
            _conseils = Conseils.Calculer(_groupes() ?? new List<GroupeProcessus>(), semaine, _etat());
            return false;
        }

        protected override void DessinerPage(Graphics g, RectangleF zone)
        {
            float x = zone.X + S(MARGE), largeur = zone.Width - 2 * S(MARGE);
            float apresTitre = TitrePage(g, "Conseils", x, zone.Y + S(20));
            using (Font police = new Font(Charte.POLICE, 9.5f))
                Texte(g, "Seulement ce qui est vrai sur ce PC. RamWatch explique, il ne modifie rien.", police,
                    Charte.TexteSecond, apresTitre, zone.Y + S(27));

            RectangleF visible = new RectangleF(x, zone.Y + S(64), largeur, zone.Bottom - S(MARGE) - zone.Y - S(64));
            if (_conseils.Count == 0)
            {
                HibouVide(g, visible.X + visible.Width / 2, visible.Y + visible.Height / 2 - S(90),
                    "Rien à signaler : les réglages de ce PC sont bons pour la mémoire.");
                return;
            }

            float y = DebutDefilement(g, visible);
            using (Font titre = new Font(Charte.POLICE_GRASSE, 10.5f))
            using (Font police = new Font(Charte.POLICE, 10f))
                foreach (Conseil c in _conseils)
                {
                    float largeurTexte = largeur - S(32 + 12);
                    float hauteur = S(44) + HauteurParagraphe(g, c.Texte, police, largeurTexte) + S(16);
                    RectangleF carte = new RectangleF(x, y, largeur - S(12), hauteur);
                    Carte(g, carte, null);
                    // Repère de l'ampoule, comme dans le menu : on reconnaît la rubrique.
                    using (Font icone = new Font(Glyphes.NomPolice(), 11f))
                        Texte(g, "", icone, Charte.TexteSecond, carte.X + S(16), carte.Y + S(16));
                    Texte(g, c.Titre, titre, Charte.Texte, carte.X + S(42), carte.Y + S(14));
                    Paragraphe(g, c.Texte, police, Charte.TexteSecond,
                        new RectangleF(carte.X + S(16), carte.Y + S(44), largeurTexte, hauteur - S(44)));
                    y += hauteur + S(ECART);
                }
            FinDefilement(g, y - S(ECART));
        }
    }
}
