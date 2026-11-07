# SPDX-License-Identifier: LGPL-2.1-or-later
"""Objecto TIN: superfície de terreno triangulada com breaklines.

Entradas: um ou mais Levantamentos + lista de códigos cujos pontos
(ordenados por número de ponto) formam polilinhas de breakline — o fluxo
clássico de levantamento codificado em sequência.

Saídas: ``obj.Mesh`` (malha LOCAL em metros), ``obj.ModeloTIN`` (dict com
vértices/triângulos absolutos, consumível por outros módulos, p.ex. o
CorridorRoad via TINSurface) e ``obj.Estatisticas``.
"""
from __future__ import annotations

import time

import FreeCAD
import Mesh

from ..triangulacao import triangula
from .levantamento import polilinha_de_codigo


class TIN:
    """Proxy do objecto Mesh::FeaturePython com breaklines."""

    def __init__(self, obj):
        self.Type = "Topografia::TIN"

        obj.addProperty(
            "App::PropertyLinkList", "Levantamentos", "Terreno",
            "Levantamentos de origem").Levantamentos = []

        obj.addProperty(
            "App::PropertyStringList", "CodigosBreakline", "Terreno",
            "Códigos cujos pontos formam polilinhas de breakline"
        ).CodigosBreakline = []

        obj.addProperty(
            "App::PropertyLinkList", "Breaklines", "Terreno",
            "Objectos Topografia::Breaklines desenhados a impor na malha (R5)"
        ).Breaklines = []

        obj.addProperty(
            "App::PropertyFloat", "Densificacao", "Terreno",
            "Passo de densificação das breaklines em m (0 = automático)"
        ).Densificacao = 0.0

        obj.addProperty(
            "App::PropertyFloat", "ArestaMaxima", "Terreno",
            "Descarta triângulos com aresta 2D maior que este valor em m (0 = não filtra)"
        ).ArestaMaxima = 0.0

        obj.addProperty(
            "App::PropertyPlacement", "Geolocalizacao", "Georreferência",
            "Origem absoluta (E, N, cota) do sistema local"
        ).Geolocalizacao = FreeCAD.Placement()

        obj.addProperty(
            "App::PropertyString", "Estatisticas", "Terreno",
            "Estatísticas da última triangulação").Estatisticas = ""

        obj.addProperty(
            "App::PropertyPythonObject", "ModeloTIN", "Terreno",
            "Modelo persistível: vertices/triangulos absolutos + origem"
        ).ModeloTIN = {}

        obj.addProperty(
            "App::PropertyPythonObject", "TriangulosExcluidos", "Terreno",
            "Centroides (3 casas) dos triângulos apagados pelo utilizador — "
            "identidade entre regenerações é aproximada (R7)"
        ).TriangulosExcluidos = []

        obj.addProperty(
            "App::PropertyPythonObject", "PrioridadeTriangulos", "Terreno",
            "{centroide (3 casas): prioridade 0-9} — prioridade > 0 isenta "
            "do filtro ArestaMaxima (R7)"
        ).PrioridadeTriangulos = {}

        obj.addProperty(
            "App::PropertyBool", "IgnorarCorte", "Terreno",
            "Recalcular a superfície ignorando os pontos de corte "
            "(Corte=True; as breaklines por código também os excluem)"
        ).IgnorarCorte = False

        obj.Proxy = self

        # FeaturePython: sem ViewObject.Proxy o attach real nunca corre e
        # nada renderiza — ver gui/vistas.py / objetos/levantamento.py
        from ..gui.vistas import ProxyVPTIN, activa_renderizacao

        activa_renderizacao(obj, ProxyVPTIN())

    def onDocumentRestored(self, obj):
        self.Type = "Topografia::TIN"
        # migração: IgnorarCorte é posterior às primeiras TIN
        if "IgnorarCorte" not in obj.PropertiesList:
            obj.addProperty(
                "App::PropertyBool", "IgnorarCorte", "Terreno",
                "Recalcular a superfície ignorando os pontos de corte "
                "(Corte=True; as breaklines por código também os excluem)"
            ).IgnorarCorte = False

    def execute(self, obj):
        t0 = time.time()
        levantamentos = [l for l in obj.Levantamentos if l.Model]
        if not levantamentos:
            obj.Mesh = Mesh.Mesh()
            obj.ModeloTIN = {}
            obj.Estatisticas = "sem levantamentos"
            return

        origem = levantamentos[0].Geolocalizacao.Base
        obj.Geolocalizacao.Base = origem

        # pontos e prioridades no MESMO ciclo (alinhamento obrigatório);
        # com IgnorarCorte, os pontos de corte (Corte=True) ficam de fora
        ignorar = bool(getattr(obj, "IgnorarCorte", False))
        pontos = []
        prioridades = []
        cortados = 0
        for lev in levantamentos:
            for p in lev.Model.values():
                if ignorar and p.get("Corte"):
                    cortados += 1
                    continue
                pontos.append((p["E"], p["N"], p["Z"]))
                prioridades.append(int(p.get("Prioridade", 0) or 0))

        if not pontos:
            obj.Mesh = Mesh.Mesh()
            obj.ModeloTIN = {}
            obj.Estatisticas = (
                "sem pontos"
                + (f" ({cortados} de corte ignorados)" if cortados else "")
            )
            _limpa_alertas(levantamentos)
            return

        breaklines = []
        for lev in levantamentos:
            for codigo in obj.CodigosBreakline:
                polilinha = polilinha_de_codigo(lev, codigo, sem_corte=ignorar)
                if len(polilinha) >= 2:
                    # breakline por código: prioridade normal (0)
                    breaklines.append({
                        "pontos": polilinha,
                        "prioridade": 0,
                        "etiqueta": f"{lev.Name}:{codigo}",
                    })

        # breaklines desenhadas (R5): referências resolvidas em absolutas,
        # com a prioridade definida no desenho/edição (R7)
        from .breaklines import polilinha_para_malha

        for bl in getattr(obj, "Breaklines", None) or []:
            breaklines.extend(polilinha_para_malha(bl))

        # com prioridades de triângulo definidas, o filtro ArestaMaxima é
        # aplicado localmente (com isenções) em vez de dentro do motor
        prioridades_tri = dict(
            getattr(obj, "PrioridadeTriangulos", None) or {})
        resultado = triangula(
            pontos,
            breaklines=breaklines,
            prioridades_pontos=prioridades,
            densificacao=obj.Densificacao or None,
            aresta_maxima=(0.0 if prioridades_tri else obj.ArestaMaxima),
        )

        vertices = resultado["vertices"]
        triangulos = resultado["triangulos"]
        if prioridades_tri and obj.ArestaMaxima > 0:
            isentos = [
                tid for tid, tri in enumerate(triangulos)
                if prioridades_tri.get(_chave_triangulo(vertices, tri), 0) > 0
            ]
            from ..triangulacao import filtra_aresta_maxima

            triangulos = filtra_aresta_maxima(
                vertices, triangulos, obj.ArestaMaxima, isentos)

        # máscara do utilizador (R7): triângulos apagados/prioritários são
        # identificados pelo centroide (3 casas); após uma regeneração a
        # malha pode mudar e assinaturas sem correspondência são avisadas
        excluidos = list(getattr(obj, "TriangulosExcluidos", None) or [])
        prioridades_tri = dict(
            getattr(obj, "PrioridadeTriangulos", None) or {})
        avisos = 0
        if excluidos or prioridades_tri:
            conjunto_excl = set(excluidos)
            mantidos = []
            for tri in triangulos:
                chave = _chave_triangulo(vertices, tri)
                if chave in conjunto_excl:
                    continue
                mantidos.append(tri)
            triangulos = mantidos
            # assinaturas que já não casam com triângulo actual
            actuais = {_chave_triangulo(vertices, t) for t in triangulos}
            for chave in excluidos:
                if chave not in actuais:
                    avisos += 1
        if avisos:
            FreeCAD.Console.PrintWarning(
                f"[Topografia] {avisos} exclusões sem correspondência "
                "na malha regenerada\n")

        locais = [
            (v[0] - origem.x, v[1] - origem.y, v[2] - origem.z) for v in vertices
        ]
        obj.Mesh = construir_malha(locais, triangulos)
        obj.ModeloTIN = {
            "origem": (origem.x, origem.y, origem.z),
            "vertices": [tuple(float(c) for c in v) for v in vertices],
            "triangulos": [tuple(int(i) for i in t) for t in triangulos],
            "arestas_impostas": [tuple(e) for e in resultado["arestas_impostas"]],
        }
        est = resultado["estatisticas"]
        obj.Estatisticas = (
            f"pontos={est['vertices']} triangulos={est['triangulos']} "
            f"breaklines={est['breaklines']} arestas_impostas={est['arestas_impostas']} "
            f"falhas={est['arestas_falhadas']} densificacao={est['densificacao']:.3f}m "
            f"triangulacao={est['segundos']:.2f}s total={time.time() - t0:.2f}s"
            + (f" corte_ignorados={cortados}" if ignorar else "")
        )

        # superfície reconstruída: o alerta de pontos alterados fica satisfeito
        _limpa_alertas(levantamentos)


