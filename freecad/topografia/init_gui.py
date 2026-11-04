# SPDX-License-Identifier: LGPL-2.1-or-later
"""GUI do addon Topografia: workbench e comandos.

Só é carregado na GUI; todo o cálculo vive no pacote aplicacional
(``freecad.topografia``) e é testável em FreeCADCmd.
"""
import os

import FreeCAD as App
import FreeCADGui as Gui

from freecad.topografia.i18n import tr

RAIZ = os.path.dirname(__file__)  # módulo normal: __file__ é fiável


def _doc():
    return App.ActiveDocument or App.newDocument("Topografia")


def _abre_painel(painel):
    """Abre um task panel, substituindo o activo ("Active task dialog found").

    O FreeCAD só permite um diálogo de tarefa; sem isto, usar outro comando
    com um painel aberto rebenta em vez de o substituir.
    """
    try:
        if Gui.Control.activeDialog() is not None:
            Gui.Control.closeDialog()
    except Exception:
        pass
    Gui.Control.showDialog(painel)


class CmdImportarLevantamento:
    """Importa CSV de pontos (ponto;codigo;X;Y;cota) com delimitador/decimal automáticos."""

    def GetResources(self):
        return {
            "MenuText": tr("Import survey (CSV)"),
            "ToolTip": tr("Import coded survey points (CSV/TXT); creates a Levantamento object"),
            "Pixmap": os.path.join(RAIZ, "resources", "icons", "levantamento.svg"),
            "Accel": "T,L",
        }

    def IsActive(self):
        return True

    def Activated(self):
        from freecad.topografia.gui.painel_importacao import PainelImportacao

        _abre_painel(PainelImportacao())


class CmdCriarTIN:
    """Cria a TIN (Delaunay com breaklines) a partir dos levantamentos seleccionados."""

    def GetResources(self):
        return {
            "MenuText": tr("Create terrain TIN"),
            "ToolTip": tr("Delaunay triangulation with breaklines by code"),
            "Pixmap": os.path.join(RAIZ, "resources", "icons", "tin.svg"),
        }

    def IsActive(self):
        return True

    def Activated(self):
        from freecad.topografia.gui.painel_tin import PainelTIN

        _abre_painel(PainelTIN())


class CmdCurvasDeNivel:
    """Curvas de nível paramétricas sobre a TIN seleccionada."""

    def GetResources(self):
        return {
            "MenuText": tr("Contour lines"),
            "ToolTip": tr("Parametric major/minor contours over the TIN"),
            "Pixmap": os.path.join(RAIZ, "resources", "icons", "curvas.svg"),
        }

    def IsActive(self):
        sel = Gui.Selection.getSelection()
        return len(sel) == 1 and hasattr(sel[0], "Mesh")

    def Activated(self):
        from freecad.topografia.objetos.curvas import CurvasDeNivel

        doc = _doc()
        obj = doc.addObject("Part::FeaturePython", "Curvas")
        CurvasDeNivel(obj)
        obj.TIN = Gui.Selection.getSelection()[0]
        if obj.ViewObject is not None:  # só em GUI
            from freecad.topografia.gui.vistas import (
                ViewProviderCurvas,
                aplica_estilo_curvas,
            )

            ViewProviderCurvas(obj.ViewObject)
            aplica_estilo_curvas(obj.ViewObject)
        doc.recompute()
        App.Console.PrintMessage(f"[Topografia] {obj.Resumo}\n")


class CmdEtiquetasCurvas:
    """Etiquetas de cota paramétricas nas curvas principais."""

    def GetResources(self):
        return {
            "MenuText": tr("Contour labels"),
            "ToolTip": tr("Elevation labels on major contours (parametric, regenerate with the interval)"),
            "Pixmap": os.path.join(RAIZ, "resources", "icons", "curvas.svg"),
        }

    def IsActive(self):
        sel = Gui.Selection.getSelection()
        return len(sel) == 1 and getattr(
            getattr(sel[0], "Proxy", None), "Type", "") == "Topografia::CurvasDeNivel"

    def Activated(self):
        from freecad.topografia.objetos.etiquetas_curvas import EtiquetasCurvas

        curvas = Gui.Selection.getSelection()[0]
        doc = _doc()
        obj = doc.addObject("App::FeaturePython", "EtiquetasCurvas")
        EtiquetasCurvas(obj)
        obj.Curvas = curvas
        doc.recompute()
        App.Console.PrintMessage(
            f"[Topografia] etiquetas: {len(curvas.Niveis)} "
            f"{tr('major contours labelled')}\n")


class CmdFolhaPlanta:
    """Folha TechDraw A3 com a planta de curvas e legenda de códigos."""

    def GetResources(self):
        return {
            "MenuText": tr("Plan sheet (TechDraw)"),
            "ToolTip": tr("A3 page with the top view of the contours and a code legend"),
            "Pixmap": os.path.join(RAIZ, "resources", "icons", "curvas.svg"),
        }

    def IsActive(self):
        sel = Gui.Selection.getSelection()
        return len(sel) == 1 and getattr(
            getattr(sel[0], "Proxy", None), "Type", "") == "Topografia::CurvasDeNivel"

    def Activated(self):
        from freecad.topografia.gui.folha import cria_folha

        pagina = cria_folha(_doc(), Gui.Selection.getSelection()[0])
        App.Console.PrintMessage(
            f"[Topografia] folha: {pagina.Label} "
            f"({len(pagina.Views)} {tr('views')})\n")


