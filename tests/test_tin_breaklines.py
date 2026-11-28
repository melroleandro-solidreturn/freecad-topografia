# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes R5: TIN alimentada por breaklines desenhadas + não regressão do
fluxo por códigos (snapshots da amostra) e da construção da malha em massa."""
from __future__ import annotations

import pytest

AMOSTRA = "levantamento_ptpt_v2.csv"

# Valores de referência da amostra: levantamento_ptpt_v2, todos os códigos
# como breakline, ArestaMaxima=15 m. NOTA (M5): a resolução explícita de
# cruzamentos entre breaklines alterou o snapshot face ao comportamento
# anterior (2300/4144/2289): menos 33 vértices (fim das subdivisões cegas)
# e +30 arestas impostas com sucesso — alteração declarada e desejável.
REF_VERTICES = 2267
REF_TRIANGULOS = 4075
REF_ARESTAS_IMPOSTAS = 2319
REF_FACETS = 4075


def _amostra(dados):
    return str(dados / AMOSTRA)


def _levantamento(doc, dados):
    from freecad.topografia.objetos.levantamento import importar

    lev, _ = importar(_amostra(dados), doc)
    return lev


def _codigos(lev):
    return sorted({p["Codigo"] for p in lev.Model.values()})


def _tin(doc, lev, **kwargs):
    from freecad.topografia.objetos.tin import TIN

    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev]
    for campo, valor in kwargs.items():
        setattr(tin, campo, valor)
    doc.recompute()
    return tin


# ------------------------------------------------------- não regressão R5
def test_tin_por_codigos_snapshot_antes_da_extensao(doc, dados):
    lev = _levantamento(doc, dados)
    tin = _tin(doc, lev, CodigosBreakline=_codigos(lev), ArestaMaxima=15.0)
    m = tin.ModeloTIN
    assert len(m["vertices"]) == REF_VERTICES
    assert len(m["triangulos"]) == REF_TRIANGULOS
    assert len(m["arestas_impostas"]) == REF_ARESTAS_IMPOSTAS
    # construção em massa (addFacets): mesma contagem e coerência
    assert tin.Mesh.CountFacets == REF_FACETS
    pontos, facetas = tin.Mesh.Topology
    assert len(facetas) == REF_FACETS


def test_construir_malha_preserva_a_ordem_dos_triangulos():
    from freecad.topografia.objetos.tin import construir_malha

    vertices = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
                (1.0, 1.0, 0.0)]
    triangulos = [(0, 1, 2), (1, 3, 2)]
    malha = construir_malha(vertices, triangulos)
    assert malha.CountFacets == 2
    # a ordem das facetas acompanha a lista (o picking de triângulos do R6
    # depende disto)
    f1, f2 = malha.Facets
    p = [round(v, 6) for v in f1.Points[0]] + [round(v, 6) for v in f1.Points[1]]
    assert p == [0.0, 0.0, 0.0, 1.0, 0.0, 0.0]


def test_construir_malha_vazia_e_inofensiva():
    from freecad.topografia.objetos.tin import construir_malha

    malha = construir_malha([], [])
    assert malha.CountFacets == 0


# --------------------------------------------------------------- R5
def test_tin_com_breaklines_desenhadas_imposta_na_malha(doc, dados):
    from freecad.topografia.objetos.breaklines import (
        adicionar_polilinha,
        criar as criar_bl,
    )

    lev = _levantamento(doc, dados)
    chaves = list(lev.Model.keys())
    # dois pontos distantes (primeiro e último do levantamento ordenado)
    bl = criar_bl(doc)
    adicionar_polilinha(bl, [(lev.Name, chaves[0]), (lev.Name, chaves[-1])])
    doc.recompute()

    sem = _tin(doc, lev, CodigosBreakline=[])
    com = _tin(doc, lev, CodigosBreakline=[], Breaklines=[bl])

    m_sem, m_com = sem.ModeloTIN, com.ModeloTIN
    assert len(m_com["arestas_impostas"]) > len(m_sem["arestas_impostas"])
    assert len(m_com["vertices"]) > len(m_sem["vertices"])  # densificação

    # nenhuma aresta da malha cruza a breakline desenhada (imposição real);
    # a verificação é sobre os segmentos DENSIFICADOS, como no motor
    from test_triangulacao import _verifica_sem_cruzamentos

    p = lev.Model[chaves[0]]
    q = lev.Model[chaves[-1]]
    cadeia = [((p["E"], p["N"], p["Z"]), (q["E"], q["N"], q["Z"]))]
    res = {
        "vertices": com.ModeloTIN["vertices"],
        "triangulos": com.ModeloTIN["triangulos"],
        "estatisticas": {"densificacao": 2.25},
    }
    _verifica_sem_cruzamentos(res, cadeia)


def test_tin_breakline_desenhada_segue_pontos_movidos(doc, dados):
    from freecad.topografia.objetos.breaklines import (
        adicionar_polilinha,
        criar as criar_bl,
    )

    lev = _levantamento(doc, dados)
    chaves = list(lev.Model.keys())
    bl = criar_bl(doc)
    adicionar_polilinha(bl, [(lev.Name, chaves[0]), (lev.Name, chaves[10])])
    doc.recompute()
    tin = _tin(doc, lev, CodigosBreakline=[], Breaklines=[bl])
    z_antes = lev.Model[chaves[10]]["Z"]

    # mover o 2.º ponto re-triangula com a nova geometria (dependência)
    model = {k: dict(p) for k, p in lev.Model.items()}
    model[chaves[10]]["Z"] += 30.0
    lev.Model = model
    doc.recompute()
    zmax_depois = max(v[2] for v in tin.ModeloTIN["vertices"])
    assert zmax_depois == pytest.approx(z_antes + 30.0, abs=0.01)


def test_painel_tin_marca_breaklines_desenhadas(qapp, doc, dados):
    from PySide import QtCore

    from freecad.topografia.gui.painel_tin import PainelTIN
    from freecad.topografia.objetos.breaklines import (
        adicionar_polilinha,
        criar as criar_bl,
    )

    lev = _levantamento(doc, dados)
    chaves = list(lev.Model.keys())
    bl = criar_bl(doc)
    adicionar_polilinha(bl, [(lev.Name, chaves[0]), (lev.Name, chaves[1])])
    doc.recompute()

    painel = PainelTIN(doc)
    painel.lista.item(0).setCheckState(QtCore.Qt.Checked)  # levantamento
    painel._actualiza_codigos()
    painel.lista_breaklines.item(0).setCheckState(QtCore.Qt.Checked)
    painel.accept()
    tins = [o for o in doc.Objects if o.Name.startswith("TIN")]
    assert len(tins) == 1
    assert tins[0].Breaklines == [bl]
    assert tins[0].Levantamentos == [lev]
