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
