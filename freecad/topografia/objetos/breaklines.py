# SPDX-License-Identifier: LGPL-2.1-or-later
"""Objecto Breaklines: polilinhas de corte desenhadas por selecção de pontos.

Diferente das breaklines automáticas por código (``TIN.CodigosBreakline``),
estes segmentos/polilinhas são definidos interactivamente no desenho (R2/R3)
e referenciam pontos do ``Model`` dos Levantamentos por chave estável —
sobrevivem a reordenações e a edição de coordenadas; um ponto apagado
simplesmente desaparece da cadeia (sem quebrar o ficheiro).

``obj.Polilinhas``: lista de ``{nome, pontos, fechada, prioridade, ativa}``
com ``pontos = [(Name do levantamento, chave do Model), ...]``.
``obj.MapaArestas``: lista ``[i_polilinha, i_segmento]`` paralela às ``Edge``
do compound — a ponte entre a selecção de subelementos ("Edge<n>") e a
polilinha lógica (R4).
"""
from __future__ import annotations

import FreeCAD
import Part

from ..gui.vistas import activa_renderizacao

EPS_COINCIDENTES = 1e-9  # vértices consecutivos mais próximos que isto colapsam


class Breaklines:
    """Proxy do objecto Part::FeaturePython com breaklines desenhadas."""

    def __init__(self, obj):
        self.Type = "Topografia::Breaklines"

        obj.addProperty(
            "App::PropertyLinkList", "Levantamentos", "Terreno",
            "Levantamentos referenciados pelas polilinhas (dependência de "
            "recompute)"
        ).Levantamentos = []

        obj.addProperty(
            "App::PropertyPythonObject", "Polilinhas", "Terreno",
            "Polilinhas [{nome, pontos:[(levantamento,chave)], "
            "fechada, prioridade, ativa}]"
        ).Polilinhas = []

        obj.addProperty(
            "App::PropertyPlacement", "Geolocalizacao", "Georreferência",
            "Origem absoluta (E, N, cota) do sistema local"
        ).Geolocalizacao = FreeCAD.Placement()

        obj.addProperty(
            "App::PropertyPythonObject", "MapaArestas", "Terreno",
            "[[i_polilinha, i_segmento], ...] paralelo às Edge do compound"
        ).MapaArestas = []

        obj.addProperty(
            "App::PropertyString", "Estatisticas", "Terreno",
            "Resumo da última reconstrução").Estatisticas = ""

        obj.Proxy = self

        # FeaturePython: sem ViewObject.Proxy o attach real nunca corre e
        # nada renderiza — ver gui/vistas.py
        activa_renderizacao(obj)

    # ------------------------------------------------------------ recompute
    def execute(self, obj):
        modelos = {lev.Name: lev.Model for lev in obj.Levantamentos}
        if obj.Levantamentos:
            # origem do primeiro levantamento referenciado (padrão do TIN)
            obj.Geolocalizacao.Base = obj.Levantamentos[0].Geolocalizacao.Base
        origem = obj.Geolocalizacao.Base

        wires = []
        mapa = []
        validas = 0
        perdidos = 0
        for i, poli in enumerate(obj.Polilinhas):
            if not poli.get("ativa", True):
                continue
            pontos, n_perdidos = resolve_pontos(poli, modelos)
            perdidos += n_perdidos
            if len(pontos) < 2:
                continue
            locais = [
                FreeCAD.Vector(p[0] - origem.x, p[1] - origem.y,
                               p[2] - origem.z) for p in pontos
            ]
            if poli.get("fechada", False):
                locais.append(locais[0])
            wires.append(Part.makePolygon(locais))
            # nº de segmentos da polilinha (fechada: um a mais, o fecho)
            n_seg = len(locais) - 1
            mapa.extend([i, s] for s in range(n_seg))
            validas += 1

        obj.Shape = (Part.makeCompound(wires) if wires
                     else Part.makeCompound([]))
        obj.MapaArestas = mapa
        obj.Estatisticas = (
            f"polilinhas={validas}/{len(obj.Polilinhas)} "
            f"arestas={len(mapa)} pontos_perdidos={perdidos}")