class CmdEditarPontos:
    """Tabela editável dos pontos de um Levantamento."""

    def GetResources(self):
        return {
            "MenuText": tr("Edit points"),
            "ToolTip": tr("Filter, inspect and edit survey points (code, coordinates)"),
            "Pixmap": os.path.join(RAIZ, "resources", "icons", "levantamento.svg"),
        }

    def IsActive(self):
        sel = Gui.Selection.getSelection()
        return len(sel) == 1 and getattr(
            getattr(sel[0], "Proxy", None), "Type", "") == "Topografia::Levantamento"

    def Activated(self):
        from freecad.topografia.gui.painel_editar_pontos import PainelEditarPontos

        _abre_painel(PainelEditarPontos(Gui.Selection.getSelection()[0]))


class CmdEtiquetasPontos:
    """Número, cota e descrição de cada ponto, em layers independentes."""

    def GetResources(self):
        return {
            "MenuText": tr("Point labels"),
            "ToolTip": tr("Number, elevation and code of each point on separate Draft layers (justified, no overlap)"),
            "Pixmap": os.path.join(RAIZ, "resources", "icons", "levantamento.svg"),
        }

    def IsActive(self):
        sel = Gui.Selection.getSelection()
        return len(sel) == 1 and getattr(
            getattr(sel[0], "Proxy", None), "Type", "") == "Topografia::Levantamento"

    def Activated(self):
        from freecad.topografia.objetos.etiquetas_pontos import EtiquetasPontos

        lev = Gui.Selection.getSelection()[0]
        doc = _doc()
        obj = doc.addObject("App::FeaturePython", "EtiquetasPontos")
        EtiquetasPontos(obj)
        obj.Levantamento = lev
        doc.recompute()
        App.Console.PrintMessage(
            f"[Topografia] etiquetas de pontos: {len(obj.LayerNomes)} "
            f"{tr('layers created')}\n")


class CmdTerraplenagem:
    """Volumes corte/aterro por estações (requer Alinhamento+Perfil do CorridorRoad)."""

    def GetResources(self):
        return {
            "MenuText": tr("Earthworks (volumes and mass haul)"),
            "ToolTip": tr("Cut/fill by average end area with slope-to-terrain daylight"),
            "Pixmap": os.path.join(RAIZ, "resources", "icons", "terras.svg"),
        }

    def IsActive(self):
        return True

    def Activated(self):
        from freecad.topografia.gui.painel_terraplenagem import PainelTerraplenagem

        _abre_painel(PainelTerraplenagem())


class CmdExportarLandXML:
    """Exporta a TIN e os pontos seleccionados para LandXML 1.2."""

    def GetResources(self):
        return {
            "MenuText": tr("Export LandXML"),
            "ToolTip": tr("TIN surface and/or points as LandXML 1.2 (Civil 3D)"),
            "Pixmap": os.path.join(RAIZ, "resources", "icons", "landxml.svg"),
        }

    def IsActive(self):
        return bool(Gui.Selection.getSelection())

    def Activated(self):
        from PySide import QtWidgets

        from freecad.topografia.gui.exportar_landxml import e_exportavel, exportar_seleccao

        objectos = [o for o in Gui.Selection.getSelection() if e_exportavel(o)]
        if not objectos:
            App.Console.PrintWarning(
                tr("[Topografia] select a TIN or a survey") + "\n")
            return
        titulo = ("Export LandXML" if len(objectos) == 1
                  else "Export LandXML (one file per object)")
        base, _ = QtWidgets.QFileDialog.getSaveFileName(
            None, titulo, "", "LandXML (*.landxml)")
        if not base:
            return
        mensagens, erros = exportar_seleccao(base, objectos)
        for m in mensagens:
            App.Console.PrintMessage(m + "\n")
        for e in erros:
            App.Console.PrintWarning(e + "\n")


class TopografiaWorkbench(Gui.Workbench):
    """Workbench de base topográfica para projectos de estradas."""

    MenuText = "Topografia"
    ToolTip = tr("Surveys, breakline TIN, contour lines and earthworks")
    Icon = os.path.join(RAIZ, "resources", "icons", "topografia.svg")

    def Initialize(self):
        self.appendToolbar("Topografia", [
            "Topografia_ImportarLevantamento",
            "Topografia_EditarPontos",
            "Topografia_CriarTIN",
            "Topografia_CurvasDeNivel",
            "Topografia_EtiquetasCurvas",
            "Topografia_EtiquetasPontos",
            "Topografia_FolhaPlanta",
            "Topografia_Terraplenagem",
            "Topografia_ExportarLandXML",
        ])
        self.appendMenu("Topografia", [
            "Topografia_ImportarLevantamento",
            "Topografia_EditarPontos",
            "Topografia_CriarTIN",
            "Topografia_CurvasDeNivel",
            "Topografia_EtiquetasCurvas",
            "Topografia_EtiquetasPontos",
            "Topografia_FolhaPlanta",
            "Topografia_Terraplenagem",
            "Topografia_ExportarLandXML",
        ])

    def ContextMenu(self, recipient):
        self.appendContextMenu("Topografia", ["Topografia_ExportarLandXML"])


Gui.addCommand("Topografia_ImportarLevantamento", CmdImportarLevantamento())
Gui.addCommand("Topografia_EditarPontos", CmdEditarPontos())
Gui.addCommand("Topografia_CriarTIN", CmdCriarTIN())
Gui.addCommand("Topografia_CurvasDeNivel", CmdCurvasDeNivel())
Gui.addCommand("Topografia_EtiquetasCurvas", CmdEtiquetasCurvas())
Gui.addCommand("Topografia_EtiquetasPontos", CmdEtiquetasPontos())
Gui.addCommand("Topografia_FolhaPlanta", CmdFolhaPlanta())
Gui.addCommand("Topografia_Terraplenagem", CmdTerraplenagem())
Gui.addCommand("Topografia_ExportarLandXML", CmdExportarLandXML())
Gui.addWorkbench(TopografiaWorkbench())
