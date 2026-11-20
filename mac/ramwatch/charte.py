"""
Couleurs de la charte « Veilleur de nuit » (CHARTE_GRAPHIQUE.md § 2 et § 9), comme Charte.cs.

Les rôles gardent leur nom dans les deux thèmes, seule la valeur change. Les aplats
(vert, ambre, rouge des jauges et des boutons) ne changent pas ; un texte coloré passe
par sa variante « texte », lisible sur l'ivoire du thème clair.
"""

from .niveaux import ORANGE, ROUGE, VERT

THEME_AUTO, THEME_CLAIR, THEME_SOMBRE = "Automatique", "Clair", "Sombre"

# Aplats : identiques dans les deux thèmes.
VERT_VEILLEUR = 0x1D9E75
OR = 0xE8C468
VERT_CLAIR_APLAT = 0x5DCAA5  # survol du bouton principal (charte § 7)
AMBRE = 0xEF9F27
ROUGE_APLAT = 0xE24B4A
ENCRE_APLAT = 0x0F1524  # texte posé sur un aplat (bouton vert : jamais de blanc, contraste 3,4)

_SOMBRE = {
    "nuit950": 0x0F1524, "nuit900": 0x141B2D, "nuit800": 0x1C2540, "nuit700": 0x2A3556, "nuit600": 0x34416A,
    "texte": 0xEDEFF5, "texte_second": 0x9AA3B8, "texte_discret": 0x6B7590,
    "vert_texte": 0x5DCAA5, "or_texte": OR, "ambre_texte": AMBRE, "rouge_texte": 0xF09595,
}
_CLAIR = {
    "nuit950": 0xEDE6D6, "nuit900": 0xF6F1E6, "nuit800": 0xFFFDF8, "nuit700": 0xE3D9C5, "nuit600": 0xD2C6AE,
    "texte": 0x141B2D, "texte_second": 0x4F5A72, "texte_discret": 0x6B7590,
    "vert_texte": 0x0B6B4E, "or_texte": 0x785808, "ambre_texte": 0x8F4E00, "rouge_texte": 0xB42828,
}


def palette(clair: bool) -> dict[str, int]:
    return _CLAIR if clair else _SOMBRE


def aplat_niveau(niveau: int) -> int:
    """Couleur d'une jauge ou d'une pastille selon le niveau."""
    return {VERT: VERT_VEILLEUR, ORANGE: AMBRE, ROUGE: ROUGE_APLAT}[niveau]


def texte_niveau(niveau: int, clair: bool) -> int:
    """Couleur d'un texte qui dit le niveau (cause dans l'en-tête du panneau)."""
    p = palette(clair)
    return {VERT: p["vert_texte"], ORANGE: p["ambre_texte"], ROUGE: p["rouge_texte"]}[niveau]


def rgb(code: int) -> tuple[float, float, float]:
    """0xRRGGBB vers trois composantes de 0 à 1 (pour NSColor)."""
    return ((code >> 16) & 0xFF) / 255, ((code >> 8) & 0xFF) / 255, (code & 0xFF) / 255
