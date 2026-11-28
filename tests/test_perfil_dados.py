# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes do modelo de dados de apresentação do perfil (Fase 1):
segmentos Δs/Δz/i%/1:n/L, formatadores e pontos notáveis."""
from __future__ import annotations

import math

import pytest

from freecad.topografia.perfil_dados import (
    formato_comprimento,
    formato_declive,
    formato_estacao,
    formato_razao,
    pontos_notaveis,
    segmentos_do_perfil,
)


def P(estacao, z, x=0.0, y=0.0):
    return {"estacao": estacao, "x": x, "y": y, "z": z}


# ------------------------------------------------------- caso de referência
def test_caso_referencia_A_B():
    """A→B com Δs = 50 m e Δz = −1.25 m → −2.50% e 1:40 (critério de
    aceitação da especificação)."""
    segs = segmentos_do_perfil([P(0.0, 100.0), P(50.0, 98.75)])
    assert len(segs) == 1
    seg = segs[0]
    assert seg["ds"] == pytest.approx(50.0)
    assert seg["dz"] == pytest.approx(-1.25)
    assert seg["i_pct"] == pytest.approx(-2.5)
    assert formato_declive(seg["i_pct"]) == "-2.50%"
    assert formato_razao(seg["i_pct"]) == "1:40"
    assert seg["comprimento"] == pytest.approx(math.hypot(50.0, 1.25))
    assert seg["valido"] is True
    assert seg["rotular"] is True        # 50 m >= 20 m


# ------------------------------------------------------------- formatadores
def test_declive_positivo_e_zero():
    assert formato_declive(2.5) == "+2.50%"
    assert formato_declive(0.0) == "0.00%"
    assert formato_declive(-0.0) == "0.00%"


def test_menos_zero_e_horizontal():
    assert formato_declive(-0.004) == "0.00%"      # nunca "-0.00%"
    assert formato_razao(-0.004) is None           # horizontal: sem razão
    assert formato_razao(0.0) is None
    assert formato_declive(None) is None
    assert formato_razao(None) is None


def test_razao_inteira_nao_inteira_e_limite_100():
    assert formato_razao(2.5) == "1:40"            # 100/2.5 = 40 exacto
    assert formato_razao(-1.1) == "1:90.9"         # 90.909… → 1 decimal
    assert formato_razao(-150.0) is None           # |i| >= 100: só a percentagem
    assert formato_declive(-150.0) == "-150.00%"


def test_formato_estacao_pk():
    assert formato_estacao(0.0) == "PK 0+000"
    assert formato_estacao(50.0) == "PK 0+050"
    assert formato_estacao(1234.0) == "PK 1+234"
    assert formato_estacao(50.4) == "PK 0+050"     # arredonda ao metro
    assert formato_estacao(50.0, prefixo="") == "0+050"


def test_formato_comprimento():
    assert formato_comprimento(50.0) == "50 m"
    assert formato_comprimento(12.34) == "12 m"    # >= 10 m: inteiro
    assert formato_comprimento(7.26) == "7.3 m"    # < 10 m: 1 decimal
    assert formato_comprimento(9.96) == "10.0 m"
    assert formato_comprimento(None) == "—"


# ---------------------------------------------------------------- segmentos
def test_ds0_fundido():
    pontos = [P(0.0, 100.0), P(10.0, 99.0), P(10.0, 99.0), P(20.0, 100.0)]
    segs = segmentos_do_perfil(pontos)
    assert len(segs) == 2                   # o par duplicado não gera segmento
    assert segs[0]["ds"] == pytest.approx(10.0)
    assert segs[1]["ds"] == pytest.approx(10.0)


def test_falhas_invalidam_segmentos():
    pontos = [P(0.0, 100.0), P(10.0, None), P(20.0, 101.0)]
    segs = segmentos_do_perfil(pontos)
    assert len(segs) == 2
    assert all(not s["valido"] for s in segs)       # os dois pares tocam a falha
    assert all(s["dz"] is None and s["i_pct"] is None
               and s["comprimento"] is None for s in segs)
    assert segs[0]["ds"] == pytest.approx(10.0)     # a distância mantém-se


def test_um_ponto_e_vazio():
    assert segmentos_do_perfil([]) == []
    assert segmentos_do_perfil([P(0.0, 100.0)]) == []
    assert segmentos_do_perfil(None) == []


def test_minimo_rotulo():
    pontos = [P(0.0, 100.0), P(15.0, 100.0), P(35.0, 100.0)]
    segs = segmentos_do_perfil(pontos, minimo_rotulo=20.0)
    assert segs[0]["rotular"] is False             # 15 m < 20 m
    assert segs[1]["rotular"] is True              # 20 m >= 20 m


def test_segmento_plano_tem_zero_e_comprimento_igual_ds():
    segs = segmentos_do_perfil([P(0.0, 100.0), P(30.0, 100.0)])
    assert segs[0]["dz"] == 0.0
    assert segs[0]["i_pct"] == 0.0
    assert segs[0]["razao"] is None
    assert segs[0]["comprimento"] == pytest.approx(30.0)


# ---------------------------------------------------------- pontos notáveis
def test_notaveis_extremos_alternancia():
    """100 → 99 → 100.5 → 100 → 101: fundos em 10/30 e cume em 20."""
    pontos = [P(0.0, 100.0), P(10.0, 99.0), P(20.0, 100.5),
              P(30.0, 100.0), P(40.0, 101.0)]
    ancoras = pontos_notaveis(pontos)
    estacoes = [a["estacao"] for a in ancoras]
    assert estacoes == [0.0, 10.0, 20.0, 30.0, 40.0]   # 3 extremos locais
    assert [a["motivo"] for a in ancoras] == [
        "inicio", "extremo", "extremo", "extremo", "fim"]
    assert [a["lado"] for a in ancoras] == [
        "cima", "baixo", "cima", "baixo", "cima"]      # alternado
    assert ancoras[1]["z"] == 99.0 and ancoras[2]["z"] == 100.5


def test_notaveis_espacamento_e_tecto():
    pontos = [P(0.0, 100.0), P(10.0, 99.0), P(20.0, 100.5),
              P(30.0, 100.0), P(40.0, 101.0)]
    # espaçamento 25 m: guardam 0, 30 e o fim obrigatório 40
    ancoras = pontos_notaveis(pontos, espacamento_minimo=25.0)
    assert [a["estacao"] for a in ancoras] == [0.0, 30.0, 40.0]
    # tecto 3: início + fim + apenas o extremo mais proeminente (99.0)
    ancoras = pontos_notaveis(pontos, maximo=3)
    assert [a["estacao"] for a in ancoras] == [0.0, 10.0, 40.0]


def test_notaveis_sem_cotas_e_um_ponto():
    assert pontos_notaveis([P(0.0, None), P(10.0, None)]) == []
    unico = pontos_notaveis([P(5.0, 100.0)])
    assert len(unico) == 1
    assert unico[0]["motivo"] == "inicio"