# ------------------------------------------------------------- funções puras
def resolve_pontos(polilinha, modelos):
    """Resolve as referências (levantamento, chave) em coordenadas ABSOLUTAS.

    Devolve ``(pontos, perdidos)``: vértices de chaves inexistentes são
    omitidos (avaliados em ``perdidos``) e vértices consecutivos
    coincidentes colapsam num só.
    """
    pontos = []
    perdidos = 0
    for nome_lev, chave in polilinha["pontos"]:
        model = modelos.get(nome_lev)
        p = model.get(chave) if model is not None else None
        if p is None:
            perdidos += 1
            continue
        candidato = (float(p["E"]), float(p["N"]), float(p["Z"]))
        if pontos and _coincidem(pontos[-1], candidato):
            continue
        pontos.append(candidato)
    if (len(pontos) > 1 and polilinha.get("fechada", False)
            and _coincidem(pontos[0], pontos[-1])):
        pontos.pop()  # fecho explícito não duplica o vértice
    return pontos, perdidos


def _coincidem(a, b):
    return (abs(a[0] - b[0]) <= EPS_COINCIDENTES
            and abs(a[1] - b[1]) <= EPS_COINCIDENTES
            and abs(a[2] - b[2]) <= EPS_COINCIDENTES)


def polilinha_para_malha(obj):
    """Polilinhas activas resolvidas em ABSOLUTAS, com prioridade (R5).

    Devolve ``[{"pontos": [(E,N,Z), ...], "prioridade": n, "etiqueta": nome},
    ...]`` pronto a entregar ao motor ``triangula``; polilinhas sem >= 2
    vértices válidos ficam de fora.
    """
    modelos = {lev.Name: lev.Model for lev in obj.Levantamentos}
    saida = []
    for poli in obj.Polilinhas:
        if not poli.get("ativa", True):
            continue
        pontos, _ = resolve_pontos(poli, modelos)
        if len(pontos) >= 2:
            saida.append({
                "pontos": pontos,
                "prioridade": int(poli.get("prioridade", 0)),
                "etiqueta": poli.get("nome", ""),
            })
    return saida


# ------------------------------------------------------------- API do objecto
def criar(doc, nome="Breaklines"):
    """Cria o objecto Breaklines no documento."""
    obj = doc.addObject("Part::FeaturePython", nome)
    Breaklines(obj)
    aplica_estilo(obj)
    return obj


def aplica_estilo(obj):
    """Linha vermelha espessa (só GUI; headless não tem ViewObject)."""
    vo = getattr(obj, "ViewObject", None)
    if vo is not None:
        try:
            vo.LineColor = (0.8, 0.15, 0.1)
            vo.LineWidth = 2
        except Exception:
            pass


def _sincroniza_levantamentos(obj):
    """Repõem a LinkList com os levantamentos efectivamente referenciados.

    A dependência de recompute tem de vir da LinkList (um
    PropertyPythonObject com nomes não toca o grafo); as referências por
    ``Name`` continuam a ser a fonte de verdade das polilinhas.
    """
    nomes = []
    for poli in obj.Polilinhas:
        for nome_lev, _ in poli["pontos"]:
            if nome_lev not in nomes:
                nomes.append(nome_lev)
    doc = obj.Document
    obj.Levantamentos = [doc.getObject(n) for n in nomes
                         if doc.getObject(n) is not None]


def adicionar_polilinha(obj, pontos_refs, fechada=False, prioridade=0,
                        nome=None):
    """Acrescenta uma polilinha; devolve o nome atribuído.

    ``pontos_refs``: [(Name do levantamento, chave), ...] com >= 2 refs.
    """
    if len(pontos_refs) < 2:
        raise ValueError("polilinha com menos de 2 pontos")
    if nome is None:
        existentes = [p["nome"] for p in obj.Polilinhas]
        i = 1
        while f"BL{i}" in existentes:
            i += 1
        nome = f"BL{i}"
    lista = list(obj.Polilinhas)
    lista.append({
        "nome": nome,
        "pontos": [tuple(r) for r in pontos_refs],
        "fechada": bool(fechada),
        "prioridade": int(prioridade),
        "ativa": True,
    })
    obj.Polilinhas = lista
    _sincroniza_levantamentos(obj)
    return nome


