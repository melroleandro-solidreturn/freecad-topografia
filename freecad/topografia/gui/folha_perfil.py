# SPDX-License-Identifier: LGPL-2.1-or-later
"""Folha TechDraw do perfil: vista, rótulos nativos e selo.

Criada a partir da VistaPerfil (perfil longitudinal com bandas de
dados, escala gráfica e tira de título). A Shape projecta-se com um
``DrawViewPart`` (vista de frente do plano X-Z, escala ajustada à área
útil do A3 — a folha 3D mantém a escala real).

Os rótulos entram como **anotações nativas** (``DrawViewAnnotation``)
posicionadas por mapeamento determinístico mundo→página: o
``DrawViewDraft`` do grupo de etiquetas não entrega os textos nesta
build (verificado em GUI offscreen — o SVG exportado saía sem nenhum
"PK"/cota/declive, embora a geometria chegasse), e as anotações são
nativas do TechDraw, aparecendo no PDF/SVG de certeza. Perda assumida
do *fallback*: os rótulos de declive saem horizontais (anotação não
roda). O PDF/SVG exporta na GUI (``TechDrawGui`` — indisponível em
consola; os testes headless validam a estrutura da página).
"""
from __future__ import annotations

import datetime
import os

from ..i18n import tr

_TEMPLATE = os.path.join(
    "Mod", "TechDraw", "Templates", "ISO", "A3_Landscape_ISO5457_minimal.svg")
_AREA_UTIL_MM = (340.0, 220.0)   # área de desenho aproximada num A3 paisagem
_CENTRO = (200.0, 130.0)         # posição das vistas na página
_TEXTO_PAGINA = 3.5              # mm do texto das anotações na página


def _template_caminho():
    import FreeCAD as App

    caminho = os.path.join(App.getResourceDir(), _TEMPLATE)
    return caminho if os.path.isfile(caminho) else None


def posicao_na_pagina(ponto, caixa, parte, cx, cz):
    """(x, y) de página para um ponto do plano da folha (puro).

    ``ponto``: (x, z) em coordenadas de documento; ``caixa``: BoundBox
    da Shape da vista (a DrawViewPart centra a bbox na sua posição);
    ``parte``: a vista TechDraw (Scale, X, Y); ``cx``/``cz``: centro da
    bbox. Vista de frente (Direction (0,−1,0), XDirection (1,0,0)):
    página X = mundo X, página Y = mundo Z (Y da página cresce para cima).
    """
    escala = float(parte.Scale)
    x0, y0 = float(parte.X), float(parte.Y)     # X/Y são Quantity (mm)
    return (x0 + (ponto[0] - cx) * escala,
            y0 + (ponto[1] - cz) * escala)


def cria_folha_perfil(doc, vista):
    """Cria a página A3 com a vista do perfil, rótulos e selo."""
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

    # rótulos: uma anotação nativa por etiqueta Draft da folha, com a
    # posição mapeada ao mesmo sítio da geometria projectada
    grupo = doc.getObject(f"Etiquetas_{vista.Name}")
    if grupo is not None and grupo.Group:
        cx = caixa.XMin + caixa.XLength / 2.0
        cz = caixa.ZMin + caixa.ZLength / 2.0
        for texto in grupo.Group:
            conteudo = list(texto.Text) if getattr(texto, "Text", None) else []
            if not conteudo:
                continue
            anot = doc.addObject("TechDraw::DrawViewAnnotation",
                                 "AnotPerfil")
            anot.Label = f"rot_{texto.Label}"   # evita colisão com o Draft
            anot.Text = conteudo
            anot.TextSize = _TEXTO_PAGINA
            pagina.addView(anot)               # DEPOIS de addView posiciona
            base = texto.Placement.Base
            anot.X, anot.Y = posicao_na_pagina(
                (base.x, base.z), caixa, vista_part, cx, cz)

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
    legenda.TextSize = _TEXTO_PAGINA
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
