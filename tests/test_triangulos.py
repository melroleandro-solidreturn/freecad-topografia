# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes R6/R7: picking de triângulos (ray casting), máscara de exclusão,
prioridade de triângulos (isenção do filtro) e prioridade de pontos."""
from __future__ import annotations

import numpy as np

from freecad.topografia.gui.selecao import (
    ModoTriangulos,
    triangulo_sob_raio,
)

AMOSTRA = "levantamento_ptpt_v2.csv"


def _amostra(dados):
    return str(dados / AMOSTRA)


def _levantamento(doc, dados):
    from freecad.topografia.objetos.levantamento import importar

    lev, _ = importar(_amostra(dados), doc)
    return lev


def _tin(doc, lev, **kwargs):
    from freecad.topografia.objetos.tin import TIN

    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev]
    for campo, valor in kwargs.items():
        setattr(tin, campo, valor)
    doc.recompute()
    return tin


def _plano():
    """Quatro triângulos em torno de (0,0): índice 0 contém o centro."""
    vertices = np.array([
        [0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [10.0, 10.0, 0.0],
        [0.0, 10.0, 0.0], [20.0, 5.0, 0.0],
    ])
    triangulos = np.array([
        [0, 1, 2], [0, 2, 3], [1, 4, 2], [0, 3, 1],
    ])
    return vertices, triangulos


# -------------------------------------------------------------- picking
def test_triangulo_sob_raio_apanha_o_que_contem_o_ponto():
    vertices, triangulos = _plano()
    # raio vertical a passar por (2, 2): dentro do triângulo 0
    assert triangulo_sob_raio(
        vertices, triangulos, (2.0, 2.0, 100.0), (0.0, 0.0, -1.0)) == 0
    # (8, 8): triângulo 0 (0,1,2) contém? sim (metade superior direita)
    assert triangulo_sob_raio(
        vertices, triangulos, (8.0, 8.0, 100.0), (0.0, 0.0, -1.0)) == 0
    # (18, 5): triângulo 2 (1,4,2)
    assert triangulo_sob_raio(
        vertices, triangulos, (18.0, 5.0, 100.0), (0.0, 0.0, -1.0)) == 2


def test_triangulo_sob_raio_fora_e_vazio():
    vertices, triangulos = _plano()
    assert triangulo_sob_raio(
        vertices, triangulos, (50.0, 50.0, 100.0), (0.0, 0.0, -1.0)) is None
    assert triangulo_sob_raio(
        vertices, [], (0.0, 0.0, 1.0), (0.0, 0.0, -1.0)) is None


def test_triangulo_sob_raio_mais_proximo_da_camara_ganha():
    # dois planos sobrepostos em z=0 e z=10: ganha o de cima (menor t)
    vertices = np.array([
        [0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [10.0, 10.0, 0.0],
        [0.0, 0.0, 10.0], [10.0, 0.0, 10.0], [10.0, 10.0, 10.0],
    ])
    triangulos = np.array([[0, 1, 2], [3, 4, 5]])
    assert triangulo_sob_raio(
        vertices, triangulos, (5.0, 5.0, 100.0), (0.0, 0.0, -1.0)) == 1


def test_modo_triangulos_headless_inofensivo(doc, dados):
    lev = _levantamento(doc, dados)
    tin = _tin(doc, lev)
    modo = ModoTriangulos(tin)
    capturas = []
    modo.ao_capturar = lambda i, shift: capturas.append(i)
    assert modo.instalar() is False  # headless
    modo.clique((10, 10), False)     # sem vista: ignora
    modo.realcar([0])                # sem ViewObject/overlay real: não rebenta
    modo.fechar()


def test_modo_triangulos_vertices_locais(doc, dados):
    """Regressão do referencial: a malha é desenhada em LOCAIS (absolutas
    − origem do ModeloTIN) e os vértices do modo têm de acompanhar — em
    absolutos, o raio do clique nunca encontra a malha desenhada."""
    import pytest

    lev = _levantamento(doc, dados)
    tin = _tin(doc, lev)
    modo = ModoTriangulos(tin)
    modelo = tin.ModeloTIN
    origem = modelo["origem"]
    assert any(abs(float(o)) > 1e-9 for o in origem)  # origem não nula
    v0 = modelo["vertices"][0]
    assert modo.vertices[0][0] == pytest.approx(v0[0] - origem[0], abs=1e-9)
    assert modo.vertices[0][2] == pytest.approx(v0[2] - origem[2], abs=1e-9)


# ------------------------------------------------- máscara de exclusão
def test_apagar_triangulos_pela_mascara(doc, dados):
    from freecad.topografia.objetos.tin import _chave_triangulo

    lev = _levantamento(doc, dados)
    tin = _tin(doc, lev)
    modelo = tin.ModeloTIN
    antes = len(modelo["triangulos"])

    chave = _chave_triangulo(modelo["vertices"], modelo["triangulos"][0])
    tin.TriangulosExcluidos = [chave]
    doc.recompute()
    assert len(tin.ModeloTIN["triangulos"]) == antes - 1
    assert tin.Mesh.CountFacets == antes - 1
    # as curvas de nível são paramétricas sobre a Mesh: recomputam sozinhas


def test_mascara_sobrevive_a_recompute_inalterado(doc, dados):
    from freecad.topografia.objetos.tin import _chave_triangulo

    lev = _levantamento(doc, dados)
    tin = _tin(doc, lev)
    modelo = tin.ModeloTIN
    chaves = [
        _chave_triangulo(modelo["vertices"], modelo["triangulos"][i])
        for i in (0, 1, 2)
    ]
    tin.TriangulosExcluidos = chaves
    doc.recompute()
    n1 = len(tin.ModeloTIN["triangulos"])
    doc.recompute()  # recompute adicional sem mudanças: estável
    assert len(tin.ModeloTIN["triangulos"]) == n1


def test_exclusao_sem_correspondencia_avisada_mas_nao_estoura(doc, dados):
    lev = _levantamento(doc, dados)
    tin = _tin(doc, lev)
    antes = len(tin.ModeloTIN["triangulos"])
    tin.TriangulosExcluidos = [(99999.0, 99999.0, 99999.0)]
    doc.recompute()  # aviso na consola; a malha fica intacta
    assert len(tin.ModeloTIN["triangulos"]) == antes


# ------------------------------------------------- prioridade triângulos
def _triangulo_mais_comprido(tin):
    """(chave, comprimento_da_maior_aresta_2d) do triângulo mais comprido."""
    import numpy as np

    from freecad.topografia.objetos.tin import _chave_triangulo

    modelo = tin.ModeloTIN
    v = np.asarray(modelo["vertices"], dtype=float)
    melhor, dmax = None, 0.0
    for tid, t in enumerate(modelo["triangulos"]):
        for u, w in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            d = float(np.hypot(*(v[u][:2] - v[w][:2])))
            if d > dmax:
                dmax, melhor = d, tid
    chave = _chave_triangulo(v, modelo["triangulos"][melhor])
    return chave, dmax


def test_prioridade_triangulo_isenta_do_filtro_aresta_maxima(doc, dados):
    lev = _levantamento(doc, dados)
    tin = _tin(doc, lev)  # sem filtro: malha completa
    chave, dmax = _triangulo_mais_comprido(tin)
    n_base = len(tin.ModeloTIN["triangulos"])

    # limite logo abaixo da maior aresta: o triângulo alvo sai da malha
    tin.ArestaMaxima = dmax * 0.99
    doc.recompute()
    assert len(tin.ModeloTIN["triangulos"]) < n_base

    # o mesmo triângulo, agora prioritário, volta à malha
    tin.PrioridadeTriangulos = {chave: 1}
    doc.recompute()
    assert len(tin.ModeloTIN["triangulos"]) == n_base


def test_prioridade_zero_remove_isencao(doc, dados):
    lev = _levantamento(doc, dados)
    tin = _tin(doc, lev)
    chave, dmax = _triangulo_mais_comprido(tin)
    n_base = len(tin.ModeloTIN["triangulos"])

    tin.ArestaMaxima = dmax * 0.99
    tin.PrioridadeTriangulos = {chave: 2}
    doc.recompute()
    assert len(tin.ModeloTIN["triangulos"]) == n_base  # isento: fica

    tin.PrioridadeTriangulos = {}
    doc.recompute()
    assert len(tin.ModeloTIN["triangulos"]) == n_base - 1  # sem isenção


# ------------------------------------------------- prioridade pontos R7
def test_definir_prioridade_dos_pontos_do_model(doc, dados):
    from freecad.topografia.objetos.levantamento import definir_prioridade

    lev = _levantamento(doc, dados)
    chaves = list(lev.Model.keys())[:2]
    assert definir_prioridade(lev, chaves, 7) == 2
    assert lev.Model[chaves[0]]["Prioridade"] == 7
    assert lev.Model[chaves[1]]["Prioridade"] == 7
    assert definir_prioridade(lev, ["inexistente"], 5) == 0
    definir_prioridade(lev, chaves, 0)
    assert lev.Model[chaves[0]]["Prioridade"] == 0


def test_tin_le_a_prioridade_do_model_no_filtro(doc, dados):
    from freecad.topografia.objetos.levantamento import definir_prioridade

    lev = _levantamento(doc, dados)
    chaves = list(lev.Model.keys())
    # aresta agressiva: sem prioridades perde triângulos junto de pontos
    # isolados; com prioridade 5 num ponto isolado, os incidentes ficam
    lev_sem = _tin(doc, lev, ArestaMaxima=6.0)
    n_sem = len(lev_sem.ModeloTIN["triangulos"])
    doc.removeObject(lev_sem.Name)

    definir_prioridade(lev, [chaves[-1]], 5)
    lev_com = _tin(doc, lev, ArestaMaxima=6.0)
    n_com = len(lev_com.ModeloTIN["triangulos"])
    assert n_com >= n_sem  # isenção activa: nunca remove mais


# ------------------------------------------------------ painel R6/R7
def test_painel_triangulos_headless_apagar_e_prioridade(qapp, doc, dados):
    from freecad.topografia.gui.painel_selecao import PainelSelecao
    from freecad.topografia.objetos.tin import _chave_triangulo

    lev = _levantamento(doc, dados)
    tin = _tin(doc, lev)
    antes = len(tin.ModeloTIN["triangulos"])

    painel = PainelSelecao(doc)
    tab = painel.tab_triangulos
    assert tab.combo_tin.count() == 1
    assert tab.modo is None  # headless

    tab.ao_capturar(0, False)
    tab.ao_capturar(1, False)
    tab.ao_capturar(1, True)  # shift: alterna -> remove
    assert tab.capturados == [0]

    tab.apagar()
    assert len(tin.ModeloTIN["triangulos"]) == antes - 1
    assert tab.capturados == []

    tab.ao_capturar(0, False)
    tab.campo_prioridade.setValue(4)
    tab.aplicar_prioridade()
    assert len(tin.PrioridadeTriangulos) == 1
    painel.accept()


def test_painel_pontos_definir_prioridade(qapp, doc, dados):
    from freecad.topografia.gui.painel_selecao import PainelSelecao

    lev = _levantamento(doc, dados)
    chaves = list(lev.Model.keys())[:2]
    painel = PainelSelecao(doc)
    tab = painel.tab_pontos
    for c in chaves:
        tab.alternar(c)
    tab.campo_prioridade.setValue(5)
    tab.aplicar_prioridade()
    assert lev.Model[chaves[0]]["Prioridade"] == 5
    painel.accept()
