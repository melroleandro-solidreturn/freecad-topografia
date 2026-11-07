# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes da folha TechDraw do perfil (estrutura e selo; o PDF exporta
só na GUI)."""
from __future__ import annotations

import pytest

from freecad.topografia.gui.folha_perfil import cria_folha_perfil, exporta_pdf
from freecad.topografia.objetos.levantamento import importar
from freecad.topografia.objetos.perfil import criar_perfil
from freecad.topografia.objetos.polilinha import criar_polilinha
from freecad.topografia.objetos.tin import TIN
from freecad.topografia.objetos.vista_perfil import criar_vista

EIXO = ["1", "8", "15", "22", "29", "36", "43", "50", "57", "64", "71"]


@pytest.fixture()
def vista(doc, dados):
    lev, _ = importar(str(dados / "levantamento_ptpt_v2.csv"), doc)
    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev]
    polilinha = criar_polilinha(doc, [(lev.Name, c, "v") for c in EIXO])
    perfil = criar_perfil(doc, polilinha, tin, intervalo=10.0)
    doc.recompute()
    v = criar_vista(doc, perfil)
    doc.recompute()
    return v


def _por_tipo(pagina, tipo):
    return [o for o in pagina.Views if o.isDerivedFrom(tipo)]


def test_folha_perfil_estrutura_rotulos_nativos(doc, vista):
    """Os rótulos entram como anotações nativas posicionadas (o
    DrawViewDraft não entrega os textos nesta build — verificado em GUI
    offscreen: o SVG exportado saía sem nenhum texto da folha)."""
    from freecad.topografia.gui.folha_perfil import posicao_na_pagina

    grupo = doc.getObject(f"Etiquetas_{vista.Name}")
    pagina = cria_folha_perfil(doc, vista)
    partes = _por_tipo(pagina, "TechDraw::DrawViewPart")
    assert len(partes) == 1
    parte = partes[0]
    assert parte.Source[0] is vista                    # Source é uma lista
    assert parte.Direction.y == -1.0 and parte.XDirection.x == 1.0

    assert _por_tipo(pagina, "TechDraw::DrawViewDraft") == []

    anots = {a.Label: a for a in
             _por_tipo(pagina, "TechDraw::DrawViewAnnotation")
             if a.Label != "Legenda"}
    assert len(anots) == len(grupo.Group)              # uma por etiqueta
    assert "rot_estacao_PK 0+000" in anots
    assert anots["rot_estacao_PK 0+000"].Text == ["PK 0+000"]
    assert any(label.startswith("rot_banda_declive_") for label in anots)

    # posicionamento: a anotação cai no sítio da etiqueta projectada
    etiqueta = [t for t in grupo.Group if t.Label == "estacao_PK 0+000"][0]
    caixa = vista.Shape.BoundBox
    cx, cz = caixa.XMin + caixa.XLength / 2, caixa.ZMin + caixa.ZLength / 2
    base = etiqueta.Placement.Base
    esperado = posicao_na_pagina((base.x, base.z), caixa, parte, cx, cz)
    obtido = anots["rot_estacao_PK 0+000"]
    assert float(obtido.X) == pytest.approx(esperado[0], abs=1e-3)
    assert float(obtido.Y) == pytest.approx(esperado[1], abs=1e-3)


def test_folha_perfil_selo_preenchido(doc, vista):
    pagina = cria_folha_perfil(doc, vista)
    textos = dict(pagina.Template.EditableTexts)
    assert textos["title"] == doc.Label
    assert textos["drawing_number"] == "PL1"        # Label da polilinha
    assert textos["date_of_issue"]
    assert textos["scale"].startswith("1:")


def test_folha_perfil_escala_cabe_no_a3(doc, vista):
    pagina = cria_folha_perfil(doc, vista)
    parte = _por_tipo(pagina, "TechDraw::DrawViewPart")[0]
    caixa = vista.Shape.BoundBox
    assert parte.Scale * caixa.XLength <= 340.0 + 1e-6
    assert parte.Scale * caixa.ZLength <= 220.0 + 1e-6


def test_exporta_pdf_indisponivel_em_consola(doc, vista, tmp_path):
    pagina = cria_folha_perfil(doc, vista)
    saida = tmp_path / "perfil.pdf"
    assert exporta_pdf(pagina, str(saida)) is False
