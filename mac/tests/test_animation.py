"""Tests des animations du hibou (animation_hibou.py), mêmes cas que windows/tests/TestsAnimation.cs."""

import random

from ramwatch.animation_hibou import AnimationHibou


def _derouler(a, temps, secondes, endormi=False, reduire=False):
    """Avance l'horloge par images de 33 ms et renvoie la plus forte fermeture vue."""
    maximum, t = 0.0, 0.0
    while t < secondes:
        temps.avancer_secondes(0.033)
        a.avancer(endormi, reduire)
        maximum = max(maximum, a.clignement)
        t += 0.033
    return maximum


def test_le_hibou_cligne_entre_4_et_9_secondes_puis_rouvre_les_yeux(temps):
    a = AnimationHibou(random.Random(7))
    a.avancer(False, False)
    assert _derouler(a, temps, 3.9) == 0, "pas avant 4 s"
    assert _derouler(a, temps, 5.2) > 0.8, "un clignement avant 9 s, yeux presque fermés au milieu"
    temps.avancer_secondes(0.6)
    assert a.clignement == 0, "rouverts après le clignement"


def test_endormi_ou_animations_reduites_il_ne_cligne_pas(temps):
    a = AnimationHibou(random.Random(7))
    assert _derouler(a, temps, 30, endormi=True) == 0
    assert _derouler(a, temps, 30, reduire=True) == 0


def test_le_sursaut_ne_vient_qu_au_passage_au_rouge(temps):
    a = AnimationHibou(random.Random(7))
    a.suivre(2, False)
    temps.avancer_secondes(0.02)
    assert a.sursaut == 0, "ouverture en plein rouge : pas de sursaut"
    a.suivre(1, False)
    a.suivre(2, False)
    temps.avancer_secondes(0.02)
    assert abs(a.sursaut) > 0.5, "passage orange → rouge : il sursaute"
    temps.avancer_secondes(0.6)
    assert a.sursaut == 0, "une demi-seconde, puis immobile"
    a.suivre(2, False)
    temps.avancer_secondes(0.02)
    assert a.sursaut == 0, "toujours rouge : pas de second sursaut"
    a.suivre(1, True)
    a.suivre(2, True)
    temps.avancer_secondes(0.02)
    assert a.sursaut == 0, "animations réduites"