def _limpa_alertas(levantamentos) -> None:
    for lev in levantamentos:
        if getattr(lev, "PontosAlterados", False):
            lev.PontosAlterados = False


def recalcula_ignorando_corte(obj, ignorar: bool = True) -> int:
    """(Re)calcula a superfície definindo ``IgnorarCorte``; devolve o nº de
    pontos de corte que ficam de fora.

    É a acção do menu de contexto da TIN na árvore e do comando da
    toolbar — com ``ignorar=False`` repõe a superfície com todos os pontos.
    """
    obj.IgnorarCorte = bool(ignorar)
    cortados = sum(
        1
        for lev in obj.Levantamentos
        if lev.Model
        for p in lev.Model.values()
        if p.get("Corte")
    )
    obj.Document.recompute()
    FreeCAD.Console.PrintMessage(
        f"[Topografia] {obj.Label}: recalculada "
        + (f"ignorando {cortados} pontos de corte"
           if ignorar else "com todos os pontos")
        + "\n")
    return cortados


def _chave_triangulo(vertices, tri) -> tuple:
    """Centroide arredondado (3 casas) — assinatura estável do triângulo
    entre regenerações (aproximada; ver TriangulosExcluidos). Aceita
    ``vertices`` como array numpy ou lista de tuplos (ModeloTIN)."""
    import numpy as np

    v = np.asarray(vertices, dtype=float)
    c = (v[int(tri[0])] + v[int(tri[1])] + v[int(tri[2])]) / 3.0
    return (round(float(c[0]), 3), round(float(c[1]), 3),
            round(float(c[2]), 3))


def construir_malha(vertices, triangulos):
    """Constrói Mesh::Mesh a partir de vértices e triângulos (índices).

    ``addFacets`` em massa (lista de facetas) em vez do ciclo ``addFacet``:
    mesma malha, ~40x mais rápido — necessário para os recomputes
    interactivos de selecção/edição (R5-R7).
    """
    facetas = [
        (FreeCAD.Vector(*vertices[a]),
         FreeCAD.Vector(*vertices[b]),
         FreeCAD.Vector(*vertices[c]))
        for a, b, c in triangulos
    ]
    malha = Mesh.Mesh()
    if facetas:
        malha.addFacets(facetas)
    return malha
