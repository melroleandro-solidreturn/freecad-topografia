# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes do hover com o código do ponto: cache LOCAIS, corte de caixa,
tooltip on-hover com vista falsa, reconstrução suja e gestor headless."""
from __future__ import annotations

import pytest

from freecad.topografia.gui.hover_codigo import (
    ModoCodigoHover,
    constroi_cache,
    raio_corta_caixa,
    texto_do_codigo,
)

AMOSTRA = "levantamento_ptpt_v2.csv"


def _amostra(dados):
    return str(dados / AMOSTRA)


def _levantamento(doc, dados, nome="Levantamento"):
    from freecad.topografia.objetos.levantamento import importar

    lev, _ = importar(_amostra(dados), doc, nome)
    return lev


def _raio_por(lev, chave):
    """(topo, fim) de um raio oblíquo que passa exactamente pelo ponto em
    LOCAIS (o referencial desenhado — o mesmo truque de test_selecao)."""
    import FreeCAD

    p = lev.Model[chave]
    origem = lev.Geolocalizacao.Base
    ax, ay, az = (p["E"] - origem.x, p["N"] - origem.y, p["Z"] - origem.z)
    dx, dy, dz = 0.1, 0.0, -1.0
    topo = FreeCAD.Vector(ax - dx * 500.0, ay - dy * 500.0, az - dz * 500.0)
    fim = FreeCAD.Vector(ax + dx * 100.0, ay + dy * 100.0, az + dz * 100.0)
    return topo, fim


def _vista(topo, fim):
    class _Vista:
        def projectPointToLine(self, x, y):
            return (topo, fim)

    return _Vista()


def _gravar(modo):
    """Substitui o tooltip por gravadores (headless: sem QToolTip real)."""
    mostrados, escondidos = [], []
    modo._mostrar_tooltip = mostrados.append
    modo._esconder_tooltip = lambda: escondidos.append(True)
    return mostrados, escondidos


# ----------------------------------------------------------- funções puras
def test_texto_do_codigo_combina_e_faz_fallback():
    assert texto_do_codigo("EIX", "P001") == "EIX nº P001"
    assert texto_do_codigo("", "P001") == "P001"
    assert texto_do_codigo("EIX", "") == "EIX"
    assert texto_do_codigo(None, None) == ""


def test_raio_corta_caixa_aceita_rejeita_e_respeita_margem():
    caixa = ((-1.0, -1.0, -1.0), (1.0, 1.0, 1.0))
    assert raio_corta_caixa((0, 0, 5), (0, 0, -1), caixa)        # entra
    assert not raio_corta_caixa((0, 0, -5), (0, 0, -1), caixa)   # fica atrás
    assert not raio_corta_caixa((5, 5, 5), (1, 0, 0), caixa)     # paralelo fora
    assert not raio_corta_caixa((0, 0, 0), (0, 0, 0), caixa)     # raio nulo
    # origem a 0,2 m da face: só a caixa engordada pela margem a apanha
    assert not raio_corta_caixa((1.2, 0, 0), (1, 0, 0), caixa)
    assert raio_corta_caixa((1.2, 0, 0), (1, 0, 0), caixa, margem=0.5)


def test_constroi_cache_locais_infos_e_blocos_por_levantamento(doc, dados):
    import FreeCAD

    lev1 = _levantamento(doc, dados, "Levantamento")
    lev2 = _levantamento(doc, dados, "Segundo")
    # desloca a origem do 2.º: os LOCAIS acompanham o Geolocalizacao
    lev2.Geolocalizacao.Base = FreeCAD.Vector(10.0, 20.0, 0.0)

    pontos, infos, blocos = constroi_cache([lev1, lev2])
    assert len(pontos) == len(lev1.Model) + len(lev2.Model)
    assert len(blocos) == 2
    (i0a, i1a, tol_a, _), (i0b, i1b, tol_b, _) = blocos
    assert (i0a, i1a) == (0, len(lev1.Model))
    assert (i0b, i1b) == (len(lev1.Model), len(pontos))
    assert tol_a > 0.0 and tol_b > 0.0

    # 1.º bloco em LOCAIS de lev1 (origem no 1.º ponto da amostra)
    o1 = lev1.Geolocalizacao.Base
    for ponto, p in zip(pontos[i0a:i1a], lev1.Model.values()):
        assert ponto[0] == pytest.approx(p["E"] - o1.x, abs=1e-9)
        assert ponto[1] == pytest.approx(p["N"] - o1.y, abs=1e-9)
        assert ponto[2] == pytest.approx(p["Z"] - o1.z, abs=1e-9)

    # 2.º bloco com a origem deslocada do lev2
    o2 = lev2.Geolocalizacao.Base
    primeiro2 = next(iter(lev2.Model.values()))
    assert pontos[i0b][0] == pytest.approx(primeiro2["E"] - o2.x, abs=1e-9)
    assert pontos[i0b][1] == pytest.approx(primeiro2["N"] - o2.y, abs=1e-9)

    # infos alinhadas por índice: (chave, Codigo, Numero)
    chave1, p1 = next(iter(lev1.Model.items()))
    assert infos[0] == (chave1, p1["Codigo"], p1["Numero"])


def test_constroi_cache_vazia_sem_levantamentos(doc):
    pontos, infos, blocos = constroi_cache([])
    assert len(pontos) == 0 and infos == [] and blocos == []


# ------------------------------------------------------------------ hover
def test_movimento_mostra_codigo_do_ponto_sob_o_cursor(doc, dados):
    lev = _levantamento(doc, dados)
    modo = ModoCodigoHover(doc)
    mostrados, escondidos = _gravar(modo)

    modo.movimento((10, 10))  # sem vista: o raio falha -> sem hover
    assert modo.ultimo is None
    assert mostrados == [] and escondidos == []

    chave, p = next(iter(lev.Model.items()))
    modo.view = _vista(*_raio_por(lev, chave))
    modo.movimento((10, 10))
    assert modo.ultimo == (chave, p["Codigo"], p["Numero"])
    assert mostrados == [f"{p['Codigo']} nº {p['Numero']}"]
    modo.fechar()  # sem vista instalada: idempotente


def test_movimento_sem_ponto_esconde_o_tooltip(doc, dados):
    import FreeCAD

    lev = _levantamento(doc, dados)
    modo = ModoCodigoHover(doc)
    mostrados, escondidos = _gravar(modo)

    chave = next(iter(lev.Model.keys()))
    modo.view = _vista(*_raio_por(lev, chave))
    modo.movimento((10, 10))
    assert modo.ultimo is not None and escondidos == []

    # raio por uma área vazia, longe da nuvem
    topo = FreeCAD.Vector(1000.0, 1000.0, 500.0)
    fim = FreeCAD.Vector(1000.0, 1000.0, -500.0)
    modo.view = _vista(topo, fim)
    modo.movimento((10, 10))
    assert modo.ultimo is None
    assert escondidos == [True]


def test_movimento_respeita_a_tolerancia(doc, dados, tmp_path):
    """Geometria sintética de 2 pontos (tolerância = metade da distância
    entre eles): um raio a 1 m do ponto A apanha, a 150 m não apanha."""
    import FreeCAD

    from freecad.topografia.objetos.levantamento import importar

    ficheiro = tmp_path / "dois.csv"
    ficheiro.write_text(
        "ponto;codigo;X;Y;cota\nA;COD;0;0,0;100,0\nB;OUT;100;100;100,0\n",
        encoding="utf-8")
    lev, _ = importar(str(ficheiro), doc)
    modo = ModoCodigoHover(doc)
    mostrados, _ = _gravar(modo)
    # A-B distam sqrt(100²+100²) ≈ 141,4 m -> tolerância ≈ 70,7 m
    assert modo.blocos[0][2] == pytest.approx(70.71, abs=0.1)

    chave, p = next(iter(lev.Model.items()))
    origem = lev.Geolocalizacao.Base
    az = p["Z"] - origem.z

    def raio_a_desvio(desvio):
        topo = FreeCAD.Vector(-50.0, desvio, az + 50.0)
        fim = FreeCAD.Vector(10.0, desvio, az - 10.0)
        return topo, fim  # passa exactamente por (0, desvio, 0): d(A) = desvio

    modo.view = _vista(*raio_a_desvio(150.0))
    modo.movimento((10, 10))
    assert modo.ultimo is None and mostrados == []

    modo.view = _vista(*raio_a_desvio(1.0))
    modo.movimento((10, 10))
    assert modo.ultimo == (chave, p["Codigo"], p["Numero"])
    assert mostrados == [f"{p['Codigo']} nº {p['Numero']}"]


def test_marcar_sujo_reconstroi_e_ponto_apagado_desaparece(doc, dados):
    from freecad.topografia.objetos.levantamento import apagar_chaves

    lev = _levantamento(doc, dados)
    modo = ModoCodigoHover(doc)
    escondidos = _gravar(modo)[1]

    chave = next(iter(lev.Model.keys()))
    modo.view = _vista(*_raio_por(lev, chave))
    modo.movimento((10, 10))
    assert modo.ultimo[0] == chave

    apagar_chaves(lev, [chave])
    modo.marcar_sujo()
    modo.movimento((10, 10))  # reconstrói: o raio já não apanha nada
    assert modo.ultimo is None
    assert len(modo.pontos) == len(lev.Model)
    assert escondidos == [True]


# ----------------------------------------------------------------- gestor
def test_gestor_liga_e_desliga_headless_sem_vista(doc, dados):
    from freecad.topografia.gui import hover_codigo as hc

    _levantamento(doc, dados)
    hc.ligar_hover()
    hc.ligar_hover()  # idempotente: um modo, um observador
    gestor = hc._gestor
    try:
        assert gestor.modo is not None
        assert gestor.modo.doc.Name == doc.Name
        assert gestor.modo.view is None          # headless: sem vista
        assert gestor.modo.instalar() is False   # e não instala callbacks
        assert gestor.observador is not None
    finally:
        hc.desligar_hover()
    assert gestor.modo is None and gestor.observador is None
    hc.desligar_hover()  # idempotente


def test_observador_marca_sujo_e_reancorra_por_documento(doc, dados):
    import FreeCAD

    from freecad.topografia.gui import hover_codigo as hc

    # o 2.º documento é criado ANTES do ligar: newDocument dispara sinais
    # reais de activação que reancorariam o modo sozinhos
    outro = FreeCAD.newDocument("OutroHover")
    lev_outro = _levantamento(outro, dados, "LevantamentoOutro")
    FreeCAD.setActiveDocument(doc.Name)

    lev = _levantamento(doc, dados)
    hc.ligar_hover()
    gestor = hc._gestor
    observador = gestor.observador
    try:
        # propriedade alheia: ignora; edição de pontos: marca sujo
        observador.slotChangedObject(lev, "Label")
        assert gestor.modo._sujo is False
        observador.slotChangedObject(lev, "Model")
        assert gestor.modo._sujo is True

        # objecto de outro documento: não toca no modo actual
        gestor.modo._sujo = False
        observador.slotChangedObject(lev_outro, "Model")
        assert gestor.modo._sujo is False

        # mudança de documento activo: o modo reancora no novo
        observador.slotActivateDocument(outro)
        assert gestor.modo is not None
        assert gestor.modo.doc.Name == outro.Name
        # fecho do documento activo: o modo desliga até nova activação
        observador.slotDeletedDocument(outro)
        assert gestor.modo is None
    finally:
        hc.desligar_hover()
        FreeCAD.closeDocument(outro.Name)


def test_workbench_liga_e_desliga_o_hover(qapp, doc, dados):
    import freecad.topografia.init_gui as ig
    from freecad.topografia.gui import hover_codigo as hc

    _levantamento(doc, dados)
    wb = ig.TopografiaWorkbench()
    try:
        wb.Activated()
        assert hc._gestor is not None
        assert hc._gestor.modo is not None
        assert hc._gestor.modo.doc.Name == doc.Name
    finally:
        wb.Deactivated()
        hc.desligar_hover()
    assert hc._gestor.modo is None
