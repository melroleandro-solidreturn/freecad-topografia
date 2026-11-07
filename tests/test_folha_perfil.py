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


def test_folha_perfil_estrutura_vistas_sobrepostas(doc, vista):
    pagina = cria_folha_perfil(doc, vista)
    partes = _por_tipo(pagina, "TechDraw::DrawViewPart")
    assert len(partes) == 1
    parte = partes[0]
    assert parte.Source[0] is vista                    # Source é uma lista
    assert parte.Direction.y == -1.0 and parte.XDirection.x == 1.0

    drafts = _por_tipo(pagina, "TechDraw::DrawViewDraft")
    assert len(drafts) == 1
    etiquetas = drafts[0]
    assert etiquetas.Source is doc.getObject(f"Etiquetas_{vista.Name}")
    assert etiquetas.Scale == parte.Scale           # sobrepostas: mesma escala
    assert (etiquetas.X, etiquetas.Y) == (parte.X, parte.Y)

    legendas = _por_tipo(pagina, "TechDraw::DrawViewAnnotation")
    assert len(legendas) == 1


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
