# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes do motor de perfis (R8): arco de 3 pontos, estações, índice
espacial e amostragem do terreno ao longo do traçado."""
from __future__ import annotations

import math
import random

import numpy as np
import pytest

from freecad.topografia.perfis import (
    amostra_perfil,
    arco_de_tres_pontos,
    avalia,
    comprimento_total,
    estacoes,
    indice_espacial,
    interp_z_indice,
    limites,
    segmentos,
)
from freecad.topografia.terraplenagem import interp_z
from freecad.topografia.triangulacao import triangula


# ------------------------------------------------------------------ arcos
def test_arco_extremos_e_ponto_medio():
    arco = arco_de_tres_pontos((-10.0, 0.0), (0.0, 10.0), (10.0, 0.0))
    assert arco is not None
    assert arco["centro"] == pytest.approx((0.0, 0.0), abs=1e-9)
    assert arco["raio"] == pytest.approx(10.0)
    assert arco["comprimento"] == pytest.approx(10.0 * math.pi)
    segs = [("arco", arco, (-10, 0), (10, 0), 0.0, arco["comprimento"])]
    assert avalia(segs, 0.0) == pytest.approx((-10.0, 0.0), abs=1e-9)
    assert avalia(segs, arco["comprimento"]) == pytest.approx(
        (10.0, 0.0), abs=1e-9)
    meio = avalia(segs, arco["comprimento"] / 2.0)
    assert meio == pytest.approx((0.0, 10.0), abs=1e-9)  # passa por m


def test_arco_no_sentido_dos_ponteiros():
    """O mesmo diâmetro com m abaixo: a varredura correcta é a CCW
    (ângulo crescente π→3π/2→2π, passa pelo fundo)."""
    arco = arco_de_tres_pontos((-10.0, 0.0), (0.0, -10.0), (10.0, 0.0))
    assert arco["delta"] > 0  # varre CCW pelo m inferior
    segs = [("arco", arco, (-10, 0), (10, 0), 0.0, arco["comprimento"])]
    assert avalia(segs, arco["comprimento"] / 2.0) == pytest.approx(
        (0.0, -10.0), abs=1e-9)


def test_arco_colinear_deg_rad_para_none():
    assert arco_de_tres_pontos((-10.0, 0.0), (0.0, 0.0), (10.0, 0.0)) is None
    assert arco_de_tres_pontos((1.0, 1.0), (1.0, 1.0), (2.0, 2.0)) is None


def test_arco_igual_ao_part_arc_do_freecad():
    """Cross-check: o nosso arco é o mesmo que a Polilinha desenha
    (``Part.Arc(a, m, b)``) — amostragem densa nos dois."""
    import FreeCAD
    import Part

    a, m, b = (3.0, 1.0), (4.0, 4.0), (7.0, 2.0)
    arco = arco_de_tres_pontos(a, m, b)
    edge = Part.Arc(FreeCAD.Vector(*a, 0.0), FreeCAD.Vector(*m, 0.0),
                    FreeCAD.Vector(*b, 0.0)).toShape()
    esperado = edge.discretize(Number=41)
    segs = [("arco", arco, a, b, 0.0, arco["comprimento"])]
    for i, ponto in enumerate(esperado):
        s = arco["comprimento"] * i / (len(esperado) - 1)
        x, y = avalia(segs, s)
        assert (x, y) == pytest.approx((ponto.x, ponto.y), abs=1e-6)


# -------------------------------------------------------------- estações
def test_estacoes_incluem_o_fim():
    assert estacoes(95.3, 10.0) == [0.0, 10.0, 20.0, 30.0, 40.0, 50.0,
                                    60.0, 70.0, 80.0, 90.0, 95.3]


def test_estacoes_curto_e_exacto():
    assert estacoes(5.0, 10.0) == [0.0, 5.0]
    assert estacoes(20.0, 10.0) == [0.0, 10.0, 20.0]
    assert estacoes(0.0, 10.0) == [0.0]
    assert estacoes(0.25, 0.01) == [0.0, 0.1, 0.2, 0.25]  # clamp do mínimo


# ------------------------------------------------------------- segmentos
def test_segmentos_fechada_acrescenta_o_fecho():
    """O ``resolve_vertices`` NÃO traz o fecho nos conectores — é o
    ``segmentos`` que o acrescenta (ver ``_edges_locais``)."""
    pontos = [(-40.0, 0.0), (40.0, 0.0), (0.0, 30.0)]
    conectores = [("linha", 0, 1), ("linha", 1, 2)]
    aberta = segmentos(pontos, conectores, fechada=False)
    fechada = segmentos(pontos, conectores, fechada=True)
    assert comprimento_total(aberta) == pytest.approx(130.0)
    assert comprimento_total(fechada) == pytest.approx(180.0)  # +50 fecho
    assert avalia(fechada, 130.0) == pytest.approx((0.0, 30.0))
    assert avalia(fechada, 180.0) == pytest.approx((-40.0, 0.0))


def test_segmentos_arco_degradado_em_linha():
    """Arco colinear nos conectores (segurança extra ao resolve)."""
    pontos = [(0.0, 0.0), (5.0, 5.0), (10.0, 10.0)]
    segs = segmentos(pontos, [("arco", 0, 1, 2)])
    assert len(segs) == 1 and segs[0][0] == "linha"
    assert comprimento_total(segs) == pytest.approx(math.hypot(10, 10))


# ------------------------------------------------- índice ≡ interp_z (bf)
def _plano_inclinado() -> dict:
    xs = np.linspace(-50, 50, 11)
    ys = np.linspace(-50, 50, 11)
    res = triangula([(x, y, 0.1 * y) for x in xs for y in ys])
    return {"vertices": res["vertices"], "triangulos": res["triangulos"]}


def test_interp_z_indice_igual_ao_brute_force():
    modelo = _plano_inclinado()
    indice = indice_espacial(modelo)
    rng = random.Random(2026)
    for _ in range(200):
        x = rng.uniform(-70.0, 70.0)      # dentro e fora do domínio
        y = rng.uniform(-70.0, 70.0)
        esperado = interp_z(modelo, x, y)
        obtido = interp_z_indice(indice, x, y)
        if esperado is None:
            assert obtido is None
        else:
            assert obtido == pytest.approx(esperado, abs=1e-12)


# ------------------------------------------------------------- amostragem
def test_amostra_perfil_plano_inclinado_reto():
    modelo = _plano_inclinado()
    pontos = [(-40.0, -40.0), (40.0, 40.0)]
    resultado = amostra_perfil(modelo, pontos, [("linha", 0, 1)], 5.0)
    assert resultado["falhas"] == 0
    assert resultado["comprimento"] == pytest.approx(math.hypot(80, 80))
    for p in resultado["pontos"]:
        assert p["z"] == pytest.approx(0.1 * p["y"], abs=1e-9)
    ests = [p["estacao"] for p in resultado["pontos"]]
    assert ests == sorted(ests) and ests[0] == 0.0


def test_amostra_perfil_com_arco():
    modelo = _plano_inclinado()
    pontos = [(-40.0, 0.0), (0.0, 40.0), (40.0, 0.0)]
    resultado = amostra_perfil(modelo, pontos, [("arco", 0, 1, 2)], 5.0)
    assert resultado["falhas"] == 0
    for p in resultado["pontos"]:
        assert p["z"] == pytest.approx(0.1 * p["y"], abs=1e-9)


def test_amostra_perfil_conta_falhas_fora_do_dominio():
    modelo = _plano_inclinado()          # domínio [-50, 50]²
    resultado = amostra_perfil(modelo, [(0.0, 0.0), (100.0, 0.0)],
                               [("linha", 0, 1)], 10.0)
    dentro = [p for p in resultado["pontos"] if p["x"] < 49.0]
    fora = [p for p in resultado["pontos"] if p["x"] > 51.0]
    assert all(p["z"] is not None for p in dentro)
    assert all(p["z"] is None for p in fora)
    assert resultado["falhas"] == len(fora)


def test_limites_da_amostra():
    amostra = [
        {"estacao": 0.0, "x": 0.0, "y": 0.0, "z": 1.0},
        {"estacao": 5.0, "x": 5.0, "y": 0.0, "z": None},   # falha
        {"estacao": 10.0, "x": 10.0, "y": 0.0, "z": 3.0},
    ]
    assert limites(amostra) == (0.0, 10.0, 1.0, 3.0)
    assert limites([{"estacao": 0.0, "x": 0.0, "y": 0.0, "z": None}]) is None
