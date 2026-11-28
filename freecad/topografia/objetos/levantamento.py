# SPDX-License-Identifier: LGPL-2.1-or-later
"""Objecto Levantamento: pontos topográficos com código, em coordenadas locais.

O ``Model`` guarda os pontos ABSOLUTOS (E, N, cota) com número e código;
``obj.Points`` é a geometria LOCAL (absoluto - ``Geolocalizacao.Base``).
A origem é definida no momento da importação (primeiro ponto), o que impede
coordenadas UTM grandes dentro da malha (kernel Mesh em float).
"""
from __future__ import annotations

import FreeCAD
import Points

from ..csv_io import RelatorioImportacao, le_pontos


class Levantamento:
    """Proxy do objecto Points::FeaturePython com semântica de levantamento."""

    def __init__(self, obj):
        self.Type = "Topografia::Levantamento"

        obj.addProperty(
            "App::PropertyString", "Ficheiro", "Importação",
            "Ficheiro CSV de origem").Ficheiro = ""

        obj.addProperty(
            "App::PropertyPythonObject", "Model", "Pontos",
            "Pontos absolutos {chave: {Numero, Codigo, E, N, Z}}").Model = {}

        obj.addProperty(
            "App::PropertyPythonObject", "Rejeitadas", "Importação",
            "Linhas rejeitadas (nº linha, motivo)").Rejeitadas = []

        obj.addProperty(
            "App::PropertyString", "ResumoCodigos", "Importação",
            "Contagem de pontos por código").ResumoCodigos = ""

        obj.addProperty(
            "App::PropertyPlacement", "Geolocalizacao", "Georreferência",
            "Origem absoluta (E, N, cota) do sistema local"
        ).Geolocalizacao = FreeCAD.Placement()

        _adiciona_propriedades_pontos(obj)

        obj.Proxy = self

        # Objecto FeaturePython: sem ViewObject.Proxy o attach real do
        # wrapper nunca corre (Coin nodes não construídos, enum de modos
        # vazio) e NADA renderiza, mesmo visível — activa_renderizacao
        # atribui o proxy e o modo nativo (ver gui/vistas.py)
        from ..gui.vistas import ProxyVPLevantamento, activa_renderizacao

        activa_renderizacao(obj, ProxyVPLevantamento())
        if getattr(obj, "ViewObject", None) is not None:
            obj.ViewObject.PointSize = 4.0

    def onChanged(self, obj, prop):
        if prop == "Model":
            self._reconstruir_pontos(obj)
            self._assinala_alteracao(obj)

    def _assinala_alteracao(self, obj):
        """Qualquer escrita do Model conta como alteração de pontos.

        Marca ``PontosAlterados`` e alerta para a reconstrução das
        superfícies que existem e usam este levantamento; a TIN limpa o
        flag ao reconstruir. A importação inicial não conta —
        ``definir_relatorio`` repõe False no fim.
        """
        if "PontosAlterados" in obj.PropertiesList and not obj.PontosAlterados:
            obj.PontosAlterados = True
        tins = superficies_do_levantamento(obj)
        if tins:
            FreeCAD.Console.PrintWarning(
                f"[Topografia] pontos alterados em '{obj.Label}': "
                f"{len(tins)} superfície(s) a reconstruir no recompute\n")

    def onDocumentRestored(self, obj):
        # ficheiros anteriores: propriedades adicionadas depois + filhos
        _adiciona_propriedades_pontos(obj, so_faltantes=True)
        from .ponto import sincronizar_filhos

        sincronizar_filhos(obj)

    def execute(self, obj):
        if obj.Document.RecomputesFrozen:
            return
        self._reconstruir_pontos(obj)
        from .ponto import sincronizar_filhos

        sincronizar_filhos(obj)

    def _reconstruir_pontos(self, obj):
        origem = obj.Geolocalizacao.Base
        locais = []
        for p in obj.Model.values():
            locais.append(
                FreeCAD.Vector(p["E"] - origem.x, p["N"] - origem.y, p["Z"] - origem.z)
            )
        if locais:
            obj.Points = Points.Points(locais)


def _chave_ordenacao(numero: str):
    return (0, int(numero)) if numero.isdigit() else (1, numero)


def _adiciona_propriedades_pontos(obj, so_faltantes: bool = False) -> None:
    """Propriedades auxiliares do Levantamento (usadas na criação e na
    migração de ficheiros antigos, com ``so_faltantes``)."""
    if not so_faltantes or "GrupoPontos" not in obj.PropertiesList:
        obj.addProperty(
            "App::PropertyString", "GrupoPontos", "Pontos",
            "Nome interno da pasta \"Points\" dos objectos Ponto"
        ).GrupoPontos = ""
        obj.setPropertyStatus("GrupoPontos", ["Hidden", "ReadOnly"])
    if not so_faltantes or "GrupoPolilinhas" not in obj.PropertiesList:
        obj.addProperty(
            "App::PropertyString", "GrupoPolilinhas", "Pontos",
            "Nome interno da pasta \"Polylines\" dos objectos Polilinha"
        ).GrupoPolilinhas = ""
        obj.setPropertyStatus("GrupoPolilinhas", ["Hidden", "ReadOnly"])
    if not so_faltantes or "PontosAlterados" not in obj.PropertiesList:
        obj.addProperty(
            "App::PropertyBool", "PontosAlterados", "Pontos",
            "True quando os pontos ou as suas propriedades mudaram desde "
            "a última reconstrução das superfícies (TIN) que usam este "
            "levantamento"
        ).PontosAlterados = False


