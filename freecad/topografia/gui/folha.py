# SPDX-License: LGPL-2.1-or-later
"""Folha TechDraw de planta: vista de topo das curvas + legenda de códigos.

Criada a partir do objecto de curvas (e da TIN/levantamentos por trás).
A escala é ajustada automaticamente ao A3. O PDF é exportado na GUI
(``TechDrawGui.exportPageAsPdf`` — indisponível em consola; os testes
headless validam a estrutura da página).
"""
from __future__ import annotations

import os

_TEMPLATE = os.path.join(
    "Mod", "TechDraw", "Templates", "ISO", "A3_Landscape_ISO5457_minimal.svg")
_AREA_UTIL_MM = (340.0, 220.0)   # área de desenho aproximada num A3 paisagem
_MAX_LINHAS_LEGENDA = 12


def _template_caminho():
    import FreeCAD as App

    caminho = os.path.join(App.getResourceDir(), _TEMPLATE)
    return caminho if os.path.isfile(caminho) else None


def linhas_legenda(curvas):
    """Linhas da legenda a partir dos códigos dos levantamentos da TIN."""
    from ..chaves import classifica

    contagem = {}
    tin = getattr(curvas, "TIN", None)
    for lev in getattr(tin, "Levantamentos", []) or []:
        for ponto in lev.Model.values():
            codigo = ponto.get("Codigo", "")
            if codigo:
                contagem[codigo] = contagem.get(codigo, 0) + 1
    if not contagem:
        return ["Sem códigos"]

    por_grupo = {}
    for codigo, n in contagem.items():
        por_grupo.setdefault(classifica(codigo)["grupo"], []).append((codigo, n))
    linhas = []
    for grupo in sorted(por_grupo):
        codigos = sorted(por_grupo[grupo], key=lambda cn: -cn[1])
        exemplo, total = codigos[0][0], sum(n for _, n in codigos)
        if len(codigos) == 1:
            linhas.append(f"{grupo}: {exemplo} ({total})")
        else:
            linhas.append(f"{grupo}: {len(codigos)} códigos, {total} pts "
                          f"(ex. {exemplo})")
    if len(linhas) > _MAX_LINHAS_LEGENDA:
        linhas = linhas[:_MAX_LINHAS_LEGENDA] + [
            f"… (+{len(linhas) - _MAX_LINHAS_LEGENDA})"]
    return linhas


def cria_folha(doc, curvas):
    """Cria a página, a vista de topo das curvas e a legenda; devolve a página."""
    import FreeCAD as App

    pagina = doc.addObject("TechDraw::DrawPage", "Folha")
    pagina.Label = "Planta de curvas"

    caminho_template = _template_caminho()
    if caminho_template:
        template = doc.addObject("TechDraw::DrawSVGTemplate", "Template")
        template.Template = caminho_template
        pagina.Template = template

    vista = doc.addObject("TechDraw::DrawViewPart", "VistaPlanta")
    vista.Label = "Planta"
    vista.Source = curvas
    vista.Direction = App.Vector(0, 0, -1)  # vista de topo
    caixa = curvas.Shape.BoundBox
    if caixa.XLength > 0 and caixa.YLength > 0:
        escala = min(_AREA_UTIL_MM[0] / (caixa.XLength * 1000.0),
                     _AREA_UTIL_MM[1] / (caixa.YLength * 1000.0))
        vista.Scale = max(round(escala, 6), 1e-6)
    vista.X, vista.Y = 200.0, 140.0
    pagina.addView(vista)

    legenda = doc.addObject("TechDraw::DrawViewAnnotation", "LegendaCodigos")
    legenda.Label = "Legenda de códigos"
    legenda.Text = linhas_legenda(curvas)
    legenda.TextSize = 3.5
    legenda.X, legenda.Y = 40.0, 285.0
    pagina.addView(legenda)

    doc.recompute()
    return pagina
