# RamWatch pour Mac

Veilleur de mémoire dans la barre des menus. Sur Mac, RamWatch prévient et ferme : macOS ne permet ni de vider la mémoire d'une autre appli, ni de baisser sa priorité. Règles et choix : `CADRAGE.md` (ici) et `../CAHIER_DES_CHARGES.md`.

## Installer (Mac à puce Apple, macOS 12 ou plus)

1. Ouvrez `RamWatch-macOS.dmg` et glissez RamWatch dans Applications.
2. RamWatch n'est pas signé par Apple. Au premier lancement, faites un clic droit sur l'appli dans Applications, puis Ouvrir, et confirmez.
3. Si macOS dit que l'appli est « endommagée », c'est la quarantaine du téléchargement. Dans le Terminal :

```bash
xattr -cr /Applications/RamWatch.app
```

Lancée depuis Applications, RamWatch s'ouvre ensuite à chaque connexion (désactivable dans son menu, « Ouvrir à la connexion »).

## Utiliser

- **L'anneau** dans la barre des menus prend la couleur du niveau : vert, ambre (le Mac ralentit), rouge (pression critique). Il se remplit selon la pression mémoire.
- **Clic** : le panneau. Pression en pourcentage, mémoire libre, swap, et les trois plus grosses applis. La croix demande à l'appli de quitter (comme Cmd+Q) ; si elle ne part pas dans les 10 s, souvent parce qu'elle demande d'enregistrer, le bouton Forcer apparaît.
- **Clic droit sur une appli du panneau** : « Ne jamais fermer » ou « Fermer sans demander » (listes communes avec Windows, qui serviront au mode automatique).
- **Clic droit ou Ctrl+clic sur l'anneau** : le menu (les mêmes informations, les listes, le journal, À propos, Quitter).

## Fichiers

- `~/Library/Application Support/RamWatch/` : `reglages.json`, `journal.txt`, `historique.csv`, aux mêmes formats que sous Windows.
- `~/Library/LaunchAgents/fr.icareetdedale.ramwatch.plist` : l'ouverture à la connexion.
- `~/Library/Logs/RamWatch/ramwatch.log` : erreurs techniques, à joindre à un signalement.

## Développer

```bash
cd mac
python -m pip install -r requirements-dev.txt
python -m pytest
python -m ramwatch            # lance l'appli sans la construire
python -m ramwatch --verifier # un relevé réel, affiché, puis sortie
bash construire.sh            # dist/RamWatch.app et dist/RamWatch-macOS.dmg
```

Les tests des règles tournent aussi sous Windows ; ceux du système et du dessin seulement sous macOS (la CI enregistre les captures du panneau dans ses artefacts).