def superficies_do_levantamento(lev):
    """TINs do documento que usam este levantamento (alerta de reconstrução)."""
    nome = lev.Name
    saida = []
    for o in lev.Document.Objects:
        if getattr(getattr(o, "Proxy", None), "Type", "") != "Topografia::TIN":
            continue
        if any(l.Name == nome for l in (getattr(o, "Levantamentos", None) or [])):
            saida.append(o)
    return saida


def definir_relatorio(obj, relatorio: RelatorioImportacao) -> None:
    """Carrega um RelatorioImportacao no objecto, fixando a origem local."""
    if not relatorio.pontos:
        raise ValueError("relatório de importação sem pontos")
    primeiro = relatorio.pontos[0]
    obj.Ficheiro = relatorio.ficheiro
    obj.Geolocalizacao.Base = FreeCAD.Vector(primeiro.x, primeiro.y, primeiro.z)
    model = {}
    for i, p in enumerate(pontos_ordenados(relatorio.pontos), start=1):
        model[str(i)] = {
            "Numero": p.numero,
            "Codigo": p.codigo,
            "E": p.x,
            "N": p.y,
            "Z": p.z,
        }
    obj.Rejeitadas = list(relatorio.rejeitadas)
    contagens = relatorio.codigos
    obj.ResumoCodigos = "; ".join(f"{c}={n}" for c, n in sorted(contagens.items()))
    obj.Model = model
    obj.PontosAlterados = False  # a importação inicial não é alteração


def pontos_ordenados(pontos):
    """Ordena os pontos por número de ponto (numérico quando possível)."""
    return sorted(pontos, key=lambda p: _chave_ordenacao(p.numero))


def importar(caminho: str, doc=None, nome: str = "Levantamento", **kwargs):
    """Importa um CSV e cria o objecto Levantamento no documento activo."""
    doc = doc or FreeCAD.ActiveDocument or FreeCAD.newDocument("Topografia")
    obj = doc.addObject("Points::FeaturePython", nome)
    Levantamento(obj)
    relatorio = le_pontos(caminho, **kwargs)
    definir_relatorio(obj, relatorio)
    doc.recompute()
    return obj, relatorio


def polilinha_de_codigo(obj, codigo: str, sem_corte: bool = False):
    """Devolve a polilinha absoluta (lista de E,N,Z) dos pontos de um código,
    ordenada por número de ponto — a base das breaklines automáticas.

    Com ``sem_corte=True`` os pontos de corte (``Corte=True``) ficam de
    fora (superfície recalculada com ``IgnorarCorte``)."""
    pontos = [p for p in obj.Model.values()
              if p["Codigo"].upper() == codigo.upper()
              and not (sem_corte and p.get("Corte"))]
    pontos.sort(key=lambda p: _chave_ordenacao(p["Numero"]))
    return [(p["E"], p["N"], p["Z"]) for p in pontos]


def apagar_chaves(obj, chaves) -> int:
    """Remove as chaves indicadas do ``Model``; devolve o nº de pontos removidos.

    A atribuição do dict editado dispara ``onChanged`` (regeneração dos
    ``Points``); a TIN/curvas a jusante recomputam por si. Chaves
    inexistentes são ignoradas em silêncio.
    """
    a_remover = set(chaves)
    if not a_remover:
        return 0
    modelo = {k: dict(p) for k, p in obj.Model.items()
              if k not in a_remover}
    removidos = len(obj.Model) - len(modelo)
    if removidos:
        obj.Model = modelo
    return removidos


def definir_prioridade(obj, chaves, valor: int) -> int:
    """Define ``Prioridade`` (0-9) nos pontos indicados; devolve o nº mudado.

    Campo opcional do dict do ``Model`` (retrocompatível: lido com ``.get``).
    Prioridade >= 5 isenta os triângulos incidentes do filtro ArestaMaxima
    e ganha o desempate de vértices coincidentes (ver ``triangulacao``).
    """
    alvo = set(chaves)
    if not alvo:
        return 0
    modelo = {k: (dict(p) if (k in alvo
                              and int(p.get("Prioridade", 0) or 0) != valor)
                  else p)
              for k, p in obj.Model.items()}
    mudados = 0
    for k in alvo:
        if k in modelo:
            modelo[k]["Prioridade"] = int(valor)
            mudados += 1
    if mudados:
        obj.Model = modelo  # dispara a regeneração a jusante
    return mudados
