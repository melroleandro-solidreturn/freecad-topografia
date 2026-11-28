# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes da folha TechDraw de planta (G2.3) — estrutura headless."""
from __future__ import annotations

import pytest

from freecad.topografia.gui.folha import _template_caminho, cria_folha, linhas_legenda
from freecad.topografia.objetos.curvas import CurvasDeNivel
from freecad.topografia.objetos.levantamento import Levantamento
from freecad.topografia.objetos.tin import TIN


@pytest.fixture()
def curvas(doc):
    lev = doc.addObject("Points::FeaturePython", "Levantamento")
    Levantamento(lev)
    modelo, k = {}, 0
    for i in range(11):
        for j in range(11):
            k += 1
            cod = "EIXO" if j == 5 else "DEM"
            modelo[str(k)] = {"Numero": str(k), "Codigo": cod,
                              "E": i * 5.0, "N": j * 5.0, "Z": (i + j) * 0.5}
    lev.Model = modelo
    doc.recompute()
    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev]
    doc.recompute()
    obj = doc.addObject("Part::FeaturePython", "Curvas")
    CurvasDeNivel(obj)
    obj.TIN = tin
    doc.recompute()
    return obj


def test_template_a3_existe_no_ambiente():
    assert _template_caminho() is not None


def test_legenda_agrupa_por_chave(curvas):
    linhas = linhas_legenda(curvas)
    texto = " | ".join(linhas)
    assert "Eixo: EIXO (11)" in texto          # EIXO casa EIX*
    assert "DEM" in texto                       # código sem chave → grupo próprio
    assert len(linhas) <= 14                    # limite + linha de continuação


def test_folha_estrutura_completa(doc, curvas):
    pagina = cria_folha(doc, curvas)
    assert pagina.TypeId == "TechDraw::DrawPage"
    assert pagina.Template is not None  # template A3 resolvido
    vista = [v for v in pagina.Views if v.TypeId == "TechDraw::DrawViewPart"][0]
    assert curvas in vista.Source
    assert vista.Direction.z == -1.0     # vista de topo
    # escala automática preenche a área útil (grelha 50×50 m → ~4,4)
    assert vista.Scale > 0
    assert min(340.0 / curvas.Shape.BoundBox.XLength,
               220.0 / curvas.Shape.BoundBox.YLength) == pytest.approx(vista.Scale)
    legenda = [v for v in pagina.Views
               if v.TypeId == "TechDraw::DrawViewAnnotation"][0]
    assert any("EIXO" in linha for linha in legenda.Text)
    doc.recompute()
    assert all(o.State == ["Up-to-date"] or "Touched" not in o.State
               for o in (pagina, vista, legenda))


def test_folha_inclui_as_vistas_dos_layers_de_pontos(doc, dados):
    from freecad.topografia.objetos.etiquetas_pontos import EtiquetasPontos

    lev = doc.addObject("Points::FeaturePython", "LevFolha")
    from freecad.topografia.objetos.levantamento import Levantamento
    Levantamento(lev)
    modelo, k = {}, 0
    for i in range(6):
        for j in range(6):
            k += 1
            modelo[str(k)] = {"Numero": str(k), "Codigo": "EIXO" if j == 3 else "DEM",
                              "E": i * 5.0, "N": j * 5.0, "Z": (i + j) * 0.5}
    lev.Model = modelo
    doc.recompute()
    tin = doc.addObject("Mesh::FeaturePython", "TIN2")
    TIN(tin)
    tin.Levantamentos = [lev]
    doc.recompute()
    curvas2 = doc.addObject("Part::FeaturePython", "Curvas2")
    CurvasDeNivel(curvas2)
    curvas2.TIN = tin
    doc.recompute()
    etp = doc.addObject("App::FeaturePython", "EtiquetasPontos")
    EtiquetasPontos(etp)
    etp.Levantamento = lev
    etp.Codigos = []
    doc.recompute()

    pagina = cria_folha(doc, curvas2)
    vistas_draft = [v for v in pagina.Views
                    if v.TypeId == "TechDraw::DrawViewDraft"]
    titulos = {v.Label for v in vistas_draft}
    assert "Pontos · nº" in titulos
    assert "Pontos · cota" in titulos
    assert "Pontos · descrição" in titulos
    for v in vistas_draft:
        assert v.Scale == pytest.approx(
            [x for x in pagina.Views if x.TypeId == "TechDraw::DrawViewPart"][0].Scale)