def remover_polilinha(obj, i):
    """Remove a polilinha de índice ``i`` (ou por nome); devolve True."""
    if isinstance(i, str):
        indices = [k for k, p in enumerate(obj.Polilinhas)
                   if p["nome"] == i]
        if not indices:
            return False
        i = indices[0]
    lista = list(obj.Polilinhas)
    if not 0 <= i < len(lista):
        return False
    lista.pop(i)
    obj.Polilinhas = lista
    _sincroniza_levantamentos(obj)
    return True


def substituir_polilinha(obj, i, pontos_refs=None, fechada=None,
                         prioridade=None, ativa=None):
    """Actualiza campos da polilinha ``i`` (None = manter); devolve True."""
    lista = list(obj.Polilinhas)
    if not 0 <= i < len(lista):
        return False
    poli = dict(lista[i])
    if pontos_refs is not None:
        if len(pontos_refs) < 2:
            raise ValueError("polilinha com menos de 2 pontos")
        poli["pontos"] = [tuple(r) for r in pontos_refs]
    if fechada is not None:
        poli["fechada"] = bool(fechada)
    if prioridade is not None:
        poli["prioridade"] = int(prioridade)
    if ativa is not None:
        poli["ativa"] = bool(ativa)
    lista[i] = poli
    obj.Polilinhas = lista
    _sincroniza_levantamentos(obj)
    return True


def remover_segmento(obj, i_poli, i_seg):
    """Remove um segmento (caso singular de :func:`remover_segmentos`)."""
    return remover_segmentos(obj, [(i_poli, i_seg)])


def remover_segmentos(obj, pares):
    """Remove segmentos em lote: ``[(i_polilinha, i_segmento), ...]``.

    Dentro de cada polilinha o efeito é conjunto: a cadeia parte-se em
    tantos pedaços quantos os *runs* de segmentos consecutivos
    sobreviventes (o primeiro pedaço herda o nome; os novos ganham nomes
    únicos). Um anel fechado cujo run atravessa o fecho sai aberto.
    Polilinha sem segmentos sobreviventes desaparece. Devolve o nº de
    polilinhas alteradas (substituídas/criadas/removidas).
    """
    por_poli = {}
    for i_poli, i_seg in pares:
        por_poli.setdefault(i_poli, set()).add(int(i_seg))

    lista = list(obj.Polilinhas)
    alteradas = 0
    # i_poli decrescente: as inserções não deslocam os alvos anteriores
    for i_poli in sorted(por_poli, reverse=True):
        if not 0 <= i_poli < len(lista):
            continue
        poli = dict(lista[i_poli])
        pontos = [tuple(r) for r in poli["pontos"]]
        fechada = bool(poli.get("fechada", False))
        n_seg = len(pontos) if fechada else len(pontos) - 1
        remover = {s for s in por_poli[i_poli] if 0 <= s < n_seg}
        if not remover:
            continue

        # runs de segmentos consecutivos sobreviventes
        runs, run = [], []
        for k in range(n_seg):
            if k in remover:
                if run:
                    runs.append(run)
                run = []
            else:
                run.append(k)
        if run:
            runs.append(run)
        if (fechada and len(runs) > 1
                and runs[0][0] == 0 and runs[-1][-1] == n_seg - 1):
            runs[0] = runs[-1] + runs[0]  # contíguos através do fecho
            runs.pop()

        # cada run de segmentos vira uma cadeia de vértices
        cadeias = []
        for run in runs:
            idxs = [run[0]]
            for k in run:
                idxs.append(k + 1 if k < len(pontos) - 1 else 0)
            cadeias.append([pontos[j] for j in idxs])

        if not cadeias:
            lista.pop(i_poli)
            alteradas += 1
            continue
        poli["pontos"] = cadeias[0]
        poli["fechada"] = False  # todo o pedaço resultante é aberto
        lista[i_poli] = poli
        existentes = [p["nome"] for p in lista]
        for cadeia in cadeias[1:]:
            nova = dict(poli)
            nova["pontos"] = cadeia
            i = 1
            while f"BL{i}" in existentes:
                i += 1
            nova["nome"] = f"BL{i}"
            existentes.append(nova["nome"])
            lista.insert(i_poli + 1, nova)
        alteradas += len(cadeias)

    if alteradas:
        obj.Polilinhas = lista
        _sincroniza_levantamentos(obj)
    return alteradas
