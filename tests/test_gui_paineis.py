# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes dos painéis de tarefa da GUI (Qt offscreen, FreeCADCmd).

Os painéis são instanciados directamente (sem diálogo do FreeCAD) e os
botões substituídos por chamadas aos métodos; os diálogos de ficheiro são
evitados passando caminhos explícitos.
"""
from __future__ import annotations

import os

import pytest

from freecad.topografia.gui.exportar_landxml import (
    e_exportavel,
    exportar_seleccao,
    nome_ficheiro,
)
from freecad.topografia.gui.painel_importacao import PainelImportacao
from freecad.topografia.gui.painel_perfil import PainelPerfil
from freecad.topografia.gui.painel_terraplenagem import (
    PainelTerraplenagem,
    candidatos,
)
from freecad.topografia.gui.painel_tin import PainelTIN, codigos_dos
from freecad.topografia.i18n import tr

AMOSTRA = "levantamento_ptpt_v2.csv"


def _amostra(dados):
    return str(dados / AMOSTRA)


def _levantamento(doc, dados):
    from freecad.topografia.objetos.levantamento import importar

    lev, _ = importar(_amostra(dados), doc)
    return lev


def _tin(doc, lev):
    from freecad.topografia.objetos.tin import TIN

    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev]
    doc.recompute()
    return tin


# ------------------------------------------------------------------- i18n
def test_tr_sem_traducao_devolve_a_chave():
    assert tr("Preview") == "Preview"
    assert tr("No file selected") == "No file selected"


def test_icones_dos_comandos_e_da_workbench_existem(qapp):
    import freecad.topografia.init_gui as ig

    for classe in (ig.CmdImportarLevantamento, ig.CmdCriarTIN,
                   ig.CmdCurvasDeNivel, ig.CmdTerraplenagem,
                   ig.CmdExportarLandXML):
        pixmap = classe().GetResources()["Pixmap"]
        assert os.path.isfile(pixmap), pixmap
    assert os.path.isfile(ig.TopografiaWorkbench.Icon)


# --------------------------------------------------------- painel importação
def test_importacao_preview_mostra_mapeamento_e_contagens_ptpt(qapp, doc, dados):
    painel = PainelImportacao()
    painel.adicionar_ficheiros([_amostra(dados)])
    info = painel.rotulo_info.text()
    assert "89 points" in info and "0 rejected rows" in info
    assert "';'" in info and "','" in info  # delimitador e decimal detectados
    assert "{'numero': 0, 'codigo': 1, 'x': 2, 'y': 3, 'z': 4}" in info
    assert painel.tabela.rowCount() == 50  # limite de pré-visualização
    assert painel.tabela.item(0, 0).text() == "P001"


def test_importacao_override_do_delimitador_rele_a_preview(qapp, doc, dados):
    painel = PainelImportacao()
    painel.adicionar_ficheiros([_amostra(dados)])
    painel.combo_delimitador.setCurrentText(",")
    assert "0 points" in painel.rotulo_info.text()
    painel.combo_delimitador.setCurrentText(";")
    assert "89 points" in painel.rotulo_info.text()


def test_importacao_rejeicoes_visiveis_antes_de_aceitar(qapp, doc, dados, tmp_path):
    lixo = tmp_path / "lixo.csv"
    lixo.write_text(
        "ponto;codigo;X;Y;cota\nA;EIX;1;2;3\nB;EIX;xx;4;5\nC;;7;8\n",
        encoding="utf-8")
    painel = PainelImportacao()
    painel.adicionar_ficheiros([str(lixo)])
    rejeicoes = painel.rotulo_rejeicoes.text()
    assert "Rejected rows (2)" in rejeicoes
    assert "line 3" in rejeicoes and "line 4" in rejeicoes
    assert "valor não numérico" in rejeicoes
    assert painel.tabela.rowCount() == 1  # só o ponto A


def test_importacao_accept_cria_levantamentos_com_rejeitadas(qapp, doc, dados, tmp_path):
    lixo = tmp_path / "lixo.csv"
    lixo.write_text(
        "ponto;codigo;X;Y;cota\nA;EIX;1;2;3\nB;EIX;xx;4;5\n", encoding="utf-8")
    painel = PainelImportacao()
    painel.adicionar_ficheiros([_amostra(dados), str(lixo)])
    assert painel.accept() is True
    levs = [o for o in doc.Objects
            if getattr(getattr(o, "Proxy", None), "Type", "") ==
            "Topografia::Levantamento"]
    assert len(levs) == 2
    por_label = {o.Label: o for o in levs}
    assert len(por_label["levantamento_ptpt_v2"].Model) == 89
    assert len(por_label["levantamento_ptpt_v2"].Rejeitadas) == 0
    assert len(por_label["lixo"].Model) == 1
    assert len(por_label["lixo"].Rejeitadas) == 1


def test_importacao_ficheiro_desaparecido_nao_rebenta(qapp, doc, tmp_path):
    painel = PainelImportacao()
    painel.adicionar_ficheiros([str(tmp_path / "nao_existe.csv")])
    assert "nao_existe.csv" in painel.rotulo_info.text()
    assert painel.accept() is False  # nada importável, sem excepção


def test_importacao_clique_nos_botoes_add_e_remove(qapp, doc, dados, monkeypatch):
    """clicked() passa um bool ao slot — reproduz o crash relatado na GUI."""
    import PySide.QtWidgets as _QW

    class _Dialogo:
        @staticmethod
        def getOpenFileNames(*a, **k):
            return ([_amostra(dados)], "")

    monkeypatch.setattr(_QW, "QFileDialog", _Dialogo)
    painel = PainelImportacao()
    painel.botao_adicionar.click()  # emite clicked(False)
    assert painel.lista.count() == 1
    assert "89 points" in painel.rotulo_info.text()
    painel.lista.item(0).setSelected(True)
    painel.botao_remover.click()
    assert painel.lista.count() == 0


# ------------------------------------------------------------------ painel TIN
def test_tin_codigos_dos_e_precodigo_por_chaves(qapp, doc, dados):
    lev = _levantamento(doc, dados)
    assert codigos_dos([lev])["EIX"] == 11
    painel = PainelTIN(doc)
    from PySide import QtCore

    painel.lista.item(0).setCheckState(QtCore.Qt.Checked)
    marcados = sorted(c for c, cx in painel.caixas_codigo.items() if cx.isChecked())
    desmarcados = sorted(c for c, cx in painel.caixas_codigo.items()
                         if not cx.isChecked())
    assert marcados == ["EIX", "EP_D", "EP_E", "LE_D", "LE_E", "TAL_D", "TAL_E"]
    assert desmarcados == ["ARV", "CER", "GRE", "MURO"]


def test_tin_accept_impoe_breaklines_escolhidas(qapp, doc, dados):
    lev = _levantamento(doc, dados)
    painel = PainelTIN(doc)
    from PySide import QtCore

    painel.lista.item(0).setCheckState(QtCore.Qt.Checked)
    painel.caixas_codigo["MURO"].setChecked(True)  # acrescento manual
    painel.caixas_codigo["TAL_D"].setChecked(False)
    assert painel.accept() is True
    tin = [o for o in doc.Objects if hasattr(o, "ModeloTIN") and o.ModeloTIN][0]
    assert sorted(tin.CodigosBreakline) == [
        "EIX", "EP_D", "EP_E", "LE_D", "LE_E", "MURO", "TAL_E"]
    assert len(tin.ModeloTIN["arestas_impostas"]) > 0


# ---------------------------------------------------------- exportação LandXML
def test_export_landxml_multi_seleccao_gera_ficheiros_distintos(doc, dados, tmp_path):
    lev = _levantamento(doc, dados)
    tin = _tin(doc, lev)
    base = tmp_path / "exp"
    mensagens, erros = exportar_seleccao(str(base), [tin, lev])
    assert not erros and len(mensagens) == 2
    f_tin = tmp_path / "exp_TIN_tin.landxml"
    f_pts = tmp_path / "exp_Levantamento_pontos.landxml"
    assert f_tin.exists() and f_tin.stat().st_size > 0
    assert f_pts.exists() and f_pts.stat().st_size > 0
    assert "155 triangles" in mensagens[0] or "triangles" in mensagens[0]


def test_export_nome_ficheiro_saneia_o_rotulo(doc, dados):
    lev = _levantamento(doc, dados)
    lev.Label = "Lev campo 1 (2026)"
    nome = nome_ficheiro("/tmp/exp", lev)
    assert " " not in nome and "(" not in nome
    assert nome.endswith("_pontos.landxml")
    assert e_exportavel(lev) == "pontos"


# -------------------------------------------------------- painel terraplenagem
def test_terraplenagem_varredura_detecta_o_trio_por_propriedades(qapp, doc):
    t = doc.addObject("Mesh::FeaturePython", "T")
    t.addProperty("App::PropertyPythonObject", "ModeloTIN", "T", "").ModeloTIN = {}
    a = doc.addObject("App::FeaturePython", "A")
    a.addProperty("App::PropertyString", "AlignmentId", "A", "")
    a.addProperty("App::PropertyVectorList", "IPPoints", "A", "")
    p = doc.addObject("App::FeaturePython", "P")
    p.addProperty("App::PropertyString", "ProfileKind", "P", "")
    doc.recompute()
    tins, alinhamentos, perfis = candidatos(doc)
    assert [o.Name for o in tins] == ["T"]
    assert [o.Name for o in alinhamentos] == ["A"]
    assert [o.Name for o in perfis] == ["P"]


def test_terraplenagem_accept_cria_e_exporta_csv_e_png(qapp, doc, dados, tmp_path):
    pytest.importorskip(
        "freecad.Corridor_Road.v1.objects.obj_alignment",
        reason="CorridorRoad não disponível")
    import FreeCAD as App
    from freecad.Corridor_Road.objects.obj_project import (
        CorridorRoadProject,
        ensure_project_tree,
    )
    from freecad.Corridor_Road.v1.objects.obj_alignment import (
        create_sample_v1_alignment,
    )
    from freecad.Corridor_Road.v1.objects.obj_profile import create_sample_v1_profile

    lev = _levantamento(doc, dados)
    tin = _tin(doc, lev)
    project = doc.addObject("App::FeaturePython", "CorridorRoadProject")
    CorridorRoadProject(project)
    ensure_project_tree(project, include_references=False)
    alignment = create_sample_v1_alignment(doc, project=project)
    alignment.AlignmentId = "alignment:main"
    alignment.ElementIds = ["alignment:main:tangent:1"]
    alignment.ElementKinds = ["tangent"]
    alignment.StationStarts = [0.0]
    alignment.StationEnds = [400.0]
    alignment.ElementLengths = [400.0]
    alignment.XValueRows = ["0.0,400.0"]
    alignment.YValueRows = ["0.0,0.0"]
    alignment.IPPoints = [App.Vector(0, 0, 0), App.Vector(400, 0, 0)]
    alignment.TotalLength = 400.0
    doc.recompute()
    profile = create_sample_v1_profile(doc, project=project, alignment=alignment)
    doc.recompute()

    painel = PainelTerraplenagem(doc)
    assert painel.combo_tin.count() >= 1
    assert painel.combo_alinhamento.count() >= 1
    assert painel.combo_perfil.count() >= 1
    painel.combo_tin.setCurrentIndex(0)
    painel.combo_alinhamento.setCurrentIndex(0)
    painel.combo_perfil.setCurrentIndex(0)
    assert painel.criar() is True
    assert "estações=" in painel.objecto_criado.Estatisticas
    f_csv = tmp_path / "terr.csv"
    f_png = tmp_path / "terr.png"
    assert painel.exportar_csv(str(f_csv)) is True
    assert painel.exportar_grafico(str(f_png)) is True
    assert f_csv.exists() and f_csv.stat().st_size > 0
    assert f_png.exists() and f_png.stat().st_size > 0


def test_tin_precodigo_com_amostra_pnezd(qapp, doc, dados):
    from freecad.topografia.objetos.levantamento import importar

    importar(str(dados / "levantamento_pnezd.csv"), doc)
    painel = PainelTIN(doc)
    from PySide import QtCore

    painel.lista.item(0).setCheckState(QtCore.Qt.Checked)
    marcados = sorted(c for c, cx in painel.caixas_codigo.items() if cx.isChecked())
    assert marcados == ["BERMA_DIR", "BERMA_ESQ", "EIXO",
                        "LANCIL_DIR", "LANCIL_ESQ"]


def test_viewprovider_curvas_importavel_e_tolera_dummy(qapp):
    from freecad.topografia.gui.vistas import ViewProviderCurvas, aplica_estilo_curvas

    class _V:
        pass  # sem LineWidth/LineColor

    aplica_estilo_curvas(_V())  # não levanta fora da GUI
    assert ViewProviderCurvas.getDefaultDisplayMode(None) == "Default"


# ------------------------------------------------------------- painel perfil
def _polilinha_eixo(doc, lev):
    from freecad.topografia.objetos.polilinha import criar_polilinha

    eixo = ["1", "8", "15", "22", "29", "36", "43", "50", "57", "64", "71"]
    return criar_polilinha(doc, [(lev.Name, c, "v") for c in eixo])


def test_perfil_varredura_encontra_polilinha_e_tin(qapp, doc, dados):
    from freecad.topografia.gui.painel_perfil import candidatos as cand_perfil

    lev = _levantamento(doc, dados)
    tin = _tin(doc, lev)
    polilinha = _polilinha_eixo(doc, lev)
    doc.recompute()
    polilinhas, tins = cand_perfil(doc)
    assert [o.Name for o in polilinhas] == [polilinha.Name]
    assert [o.Name for o in tins] == [tin.Name]


def test_perfil_painel_cria_perfil_e_vista(qapp, doc, dados):
    lev = _levantamento(doc, dados)
    _tin(doc, lev)
    _polilinha_eixo(doc, lev)
    doc.recompute()
    painel = PainelPerfil(doc)
    assert painel.combo_polilinha.count() == 1
    assert painel.combo_tin.count() == 1
    assert painel.campo_intervalo.value() == 10.0

    assert painel.criar() is True
    perfil = painel.objecto_criado
    assert getattr(perfil.Proxy, "Type", "") == "Topografia::Perfil"
    assert "estacoes=" in perfil.Estatisticas
    vista = painel.vista_criada
    assert vista is not None and "folha" in vista.Resumo

    # sem a vista pedida, só o perfil é criado
    painel.caixa_vista.setChecked(False)
    assert painel.campo_escala.isEnabled() is False
    assert painel.criar() is True
    segunda = painel.objecto_criado
    assert segunda is not perfil and segunda.Label == "PERF2"
    painel.objecto_criado = None
    painel.caixa_vista.setChecked(True)
    assert painel.campo_escala.isEnabled() is True
    assert painel.accept() is True


def test_perfil_sem_entradas_avisa_e_nao_cria(qapp, doc):
    painel = PainelPerfil(doc)
    assert painel.rotulo_aviso.text() != ""
    assert painel.criar() is False
    assert painel.objecto_criado is None
    assert painel.accept() is False


def test_perfil_posicao_pre_definida_e_aplicada(qapp, doc, dados):
    lev = _levantamento(doc, dados)
    tin = _tin(doc, lev)
    _polilinha_eixo(doc, lev)
    doc.recompute()
    painel = PainelPerfil(doc)
    bb = tin.Mesh.BoundBox
    assert painel.campo_escala.value() == pytest.approx(1.0)  # 1:1 por defeito
    painel.campo_escala.setValue(1.0)            # mínimo aceito (antes 100)
    assert painel.campo_escala.value() == pytest.approx(1.0)
    assert painel.pos_x.value() == pytest.approx(bb.XMin)
    assert painel.pos_y.value() == pytest.approx(
        bb.YMin - (bb.YLength + 50.0))
    assert painel.pos_z.value() == pytest.approx(0.0)   # folha deitada

    painel.pos_y.setValue(-123.0)                # edição manual
    painel._preenche_posicao()                   # já não repõe
    assert painel.pos_y.value() == pytest.approx(-123.0)

    assert painel.criar() is True
    vista = painel.vista_criada
    assert vista.Posicao.x == pytest.approx(bb.XMin)
    assert vista.Posicao.y == pytest.approx(-123.0)
    assert vista.Posicao.z == pytest.approx(0.0)


# ------------------------------------------------- posição via cursor (R8)
def test_ponto_no_plano_z_raios_canonicos():
    from freecad.topografia.gui.painel_perfil import ponto_no_plano_z

    # raio oblíquo: origem (0, 5, 10), direção (1, -2, -4) → z=0 em t=2.5
    ponto = ponto_no_plano_z((0.0, 5.0, 10.0), (1.0, -2.0, -4.0), 0.0)
    assert ponto == pytest.approx((2.5, 0.0, 0.0))
    assert ponto_no_plano_z((0, 0, 5), (1.0, 0.0, 0.0), 0.0) is None  # paralelo
    assert ponto_no_plano_z((0, 0, -1), (0.0, 0.0, -1.0), 0.0) is None  # atrás


def test_ponto_do_hit_no_triangulo():
    from freecad.topografia.gui.painel_perfil import ponto_do_hit

    vertices = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)]
    triangulos = [(0, 1, 2)]
    ponto = ponto_do_hit(vertices, triangulos, 0,
                         (0.5, -1.0, 0.2), (0.0, 1.0, 0.0))
    assert ponto == pytest.approx((0.5, 0.0, 0.2))
    # fora do triângulo (u+v > 1): o índice não revalida → None
    assert ponto_do_hit(vertices, triangulos, 0,
                        (0.9, -1.0, 0.9), (0.0, 1.0, 0.0)) is None


def test_painel_botao_captura_headless_e_aplica_ponto(qapp, doc, dados):
    lev = _levantamento(doc, dados)
    _tin(doc, lev)
    _polilinha_eixo(doc, lev)
    doc.recompute()
    painel = PainelPerfil(doc)
    assert painel.botao_captura.isEnabled()

    painel._inicia_captura()          # headless: sem vista → aviso, sem modo
    assert painel.modo is None
    assert painel.botao_captura.isEnabled()
    assert painel.rotulo_aviso.text() != ""

    # o ponto «capturado» chega pelos campos (a folha fica a z=0)
    painel._aplica_ponto((12.0, -34.0, 5.0))
    assert painel.pos_x.value() == pytest.approx(12.0)
    assert painel.pos_y.value() == pytest.approx(-34.0)
    assert painel.pos_z.value() == pytest.approx(0.0)
    assert painel.criar() is True
    assert painel.vista_criada.Posicao.x == pytest.approx(12.0)
    assert painel.vista_criada.Posicao.y == pytest.approx(-34.0)
    assert painel.vista_criada.Posicao.z == pytest.approx(0.0)
