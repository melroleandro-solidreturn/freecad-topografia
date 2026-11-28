# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes do objecto Breaklines (R2/R3): resolução de referências, mapa de
arestas, persistência e painel de desenho (headless)."""
from __future__ import annotations

import pytest

from freecad.topografia.objetos.breaklines import (
    adicionar_polilinha,
    criar,
    polilinha_para_malha,
    remover_polilinha,
    remover_segmento,
    remover_segmentos,
    resolve_pontos,
    substituir_polilinha,
)

AMOSTRA = "levantamento_ptpt_v2.csv"


def _levantamento(doc, dados):
    from freecad.topografia.objetos.levantamento import importar

    lev, _ = importar(str(dados / AMOSTRA), doc)
    return lev


def _refs(lev, n=4):
    chaves = list(lev.Model.keys())[:n]
    return [(lev.Name, c) for c in chaves]


# -------------------------------------------------------------- resolução
def test_resolve_pontos_omite_chaves_inexistentes():
    modelos = {"L": {"1": {"E": 0.0, "N": 0.0, "Z": 0.0},
                     "2": {"E": 1.0, "N": 0.0, "Z": 1.0},
                     "3": {"E": 2.0, "N": 0.0, "Z": 2.0}}}
    poli = {"pontos": [("L", "1"), ("L", "9"), ("L", "2"), ("L", "3")]}
    pontos, perdidos = resolve_pontos(poli, modelos)
    assert pontos == [(0.0, 0.0, 0.0), (1.0, 0.0, 1.0), (2.0, 0.0, 2.0)]
    assert perdidos == 1


def test_resolve_pontos_colapsa_vértices_coincidentes():
    modelos = {"L": {"1": {"E": 0.0, "N": 0.0, "Z": 0.0},
                     "2": {"E": 0.0, "N": 0.0, "Z": 0.0},
                     "3": {"E": 5.0, "N": 0.0, "Z": 5.0}}}
    poli = {"pontos": [("L", "1"), ("L", "2"), ("L", "3")]}
    pontos, _ = resolve_pontos(poli, modelos)
    assert pontos == [(0.0, 0.0, 0.0), (5.0, 0.0, 5.0)]


def test_resolve_pontos_fechada_nao_duplica_vértice_de_fecho():
    modelos = {"L": {"1": {"E": 0.0, "N": 0.0, "Z": 0.0},
                     "2": {"E": 1.0, "N": 0.0, "Z": 0.0},
                     "3": {"E": 0.0, "N": 1.0, "Z": 0.0}}}
    poli = {"pontos": [("L", "1"), ("L", "2"), ("L", "3"), ("L", "1")],
            "fechada": True}
    pontos, _ = resolve_pontos(poli, modelos)
    assert len(pontos) == 3


# ------------------------------------------------------------- objecto
def test_criar_adicionar_e_recomputar_shape(doc, dados):
    lev = _levantamento(doc, dados)
    bl = criar(doc)
    nome = adicionar_polilinha(bl, _refs(lev, 4))
    doc.recompute()
    assert nome == "BL1"
    assert len(bl.Polilinhas) == 1
    assert bl.Polilinhas[0]["prioridade"] == 0
    assert bl.Levantamentos == [lev]  # dependência de recompute
    assert len(bl.Shape.Edges) == 3  # 4 pontos -> 3 arestas
    assert bl.MapaArestas == [[0, 0], [0, 1], [0, 2]]


def test_polilinha_fechada_tem_aresta_de_fecho(doc, dados):
    lev = _levantamento(doc, dados)
    bl = criar(doc)
    adicionar_polilinha(bl, _refs(lev, 3), fechada=True, prioridade=7)
    doc.recompute()
    assert len(bl.Shape.Edges) == 3  # 3 vértices + fecho = 3 arestas
    assert bl.MapaArestas == [[0, 0], [0, 1], [0, 2]]
    assert bl.Polilinhas[0]["fechada"] is True
    assert bl.Polilinhas[0]["prioridade"] == 7


def test_mapa_arestas_acompanha_várias_polilinhas(doc, dados):
    lev = _levantamento(doc, dados)
    bl = criar(doc)
    adicionar_polilinha(bl, _refs(lev, 2))          # BL1: 1 aresta
    adicionar_polilinha(bl, _refs(lev, 4), fechada=True)  # BL2: 4 arestas
    doc.recompute()
    assert bl.MapaArestas == [[0, 0], [1, 0], [1, 1], [1, 2], [1, 3]]
    assert len(bl.Shape.Edges) == 5


def test_apagar_ponto_actualiza_shape_por_dependência(doc, dados):
    from freecad.topografia.objetos.levantamento import apagar_chaves

    lev = _levantamento(doc, dados)
    bl = criar(doc)
    adicionar_polilinha(bl, _refs(lev, 4))
    doc.recompute()
    assert len(bl.Shape.Edges) == 3

    chave2 = list(lev.Model.keys())[1]
    apagar_chaves(lev, [chave2])
    doc.recompute()
    # o vértice desapareceu: 3 pontos -> 2 arestas
    assert len(bl.Shape.Edges) == 2
    assert "pontos_perdidos=1" in bl.Estatisticas


def test_mover_ponto_actualiza_shape(doc, dados):
    lev = _levantamento(doc, dados)
    bl = criar(doc)
    adicionar_polilinha(bl, _refs(lev, 2))
    doc.recompute()
    antes = bl.Shape.BoundBox

    chave = list(lev.Model.keys())[0]
    model = {k: dict(p) for k, p in lev.Model.items()}
    model[chave]["Z"] += 25.0
    lev.Model = model
    doc.recompute()
    assert bl.Shape.BoundBox.ZMax > antes.ZMax + 24.0


def test_polilinha_para_malha_devolve_absolutas_com_prioridade(doc, dados):
    lev = _levantamento(doc, dados)
    bl = criar(doc)
    adicionar_polilinha(bl, _refs(lev, 3), prioridade=5)
    adicionar_polilinha(bl, _refs(lev, 2), prioridade=0)
    saida = polilinha_para_malha(bl)
    assert [s["prioridade"] for s in saida] == [5, 0]
    esperado = [
        (lev.Model[c]["E"], lev.Model[c]["N"], lev.Model[c]["Z"])
        for _, c in _refs(lev, 3)
    ]
    assert saida[0]["pontos"] == esperado


def test_substituir_e_remover_polilinha(doc, dados):
    lev = _levantamento(doc, dados)
    bl = criar(doc)
    adicionar_polilinha(bl, _refs(lev, 3))
    adicionar_polilinha(bl, _refs(lev, 2))
    assert substituir_polilinha(bl, 0, prioridade=9) is True
    assert substituir_polilinha(bl, 0, ativa=False) is True
    doc.recompute()
    assert len(bl.Shape.Edges) == 1  # só a 2.ª está activa
    assert remover_polilinha(bl, "BL2") is True
    assert remover_polilinha(bl, 99) is False
    assert remover_polilinha(bl, "inexistente") is False
    doc.recompute()
    assert len(bl.Shape.Edges) == 0


def test_adicionar_polilinha_rejeita_menos_de_dois_pontos(doc, dados):
    lev = _levantamento(doc, dados)
    bl = criar(doc)
    with pytest.raises(ValueError):
        adicionar_polilinha(bl, _refs(lev, 1))


# ------------------------------------------------- remover segmentos (R4/R7)
def test_remover_segmento_da_ponta_encurta(doc, dados):
    lev = _levantamento(doc, dados)
    bl = criar(doc)
    adicionar_polilinha(bl, _refs(lev, 4))
    doc.recompute()
    assert remover_segmento(bl, 0, 0) == 1
    doc.recompute()
    assert len(bl.Polilinhas) == 1
    assert len(bl.Polilinhas[0]["pontos"]) == 3
    assert len(bl.Shape.Edges) == 2


def test_remover_segmento_do_meio_parte_em_duas(doc, dados):
    lev = _levantamento(doc, dados)
    bl = criar(doc)
    adicionar_polilinha(bl, _refs(lev, 5))
    doc.recompute()
    assert remover_segmento(bl, 0, 2) == 2  # altera 1, cria 1
    doc.recompute()
    assert len(bl.Polilinhas) == 2
    assert len(bl.Polilinhas[0]["pontos"]) == 3   # v1 v2 v3
    assert len(bl.Polilinhas[1]["pontos"]) == 2   # v4 v5
    assert bl.Polilinhas[0]["nome"] == "BL1"      # o primeiro pedaço herda
    assert bl.Polilinhas[1]["nome"] == "BL2"
    assert len(bl.Shape.Edges) == 3


def test_remover_segmento_de_anel_abre_o_anel(doc, dados):
    lev = _levantamento(doc, dados)
    bl = criar(doc)
    adicionar_polilinha(bl, _refs(lev, 4), fechada=True)
    doc.recompute()
    assert remover_segmento(bl, 0, 2) == 1
    doc.recompute()
    assert len(bl.Polilinhas) == 1
    assert bl.Polilinhas[0]["fechada"] is False
    # anel aberto no segmento 2: cadeia começa no vértice seguinte (v4)
    chaves = [c for _, c in bl.Polilinhas[0]["pontos"]]
    todas = list(lev.Model.keys())[:4]
    assert chaves == [todas[3], todas[0], todas[1], todas[2]]
    assert len(bl.Shape.Edges) == 3


def test_remover_todos_os_segmentos_apaga_a_polilinha(doc, dados):
    lev = _levantamento(doc, dados)
    bl = criar(doc)
    adicionar_polilinha(bl, _refs(lev, 2))
    doc.recompute()
    assert remover_segmentos(bl, [(0, 0)]) == 0 + 1  # removida: 1 alteração
    doc.recompute()
    assert bl.Polilinhas == []
    assert len(bl.Shape.Edges) == 0


def test_remover_segmentos_em_lote_na_mesma_polilinha(doc, dados):
    lev = _levantamento(doc, dados)
    bl = criar(doc)
    adicionar_polilinha(bl, _refs(lev, 6))  # segmentos 0..4
    doc.recompute()
    # remove 1 e 3: sobram runs [0] e [2] e [4] -> 3 polilinhas
    assert remover_segmentos(bl, [(0, 1), (0, 3)]) == 3
    doc.recompute()
    assert len(bl.Polilinhas) == 3
    assert [len(p["pontos"]) for p in bl.Polilinhas] == [2, 2, 2]
    assert len(bl.Shape.Edges) == 3


def test_remover_segmentos_ignora_indices_fora_de_alcance(doc, dados):
    lev = _levantamento(doc, dados)
    bl = criar(doc)
    adicionar_polilinha(bl, _refs(lev, 3))
    doc.recompute()
    assert remover_segmentos(bl, [(0, 9), (7, 0), (0, 1)]) == 1
    doc.recompute()
    assert len(bl.Polilinhas) == 1
    assert len(bl.Polilinhas[0]["pontos"]) == 2


# --------------------------------------------------------------- painel
def test_painel_breaklines_headless_cadeia_e_concluir(qapp, doc, dados):
    from freecad.topografia.gui.painel_breaklines import PainelBreaklines

    lev = _levantamento(doc, dados)
    painel = PainelBreaklines(doc)
    assert painel.obj is not None  # alvo "novo" cria o objecto
    assert painel.modo is None     # headless: sem vista

    chaves = list(lev.Model.keys())
    painel.ao_capturar(chaves[0], False)
    painel.ao_capturar(chaves[1], False)
    assert len(painel.cadeia) == 2
    painel.enter()  # conclui a polilinha (modo polilinha por omissão)
    assert painel.cadeia == []
    assert len(painel.obj.Polilinhas) == 1
    assert painel.obj.Polilinhas[0]["pontos"] == [
        (lev.Name, chaves[0]), (lev.Name, chaves[1])]
    painel.accept()


def test_painel_breaklines_modo_segmento_conclui_ao_par(qapp, doc, dados):
    from freecad.topografia.gui.painel_breaklines import PainelBreaklines

    lev = _levantamento(doc, dados)
    painel = PainelBreaklines(doc)
    painel.radio_segmento.setChecked(True)

    chaves = list(lev.Model.keys())
    painel.ao_capturar(chaves[0], False)
    painel.ao_capturar(chaves[1], False)  # 2.º clique fecha o segmento
    assert painel.cadeia == []
    assert len(painel.obj.Polilinhas) == 1
    assert painel.obj.Polilinhas[0]["pontos"] == [
        (lev.Name, chaves[0]), (lev.Name, chaves[1])]

    painel.ao_capturar(chaves[2], True)  # shift: ignorado
    assert painel.cadeia == []
    painel.desfazer()  # cadeia vazia: inofensivo
    painel.accept()
