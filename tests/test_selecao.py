# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes do motor de selecção no desenho (R1): funções puras de picking,
remoção de pontos por chave e painel headless."""
from __future__ import annotations

import numpy as np
import pytest

from freecad.topografia.gui.selecao import (
    ModoPontos,
    ponto_sob_raio,
    tolerancia_automatica,
)

AMOSTRA = "levantamento_ptpt_v2.csv"


def _amostra(dados):
    return str(dados / AMOSTRA)


def _levantamento(doc, dados):
    from freecad.topografia.objetos.levantamento import importar

    lev, _ = importar(_amostra(dados), doc)
    return lev


# ------------------------------------------------------------- raio/ponto
def test_ponto_sob_raio_apanha_o_ponto_mais_proximo_da_camara():
    # dois pontos colineares com o raio: ganha o mais próximo da câmara
    pontos = [(0.0, 0.0, 0.0), (0.0, 0.0, 10.0), (5.0, 5.0, 5.0)]
    assert ponto_sob_raio(pontos, (0, 0, -5), (0, 0, 1), 0.01) == 0
    assert ponto_sob_raio(pontos, (0, 0, 15), (0, 0, -1), 0.01) == 1


def test_ponto_sob_raio_respeita_a_tolerancia():
    pontos = [(1.0, 1.0, 0.0)]  # a 1 m do raio (0,0,0)→(1,0,0)
    assert ponto_sob_raio(pontos, (0, 0, 0), (1, 0, 0), 0.05) is None
    assert ponto_sob_raio(pontos, (0, 0, 0), (1, 0, 0), 2.0) == 0


def test_ponto_sob_raio_ignora_o_que_fica_atras():
    pontos = [(0.0, 0.0, -5.0)]  # atrás da câmara (t < 0)
    assert ponto_sob_raio(pontos, (0, 0, 0), (0, 0, 1), 100.0) is None


def test_ponto_sob_raio_vazio_e_raio_nulo():
    assert ponto_sob_raio([], (0, 0, 0), (0, 0, 1), 1.0) is None
    assert ponto_sob_raio([(0, 0, 0)], (0, 0, 0), (0, 0, 0), 1.0) is None


def test_tolerancia_automatica_grelha_regular():
    xx, yy = np.meshgrid(np.arange(10) * 2.0, np.arange(10) * 2.0)
    pontos = np.column_stack([xx.ravel(), yy.ravel(),
                              np.zeros(100)])
    # espaçamento 2 m -> mediana do vizinho mais próximo 2 m -> metade
    assert tolerancia_automatica(pontos) == pytest.approx(1.0)


def test_tolerancia_automatica_minimo_e_caso_degenerado():
    assert tolerancia_automatica([]) == 0.5
    assert tolerancia_automatica([(1.0, 2.0, 3.0)]) == 0.5


# ---------------------------------------------------------------- modo
def test_modo_pontos_cache_e_tolerancia_do_model(doc, dados):
    lev = _levantamento(doc, dados)
    modo = ModoPontos(lev, tolerancia=0.0)  # 0 -> automática
    assert modo.chaves == list(lev.Model.keys())
    assert len(modo.pontos) == len(lev.Model)
    assert modo.tolerancia > 0.0
    # headless: instalar() devolve False e não instala callbacks
    assert modo.instalar() is False
    modo.fechar()  # idempotente, sem vista


def test_modo_pontos_despacho_de_clique_sem_vista_e_inofensivo(doc, dados):
    lev = _levantamento(doc, dados)
    capturas = []
    modo = ModoPontos(lev, tolerancia=1000.0)
    modo.ao_capturar = lambda chave, shift: capturas.append(chave)
    modo.clique((10, 10), False)  # sem vista: raio_de_clique falha -> ignora
    assert capturas == []


def test_modo_pontos_cache_em_coordenadas_locais(doc, dados):
    """O ray-casting vive no referencial DESENHADO (absoluto − origem);
    com absolutos, a origem desloca os pontos do raio e nada é capturado."""
    lev = _levantamento(doc, dados)
    modo = ModoPontos(lev, tolerancia=1.0)
    origem = lev.Geolocalizacao.Base
    assert origem.Length > 0.0  # a amostra tem origem não nula (0,0,100)
    for p_local, (_, p_model) in zip(modo.pontos, lev.Model.items()):
        assert p_local[0] == pytest.approx(p_model["E"] - origem.x, abs=1e-9)
        assert p_local[1] == pytest.approx(p_model["N"] - origem.y, abs=1e-9)
        assert p_local[2] == pytest.approx(p_model["Z"] - origem.z, abs=1e-9)


def test_modo_pontos_capta_no_referencial_desenhado(doc, dados):
    """Fim-a-fim com vista falsa: um raio oblíquo que passa exactamente pelo
    ponto em LOCAIS tem de capturar — em absolutos (deslocados pela origem
    em Z, componente perpendicular ao raio oblíquo) o mesmo raio falha
    (regressão do picking em GUI)."""
    import FreeCAD

    lev = _levantamento(doc, dados)
    modo = ModoPontos(lev, tolerancia=1.0)
    chave = list(lev.Model.keys())[-1]
    p = lev.Model[chave]
    origem = lev.Geolocalizacao.Base
    ax = p["E"] - origem.x          # alvo em LOCAIS (referencial desenhado)
    ay = p["N"] - origem.y
    az = p["Z"] - origem.z
    dx, dy, dz = 0.1, 0.0, -1.0     # oblíquo: a origem (0,0,100) é perpendicular
    topo = FreeCAD.Vector(ax - dx * 500.0, ay - dy * 500.0, az - dz * 500.0)
    fim = FreeCAD.Vector(ax + dx * 100.0, ay + dy * 100.0, az + dz * 100.0)

    class _Vista:
        def projectPointToLine(self, x, y):
            return (topo, fim)

    capturas = []
    modo.ao_capturar = lambda chave, shift: capturas.append(chave)
    modo.clique((10, 10), False)   # sem vista: ignora
    assert capturas == []
    modo.view = _Vista()
    modo.clique((10, 10), False)
    assert capturas == [chave]


# ------------------------------------------------------- remoção de pontos
def test_apagar_chaves_remove_do_model_e_regenera_points(doc, dados):
    from freecad.topografia.objetos.levantamento import apagar_chaves

    lev = _levantamento(doc, dados)
    antes = len(lev.Model)
    alvo = list(lev.Model.keys())[:3]
    assert apagar_chaves(lev, alvo) == 3
    doc.recompute()
    assert len(lev.Model) == antes - 3
    assert lev.Points.CountPoints == antes - 3
    assert apagar_chaves(lev, ["chave-inexistente"]) == 0
    assert apagar_chaves(lev, []) == 0


# ---------------------------------------------------------------- painel
def test_painel_selecao_headless_logica_de_captura(qapp, doc, dados):
    from freecad.topografia.gui.painel_selecao import PainelSelecao

    lev = _levantamento(doc, dados)
    painel = PainelSelecao(doc)
    tab = painel.tab_pontos
    assert tab.combo_levantamento.count() == 1
    # headless: sem vista, o modo não instala mas a lógica continua activa
    assert tab.modo is None

    ch1, ch2, ch3 = list(lev.Model.keys())[:3]
    tab.adicionar(ch1)
    tab.alternar(ch2)      # adiciona
    tab.alternar(ch2)      # remove (toggle)
    tab.adicionar(ch3)
    tab.remover_ultimo()
    assert tab.capturados == [ch1]
    assert tab.lista.count() == 1

    tab.ao_capturar(ch2, False)   # clique simples: adiciona
    tab.ao_capturar(ch2, True)    # shift+clique: alterna -> remove
    assert tab.capturados == [ch1]

    painel.accept()
    painel.reject()  # idempotente no fecho do modo


def test_painel_selecao_apagar_capturados_nao_toca_no_resto(qapp, doc, dados):
    from freecad.topografia.gui.painel_selecao import PainelSelecao

    lev = _levantamento(doc, dados)
    antes = len(lev.Model)
    painel = PainelSelecao(doc)
    tab = painel.tab_pontos
    tab.alternar(list(lev.Model.keys())[0])
    tab.alternar(list(lev.Model.keys())[1])
    tab.apagar_capturados()
    assert len(lev.Model) == antes - 2
    assert tab.capturados == []
    painel.accept()


# ------------------------------------------------------ segmentos (R4, M3)
def test_edges_para_segmentos_converte_e_filtra():
    from freecad.topografia.gui.painel_selecao import edges_para_segmentos

    mapa = [[0, 0], [0, 1], [1, 0], [1, 1]]
    assert edges_para_segmentos(mapa, ["Edge1", "Edge4"]) == [(0, 0), (1, 1)]
    assert edges_para_segmentos(mapa, ["Edge9", "Vertex1", "Main", "x"]) == []
    assert edges_para_segmentos(mapa, []) == []
    assert edges_para_segmentos(mapa, None) == []


def test_painel_segmentos_tabela_e_aplicar(qapp, doc, dados):
    from freecad.topografia.gui.painel_selecao import PainelSelecao
    from freecad.topografia.objetos.breaklines import (
        adicionar_polilinha,
        criar,
    )

    lev = _levantamento(doc, dados)
    bl = criar(doc)
    adicionar_polilinha(bl, list(
        (lev.Name, c) for c in list(lev.Model.keys())[:3]))
    adicionar_polilinha(bl, list(
        (lev.Name, c) for c in list(lev.Model.keys())[3:5]))
    doc.recompute()

    painel = PainelSelecao(doc)
    tab = painel.tab_segmentos
    assert tab.obj.Name == bl.Name
    assert tab.tabela.rowCount() == 2
    assert tab._seleccao_actual() == []  # headless: sem selecção GUI

    # prioridade 7 e inactivar a 2.ª polilinha pela tabela
    tab.tabela.cellWidget(0, 3).setValue(7)
    tab.tabela.cellWidget(1, 4).setChecked(False)
    tab.aplicar()
    assert bl.Polilinhas[0]["prioridade"] == 7
    assert bl.Polilinhas[1]["ativa"] is False
    doc.recompute()
    assert len(bl.Shape.Edges) == 2  # só a 1.ª activa (3 pontos -> 2 arestas)
    painel.accept()


def test_painel_segmentos_apagar_polilinha_da_seleccao(qapp, doc, dados):
    from freecad.topografia.gui.painel_selecao import PainelSelecao
    from freecad.topografia.objetos.breaklines import (
        adicionar_polilinha,
        criar,
    )

    lev = _levantamento(doc, dados)
    bl = criar(doc)
    adicionar_polilinha(bl, list(
        (lev.Name, c) for c in list(lev.Model.keys())[:3]))
    adicionar_polilinha(bl, list(
        (lev.Name, c) for c in list(lev.Model.keys())[3:5]))
    doc.recompute()

    painel = PainelSelecao(doc)
    tab = painel.tab_segmentos
    # simula a selecção GUI: arestas 1..3 (polilinha 0)
    tab._seleccao_actual = lambda: edges_de(tab)
    def edges_de(tab):
        from freecad.topografia.gui.painel_selecao import (
            edges_para_segmentos,
        )
        return edges_para_segmentos(bl.MapaArestas, ["Edge1", "Edge2"])

    tab.apagar_polilinha()
    assert len(bl.Polilinhas) == 1
    assert len(bl.Polilinhas[0]["pontos"]) == 2
    doc.recompute()
    assert len(bl.Shape.Edges) == 1
    painel.accept()


def test_observador_arestas_headless_nao_instala(qapp, doc, dados):
    from freecad.topografia.gui.painel_selecao import (
        ObservadorArestas,
        PainelSelecao,
    )

    painel = PainelSelecao(doc)
    obs = painel.tab_segmentos.observador
    assert obs.instalado is False  # stub sem addObserver real
    obs.fechar()  # inofensivo
    # os callbacks do protocolo não rebentam sem alvo
    obs.addSelection("doc", "obj", "Edge1")
    obs.clearSelection("doc")
    painel.accept()


# ------------------------------------------- repovoamento das combos (GUI)
def test_painel_criado_antes_da_tin_repovoado_ao_mudar_de_separador(
        qapp, doc, dados):
    """A TIN criada com o painel já aberto passa a estar disponível sem
    reabrir nada (combos repovoam ao mudar de separador)."""
    from freecad.topografia.gui.painel_selecao import PainelSelecao
    from freecad.topografia.i18n import tr
    from freecad.topografia.objetos.tin import TIN

    painel = PainelSelecao(doc)
    tab = painel.tab_triangulos
    assert tab.combo_tin.count() == 0
    assert tab.rotulo_info.text() == tr("Create a TIN first")

    lev = _levantamento(doc, dados)
    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev]
    doc.recompute()

    painel.repovoar()  # o que o currentChanged da tab faz na GUI
    assert tab.combo_tin.count() == 1
    assert tab.tin.Name == tin.Name
    assert tab.rotulo_info.text() != tr("Create a TIN first")
    painel.accept()


def test_painel_criado_antes_das_breaklines_repovoado(qapp, doc, dados):
    from freecad.topografia.gui.painel_selecao import PainelSelecao
    from freecad.topografia.objetos.breaklines import (
        adicionar_polilinha,
        criar as criar_bl,
    )

    lev = _levantamento(doc, dados)
    painel = PainelSelecao(doc)
    tab = painel.tab_segmentos
    assert tab.combo_alvo.count() == 0
    assert tab.obj is None

    bl = criar_bl(doc)
    adicionar_polilinha(bl, [(lev.Name, list(lev.Model)[0]),
                             (lev.Name, list(lev.Model)[1])])
    doc.recompute()

    painel.repovoar()
    assert tab.combo_alvo.count() == 1
    assert tab.obj.Name == bl.Name
    assert tab.tabela.rowCount() == 1
    painel.accept()


def test_painel_sem_levantamento_repovoado_apos_importacao(qapp, doc, dados):
    from freecad.topografia.gui.painel_selecao import PainelSelecao

    painel = PainelSelecao(doc)
    tab = painel.tab_pontos
    assert tab.combo_levantamento.count() == 0

    _levantamento(doc, dados)
    painel.repovoar()
    assert tab.combo_levantamento.count() == 1
    painel.accept()
