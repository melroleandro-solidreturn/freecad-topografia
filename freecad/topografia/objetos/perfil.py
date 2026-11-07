# SPDX-License-Identifier: LGPL-2.1-or-later
"""Objecto Perfil: perfil longitudinal do terreno ao longo de uma Polilinha.

Um ``Part::FeaturePython`` paramétrico que liga uma ``Polilinha``
(o alinhamento, sobre pontos do levantamento) a uma ``TIN`` (a
superfície) e, a cada recompute, amostra a cota do terreno por estação
— a amostragem vive no motor puro :mod:`freecad.topografia.perfis`.

Convenção de coordenadas do workbench: ``Pontos`` em ABSOLUTAS (com a
estação acumulada); a ``Shape`` (polilinha 3D) em LOCAL, partida nos
trechos sem cota (falhas — estações fora da superfície).
"""
from __future__ import annotations

import FreeCAD
import Part

from ..perfis import INTERVALO_MINIMO, amostra_perfil, limites
from .polilinha import resolve_vertices


class Perfil:
    """Proxy do objecto Part::FeaturePython com o perfil do terreno."""

    def __init__(self, obj):
        self.Type = "Topografia::Perfil"

        obj.addProperty(
            "App::PropertyLink", "Polilinha", "Entradas",
            "Alinhamento (Topografia::Polilinha)").Polilinha = None

        obj.addProperty(
            "App::PropertyLink", "TIN", "Entradas",
            "Superfície de terreno (Topografia::TIN)").TIN = None

        obj.addProperty(
            "App::PropertyFloat", "Intervalo", "Entradas",
            "Intervalo de amostragem entre estações em m"
        ).Intervalo = 10.0

        obj.addProperty(
            "App::PropertyPlacement", "Geolocalizacao", "Georreferência",
            "Origem absoluta (E, N, cota) do sistema local"
        ).Geolocalizacao = FreeCAD.Placement()

        obj.addProperty(
            "App::PropertyPythonObject", "Pontos", "Saídas",
            "[{estacao, x, y, z}] absolutos; z=None nas falhas"
        ).Pontos = []

        obj.addProperty(
            "App::PropertyString", "Estatisticas", "Saídas",
            "Resumo da última amostragem").Estatisticas = ""
        obj.setPropertyStatus("Estatisticas", "ReadOnly")

        obj.Proxy = self

        # FeaturePython: sem ViewObject.Proxy o attach real nunca corre e
        # nada renderiza — ver gui/vistas.py / objetos/levantamento.py
        from ..gui.vistas import ViewProviderPerfil, activa_renderizacao

        activa_renderizacao(obj, ViewProviderPerfil)  # classe (vobj)
        vo = getattr(obj, "ViewObject", None)
        if vo is not None:
            try:
                vo.LineColor = (0.75, 0.2, 0.1)
                vo.LineWidth = 2
            except Exception:
                pass

    def onDocumentRestored(self, obj):
        self.Type = "Topografia::Perfil"

    def execute(self, obj):
        if obj.Document.RecomputesFrozen:
            return
        polilinha, tin = obj.Polilinha, obj.TIN
        if not (polilinha and tin and getattr(tin, "ModeloTIN", None)
                and getattr(polilinha, "Vertices", None)
                and (getattr(polilinha, "Levantamentos", None) or [])):
            obj.Shape = Part.Shape()
            obj.Pontos = []
            obj.Estatisticas = "entradas incompletas"
            return

        # geometria ABSOLUTA do traçado (perdas/degradações resolvidas no
        # resolve_vertices; o fecho de uma fechada entra pelo motor)
        modelos = {lev.Name: lev.Model
                   for lev in polilinha.Levantamentos if lev.Model}
        resultado = resolve_vertices(polilinha.Vertices, modelos)
        amostra = amostra_perfil(
            tin.ModeloTIN, resultado["pontos"], resultado["conectores"],
            max(float(obj.Intervalo or 0.0), INTERVALO_MINIMO),
            fechada=bool(polilinha.Fechada))

        obj.Geolocalizacao.Base = polilinha.Geolocalizacao.Base
        origem = obj.Geolocalizacao.Base

        # polilinha(s) 3D em LOCAL, partida nas falhas (runs de >= 2)
        wires = []
        corrida: list = []

        def fecha():
            if len(corrida) >= 2:
                wires.append(Part.makePolygon(corrida))
            corrida.clear()

        for p in amostra["pontos"]:
            if p["z"] is None:
                fecha()
            else:
                corrida.append(FreeCAD.Vector(
                    p["x"] - origem.x, p["y"] - origem.y, p["z"] - origem.z))
        fecha()

        obj.Shape = (Part.makeCompound(wires) if wires
                     else Part.Shape())
        obj.Pontos = amostra["pontos"]
        amostra_lim = limites(amostra["pontos"])
        resumo = (f"estacoes={len(amostra['pontos'])} "
                  f"falhas={amostra['falhas']} "
                  f"comprimento={amostra['comprimento']:.2f}m")
        if amostra_lim is not None:
            resumo += f" cotas={amostra_lim[2]:.2f}..{amostra_lim[3]:.2f}"
        obj.Estatisticas = resumo
        if amostra["falhas"]:
            FreeCAD.Console.PrintWarning(
                f"[Topografia] {obj.Label}: {amostra['falhas']} estações "
                "fora da superfície\n")


# --------------------------------------------------------------- API objecto
def _nome_unico(doc) -> str:
    existentes = {o.Label for o in doc.Objects
                  if getattr(getattr(o, "Proxy", None), "Type", "")
                  == "Topografia::Perfil"}
    i = 1
    while f"PERF{i}" in existentes:
        i += 1
    return f"PERF{i}"


def criar_perfil(doc, polilinha, tin, intervalo=10.0):
    """Cria o objecto Perfil ligado à polilinha (alinhamento) e à TIN."""
    obj = doc.addObject("Part::FeaturePython", "Perfil")
    Perfil(obj)
    obj.Label = _nome_unico(doc)
    obj.Polilinha = polilinha
    obj.TIN = tin
    obj.Intervalo = float(intervalo)
    return obj
