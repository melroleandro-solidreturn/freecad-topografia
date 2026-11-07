# SPDX-License-Identifier: LGPL-2.1-or-later
"""Folha TechDraw do perfil: vista + etiquetas sobrepostas e selo.

Criada a partir da VistaPerfil (perfil longitudinal com bandas de
dados, escala gráfica e tira de título). A Shape projecta-se com um
``DrawViewPart`` (vista de frente do plano X-Z) e as etiquetas Draft
num ``DrawViewDraft`` SOBREPOSTO — mesma escala e posição (o
DrawViewPart não desenha textos). A escala ajusta-se à área útil do
A3; o PDF/SVG exporta na GUI (``TechDrawGui.exportPageAsPdf`` —
indisponível em consola; os testes headless validam a estrutura).
"""
from __future__ import annotations

import datetime
import os

from ..i18n import tr

_TEMPLATE = os.path.join(
    "Mod", "TechDraw", "Templates", "ISO", "A3_Landscape_ISO5457_minimal.svg")
_AREA_UTIL_MM = (340.0, 220.0)   # área de desenho aproximada num A3 paisagem
_CENTRO = (200.0, 130.0)         # posição das vistas na página


def _template_caminho():
    import FreeCAD as App

    caminho = os.path.join(App.getResourceDir(), _TEMPLATE)
    return caminho if os.path.isfile(caminho) else None


def cria_folha_perfil(doc, vista):
    """Cria a página A3 com a vista do perfil, etiquetas e selo."""
    import FreeCAD as App

    pagina = doc.addObject("TechDraw::DrawPage", "FolhaPerfil")
    pagina.Label = "Perfil longitudinal"
    try:
        pagina.KeepUpdated = True  # sem isto as vistas não calculam fora da GUI interactiva
    except Exception:
        pass

    caminho_template = _template_caminho()
    if caminho_template:
        template = doc.addObject("TechDraw::DrawSVGTemplate",
                                 "TemplatePerfil")
        template.Template = caminho_template
        pagina.Template = template

    caixa = vista.Shape.BoundBox
    escala = 1.0
    if caixa.XLength > 0 and caixa.ZLength > 0:
        # BoundBox em unidades internas (mm); a folha 3D tem escala real,
        # a página ajusta-se ao A3
        escala = max(round(min(_AREA_UTIL_MM[0] / caixa.XLength,
                               _AREA_UTIL_MM[1] / caixa.ZLength), 6), 1e-6)

    vista_part = doc.addObject("TechDraw::DrawViewPart", "VistaPerfilFolha")
    vista_part.Label = "Perfil"
    vista_part.Source = vista
    vista_part.Direction = App.Vector(0, -1, 0)   # vista de frente (plano X-Z)
    vista_part.XDirection = App.Vector(1, 0, 0)   # estações da esq. p/ dir.
    if escala != 1.0:
        vista_part.ScaleType = "Custom"           # sem isto, Scale é ignorado
        vista_part.Scale = escala
    vista_part.X, vista_part.Y = _CENTRO
    pagina.addView(vista_part)

    # etiquetas Draft sobrepostas: mesma escala e posição da vista Part
    grupo = doc.getObject(f"Etiquetas_{vista.Name}")
    if grupo is not None and grupo.Group:
        vista_et = doc.addObject("TechDraw::DrawViewDraft", "EtiquetasPerfil")
        vista_et.Label = "Etiquetas do perfil"
        vista_et.Source = grupo
        vista_et.Direction = App.Vector(0, -1, 0)
        vista_et.ScaleType = "Custom"
        vista_et.Scale = vista_part.Scale
        try:
            vista_et.FontSize = 3.5               # mm, à escala da página
        except Exception:
            pass
        vista_et.X, vista_et.Y = _CENTRO
        pagina.addView(vista_et)

    # selo do template (campos editáveis ISO)
    try:
        template_obj = pagina.Template
        textos = dict(template_obj.EditableTexts)
        alinhamento = getattr(
            getattr(getattr(vista, "Perfil", None), "Polilinha", None),
            "Label", "")
        if "title" in textos:
            textos["title"] = doc.Label
        if "drawing_number" in textos:
            textos["drawing_number"] = alinhamento
        if "date_of_issue" in textos:
            textos["date_of_issue"] = datetime.date.today().isoformat()
        if "scale" in textos:
            textos["scale"] = f"1:{max(round(1.0 / vista_part.Scale), 1)}"
        if "creator" in textos:
            textos["creator"] = "Topografia"
        template_obj.EditableTexts = textos
    except Exception:
        pass

    legenda = doc.addObject("TechDraw::DrawViewAnnotation", "LegendaPerfil")
    legenda.Label = "Legenda"
    legenda.Text = [tr("Existing ground — longitudinal profile")]
    legenda.TextSize = 3.5
    pagina.addView(legenda)
    legenda.X, legenda.Y = 45.0, 272.0  # DEPOIS de addView (senão repõe)

    doc.recompute()
    return pagina


def exporta_pdf(pagina, caminho: str) -> bool:
    """Exporta a página em PDF vetorial (só GUI — em consola devolve False)."""
    try:
        import TechDrawGui
    except ImportError:
        import FreeCAD as App

        App.Console.PrintWarning(
            tr("[Topografia] PDF export requires the GUI "
               "(open the sheet in FreeCAD)") + "\n")
        return False
    TechDrawGui.exportPageAsPdf(pagina, caminho)
    return True


def exporta_svg(pagina, caminho: str) -> bool:
    """Exporta a página em SVG (só GUI — em consola devolve False)."""
    try:
        import TechDrawGui
    except ImportError:
        import FreeCAD as App

        App.Console.PrintWarning(
            tr("[Topografia] SVG export requires the GUI "
               "(open the sheet in FreeCAD)") + "\n")
        return False
    TechDrawGui.exportPageAsSvg(pagina, caminho)
    return True
