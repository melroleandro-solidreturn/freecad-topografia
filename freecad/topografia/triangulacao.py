# SPDX-License-Identifier: LGPL-2.1-or-later
"""Triangulação Delaunay de pontos topográficos com breaklines impostas.

Estratégia:

0. Cruzamentos entre breaklines são resolvidos ANTES de tudo: insere-se um
   vértice de partilha no ponto de interseção, com cota interpolada na
   cadeia de PRIORIDADE mais alta (ambas ficam divididas nesse nó). Sem
   isto, duas arestas que se cruzam sem vértice comum conflituam e a
   imposição recorre à subdivisão cega.
1. Densificação das polilinhas de breakline com passo adaptativo
   (metade da distância mediana ao vizinho mais próximo), interpolando a cota.
2. Delaunay (scipy) sobre todos os vértices.
3. Recuperação de arestas em falta por *flips* locais (caminhada pela faixa
   que cruza o segmento, trocando diagonais de quadriláteros convexos),
   impondo primeiro as arestas das breaklines de prioridade mais alta.
4. Se uma aresta continuar em falta, é subdividida ao meio e o processo
   repete-se (limitado a ``rondas``), o que converge na prática.

Prioridades (0-9):
- breakline: ``{"pontos": [...], "prioridade": n}`` — ordena a imposição e
  desempata cruzamentos (a cota do nó partilhado vem da de maior prioridade);
- ponto: ``prioridades_pontos`` alinhado com ``pontos`` — pontos com
  prioridade >= 5 isentam os seus triângulos do filtro ``aresta_maxima``
  e ganham o desempate de vértices coincidentes.

Módulo livre de dependências do FreeCAD (apenas numpy/scipy) para ser
testado isoladamente.
"""
from __future__ import annotations

import time

import numpy as np
from scipy.spatial import Delaunay, cKDTree

EPS = 1e-12
LIMIAR_ISENCAO_PONTO = 5  # pontos com prioridade >= 5 isentam ArestaMaxima


def _orient(p, q, r) -> float:
    return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])


def _cruzam(a, b, p, q) -> bool:
    """Cruzamento estrito dos segmentos ab e pq (2D)."""
    o1 = _orient(a, b, p)
    o2 = _orient(a, b, q)
    if o1 * o2 >= 0:
        return False
    o3 = _orient(p, q, a)
    o4 = _orient(p, q, b)
    return o3 * o4 < 0


class MalhaDelaunay:
    """Delaunay mutável com operação de imposição de arestas por flips."""

    def __init__(self, xy: np.ndarray):
        self.xy = np.asarray(xy, dtype=float)
        delaunay = Delaunay(self.xy)
        self.tris = [tuple(int(i) for i in t) for t in delaunay.simplices]
        self.aresta_tris: dict = {}
        self.vert_tris: dict = {}
        self._indexa()

    # -- indexação ---------------------------------------------------------
    def _indexa(self) -> None:
        self.aresta_tris = {}
        self.vert_tris = {}
        for tid, t in enumerate(self.tris):
            for a, b in self._arestas(t):
                self.aresta_tris.setdefault((min(a, b), max(a, b)), set()).add(tid)
            for v in t:
                self.vert_tris.setdefault(v, set()).add(tid)

    @staticmethod
    def _arestas(t):
        return ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))

    def _remove_tri(self, tid: int) -> None:
        t = self.tris[tid]
        for a, b in self._arestas(t):
            self.aresta_tris[(min(a, b), max(a, b))].discard(tid)
        for v in t:
            self.vert_tris[v].discard(tid)

    def _adiciona_tri(self, tid: int) -> None:
        t = self.tris[tid]
        for a, b in self._arestas(t):
            self.aresta_tris.setdefault((min(a, b), max(a, b)), set()).add(tid)
        for v in t:
            self.vert_tris.setdefault(v, set()).add(tid)

    # -- operações ---------------------------------------------------------
    def tem(self, a: int, b: int) -> bool:
        return (min(a, b), max(a, b)) in self.aresta_tris

    def flip(self, aresta) -> bool:
        """Troca a diagonal do quadrilátero convexo definido pela aresta."""
        chave = (min(aresta), max(aresta))
        tids = self.aresta_tris.get(chave, set())
        if len(tids) != 2:
            return False
        t1, t2 = tuple(tids)
        p, q = chave
        r = (set(self.tris[t1]) - {p, q}).pop()
        s = (set(self.tris[t2]) - {p, q}).pop()
        # convexidade: p e q em lados opostos da nova diagonal rs
        if _orient(self.xy[r], self.xy[s], self.xy[p]) * _orient(self.xy[r], self.xy[s], self.xy[q]) >= 0:
            return False
        if _orient(self.xy[r], self.xy[s], self.xy[p]) == 0:
            return False
        self._remove_tri(t1)
        self._remove_tri(t2)
        self.tris[t1] = (r, s, p)
        self.tris[t2] = (r, s, q)
        self._adiciona_tri(t1)
        self._adiciona_tri(t2)
        return True

    # -- localização -------------------------------------------------------
    def _dentro(self, tid: int, m) -> bool:
        (x1, y1), (x2, y2), (x3, y3) = (tuple(self.xy[i]) for i in self.tris[tid])
        d = (y2 - y3) * (x1 - x3) + (x3 - x2) * (y1 - y3)
        if abs(d) < 1e-18:
            return False
        u = ((y2 - y3) * (m[0] - x3) + (x3 - x2) * (m[1] - y3)) / d
        v = ((y3 - y1) * (m[0] - x3) + (x1 - x3) * (m[1] - y3)) / d
        return u >= -1e-9 and v >= -1e-9 and u + v <= 1 + 1e-9

    def _centroide(self, tid: int):
        t = self.tris[tid]
        return tuple(self.xy[list(t)].mean(axis=0))

    def _localiza(self, tid0: int, m):
        """Caminhada gulosa até ao triângulo que contém m (ou None)."""
        tid = tid0
        visto = set()
        while tid is not None and tid not in visto:
            if self._dentro(tid, m):
                return tid
            visto.add(tid)
            melhor, melhor_d = None, None
            for a, b in self._arestas(self.tris[tid]):
                viz = self.aresta_tris.get((min(a, b), max(a, b)), set()) - {tid}
                if not viz:
                    continue
                for v in viz:
                    if v in visto:
                        continue
                    d = (self._centroide(v)[0] - m[0]) ** 2 + (self._centroide(v)[1] - m[1]) ** 2
                    if melhor_d is None or d < melhor_d:
                        melhor, melhor_d = v, d
            tid = melhor
        return None

    # -- imposição ---------------------------------------------------------
    def impor(self, a: int, b: int) -> bool:
        """Impõe a aresta (a, b) na triangulação por flips; True se conseguiu."""
        if self.tem(a, b):
            return True
        pa, pb = tuple(self.xy[a]), tuple(self.xy[b])
        m = ((pa[0] + pb[0]) / 2.0, (pa[1] + pb[1]) / 2.0)
        candidatos = self.vert_tris.get(a, set())
        if not candidatos:
            return False
        tid = min(candidatos, key=lambda t: (self._centroide(t)[0] - m[0]) ** 2 + (self._centroide(t)[1] - m[1]) ** 2)
        for _ in range(4 * len(self.tris) + 16):
            if self.tem(a, b):
                return True
            t = self.tris[tid]
            alvo = None
            for e in self._arestas(t):
                if a in e or b in e:
                    continue
                if _cruzam(pa, pb, tuple(self.xy[e[0]]), tuple(self.xy[e[1]])):
                    alvo = e
                    break
            if alvo is None:
                return self.tem(a, b)
            if not self.flip(alvo):
                return False
            tid = self._localiza(tid, m)
            if tid is None:
                return self.tem(a, b)
        return self.tem(a, b)


class _ConjuntoVertices:
    """Vértices únicos com dedup por coordenada arredondada (6 casas).

    Guarda a prioridade por vértice (0-9); um ponto coincidente com
    prioridade MAIOR substitui as coordenadas/prioridade existentes
    (desempate de duplicados).
    """

    def __init__(self):
        self.pontos: list = []
        self.indice: dict = {}
        self.prioridades: list = []

    def adiciona(self, p, prioridade: int = 0) -> int:
        chave = (round(float(p[0]), 6), round(float(p[1]), 6), round(float(p[2]), 6))
        idx = self.indice.get(chave)
        if idx is not None:
            if prioridade > self.prioridades[idx]:
                self.pontos[idx] = (float(p[0]), float(p[1]), float(p[2]))
                self.prioridades[idx] = prioridade
            return idx
        self.pontos.append((float(p[0]), float(p[1]), float(p[2])))
        self.prioridades.append(int(prioridade))
        self.indice[chave] = len(self.pontos) - 1
        return len(self.pontos) - 1


# ------------------------------------------------------------- breaklines
def _normaliza_breaklines(breaklines):
    """Aceita sequências de vértices (compatibilidade) ou dicts com
    ``{"pontos": [...], "prioridade": n, "etiqueta": str}``.

    Devolve ``[(pontos, prioridade, etiqueta), ...]`` com >= 2 vértices.
    """
    saida = []
    for bl in breaklines or []:
        if isinstance(bl, dict):
            pontos = [tuple(map(float, p)) for p in bl["pontos"]]
            prioridade = int(bl.get("prioridade", 0) or 0)
            etiqueta = str(bl.get("etiqueta", "") or "")
        else:
            pontos = [tuple(map(float, p)) for p in bl]
            prioridade = 0
            etiqueta = ""
        if len(pontos) >= 2:
            saida.append((pontos, prioridade, etiqueta))
    return saida


def _ponto_interseccao(p, q, r, s):
    """Ponto de interseção 2D dos segmentos pq e rs (cruzamento estrito),
    com os parâmetros t (em pq) e u (em rs); None se não cruzam em estrito."""
    d1 = (q[0] - p[0], q[1] - p[1])
    d2 = (s[0] - r[0], s[1] - r[1])
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-15:
        return None
    w = (r[0] - p[0], r[1] - p[1])
    t = (w[0] * d2[1] - w[1] * d2[0]) / den
    u = (w[0] * d1[1] - w[1] * d1[0]) / den
    eps = 1e-9
    if not (eps < t < 1 - eps and eps < u < 1 - eps):
        return None
    return t, u, (p[0] + d1[0] * t, p[1] + d1[1] * t)


def _resolve_cruzamentos(cadeias):
    """Insere vértices de partilha nos cruzamentos entre cadeias (2D).

    A cota do novo vértice é interpolada na cadeia de MAIOR prioridade (em
    empate, a de menor índice); ambas as cadeias ficam divididas no nó —
    como partilham coordenadas, a dedup do ``_ConjuntoVertices`` funde-as
    no mesmo índice e as arestas impostas deixam de se cruzar.
    Auto-interseções (segmentos não adjacentes da mesma cadeia) contam.
    Complexidade O(S²) sobre os segmentos ORIGINAIS (antes de densificar).
    """
    # recolha de segmentos: (dono, i_seg, p3, q3)
    segmentos = []
    for dono, (pontos, _, _) in enumerate(cadeias):
        for i in range(len(pontos) - 1):
            segmentos.append((dono, i, pontos[i], pontos[i + 1]))
    if len(segmentos) < 2:
        return cadeias

    insercoes = [dict() for _ in cadeias]  # i_seg -> [(t, ponto3d)]
    for a, (dono_a, iseg_a, p, q) in enumerate(segmentos):
        for b in range(a + 1, len(segmentos)):
            dono_b, iseg_b, r, s = segmentos[b]
            if dono_a == dono_b and abs(iseg_a - iseg_b) <= 1:
                continue  # vizinhos: partilham endpoint, não é cruzamento
            resultado = _ponto_interseccao(p, q, r, s)
            if resultado is None:
                continue
            t, u, (x, y) = resultado
            # cota interpolada em cada cadeia; manda a de maior prioridade
            prio_a = cadeias[dono_a][1]
            prio_b = cadeias[dono_b][1]
            if (prio_a, dono_a) >= (prio_b, dono_b):
                z = p[2] + (q[2] - p[2]) * t
            else:
                z = r[2] + (s[2] - r[2]) * u
            ponto = (x, y, z)
            insercoes[dono_a].setdefault(iseg_a, []).append((t, ponto))
            insercoes[dono_b].setdefault(iseg_b, []).append((u, ponto))

    saida = []
    for dono, (pontos, prioridade, etiqueta) in enumerate(cadeias):
        if not insercoes[dono]:
            saida.append((pontos, prioridade, etiqueta))
            continue
        nova = [pontos[0]]
        for i in range(len(pontos) - 1):
            for t, ponto in sorted(insercoes[dono].get(i, []),
                                   key=lambda tp: tp[0]):
                if _dist2d(nova[-1], ponto) > 1e-9:
                    nova.append(ponto)
            if _dist2d(nova[-1], pontos[i + 1]) > 1e-9:
                nova.append(pontos[i + 1])
        saida.append((nova, prioridade, etiqueta))
    return saida


def _dist2d(a, b) -> float:
    return float(np.hypot(a[0] - b[0], a[1] - b[1]))


def _passo_adaptativo(xy: np.ndarray) -> float:
    if len(xy) < 2:
        return 1.0
    kd = cKDTree(xy)
    dist, _ = kd.query(xy, k=2)
    mediana = float(np.median(dist[:, 1]))
    return max(mediana / 2.0, 0.01)


def _densifica_polilinha(poly, passo: int | float):
    """Devolve vértices da polilinha com intermédios espaçados de 'passo' (cota interpolada)."""
    if passo <= 0:
        return list(poly)
    saida = [poly[0]]
    for p, q in zip(poly[:-1], poly[1:]):
        seg = float(np.linalg.norm(np.asarray(q) - np.asarray(p)))
        n = max(1, int(np.ceil(seg / passo)))
        for k in range(1, n + 1):
            saida.append(tuple(np.asarray(p) + (np.asarray(q) - np.asarray(p)) * (k / n)))
    return saida


def _absorve_vertices(poly, fixos_xy, fixos3d, eps=1e-6):
    """Insere na cadeia os vértices fixos que caem sobre a polilinha (2D).

    Necessário porque uma breakline pode passar exactamente por vértices de
    dados colineares (p.ex. grelha na crista de uma pirâmide); sem absorção,
    o segmento da breakline atravessaria um vértice e a imposição degenera.
    """
    if len(fixos_xy) == 0:
        return list(poly)
    cadeia = [tuple(map(float, poly[0]))]
    for p3, q3 in zip(poly[:-1], poly[1:]):
        p, q = np.asarray(p3[:2], float), np.asarray(q3[:2], float)
        d = q - p
        l2 = float((d * d).sum())
        if l2 < 1e-18:
            cadeia.append(tuple(map(float, q3)))
            continue
        t = ((fixos_xy - p) @ d) / l2
        proj = p + t[:, None] * d
        dist2 = ((fixos_xy - proj) ** 2).sum(axis=1)
        mascara = (t > 1e-9) & (t < 1.0 - 1e-9) & (dist2 < eps * eps)
        if mascara.any():
            ordem = np.argsort(t[mascara])
            for i in np.flatnonzero(mascara)[ordem]:
                cadeia.append(tuple(map(float, fixos3d[i])))
        cadeia.append(tuple(map(float, q3)))
    return cadeia


def filtra_aresta_maxima(vertices, triangulos, aresta_maxima, isentos=()):
    """Cópia filtrada de ``triangulos``: remove os que têm alguma aresta 2D
    maior que ``aresta_maxima``; índices em ``isentos`` ficam de fora do
    filtro (triângulos prioritários, R7). Devolve lista de tuplos.
    """
    if not aresta_maxima or aresta_maxima <= 0:
        return [tuple(int(i) for i in t) for t in triangulos]
    limite = float(aresta_maxima) ** 2
    xyv = np.asarray([(p[0], p[1]) for p in vertices], dtype=float)
    isentos = set(isentos)
    filtrados = []
    for tid, (a, b, c) in enumerate(triangulos):
        if tid in isentos:
            filtrados.append((int(a), int(b), int(c)))
            continue
        ok = True
        for u, v in ((a, b), (b, c), (c, a)):
            if float(((xyv[u] - xyv[v]) ** 2).sum()) > limite:
                ok = False
                break
        if ok:
            filtrados.append((int(a), int(b), int(c)))
    return filtrados


def triangula(
    pontos,
    breaklines=None,
    prioridades_pontos=None,
    densificacao: float | None = None,
    aresta_maxima: float = 0.0,
    rondas: int = 6,
) -> dict:
    """Triangula pontos 3D com breaklines impostas.

    ``pontos``: sequência (n, 3) de coordenadas absolutas.
    ``breaklines``: polilinhas a impor na malha — tanto sequências de
    vértices 3D (compatibilidade) como dicts
    ``{"pontos": [...], "prioridade": 0-9, "etiqueta": str}``.
    ``prioridades_pontos``: sequência alinhada com ``pontos`` (0-9); pontos
    com prioridade >= 5 isentam os seus triângulos de ``aresta_maxima`` e
    ganham o desempate de vértices coincidentes.
    ``densificacao``: passo de densificação das breaklines (0/None = auto).
    ``aresta_maxima``: descarta triângulos com aresta 2D maior (0 = não filtra).

    Devolve dicionário com ``vertices`` (m,3), ``triangulos`` (t,3),
    ``arestas_impostas`` (lista de pares), ``falhas``, ``falhas_info``
    [(a, b, prioridade, etiqueta)] e ``estatisticas``.
    """
    t0 = time.time()
    cadeias = _resolve_cruzamentos(_normaliza_breaklines(breaklines))
    vertices = _ConjuntoVertices()
    for i, p in enumerate(pontos):
        prio = (prioridades_pontos[i]
                if prioridades_pontos is not None
                and i < len(prioridades_pontos) else 0)
        vertices.adiciona(p, int(prio))

    xy = np.array([(p[0], p[1]) for p in vertices.pontos])
    passo = float(densificacao) if densificacao else _passo_adaptativo(xy)

    # vértices "fixos" (dados + polilinhas já processadas) para atracamento
    fixos3d = [tuple(map(float, p)) for p in pontos]

    arestas_info: dict = {}  # (a, b) -> (prioridade, etiqueta)

    def processa_polilinha(poly, prioridade, etiqueta):
        fixos_xy = np.array([(p[0], p[1]) for p in fixos3d])
        cadeia = _absorve_vertices(poly, fixos_xy, fixos3d)
        prev = vertices.adiciona(cadeia[0])
        for c, d in zip(cadeia[:-1], cadeia[1:]):
            sub = _densifica_polilinha([c, d], passo)
            for v in sub[1:]:
                idx = vertices.adiciona(v)
                if idx != prev:
                    chave = (min(prev, idx), max(prev, idx))
                    anterior = arestas_info.get(chave)
                    if anterior is None or prioridade > anterior[0]:
                        arestas_info[chave] = (prioridade, etiqueta)
                    prev = idx
        # vértices originais da polilinha passam a fixos (breaklines cruzam-se)
        for v in poly:
            fixos3d.append(tuple(map(float, v)))

    for polilinha, prioridade, etiqueta in cadeias:
        processa_polilinha(polilinha, prioridade, etiqueta)

    malha = None
    falhas = []
    for _ in range(max(1, rondas + 1)):
        xy = np.array([(p[0], p[1]) for p in vertices.pontos])
        malha = MalhaDelaunay(xy)
        falhas = []
        # prioridade mais alta impõe-se primeiro; em igualdade, por índice
        ordem = sorted(arestas_info,
                       key=lambda e: (-arestas_info[e][0], e))
        for (a, b) in ordem:
            if not malha.impor(a, b):
                falhas.append((a, b))
        faltam = [e for e in arestas_info if not malha.tem(*e)]
        if not faltam:
            break
        # subdivide ao meio as arestas que resistiram e repete; os pedaços
        # herdam a prioridade/etiqueta da aresta de origem
        for (a, b) in faltam:
            info = arestas_info.pop((a, b))
            meio = (
                (vertices.pontos[a][0] + vertices.pontos[b][0]) / 2.0,
                (vertices.pontos[a][1] + vertices.pontos[b][1]) / 2.0,
                (vertices.pontos[a][2] + vertices.pontos[b][2]) / 2.0,
            )
            m = vertices.adiciona(meio)
            arestas_info.setdefault((min(a, m), max(a, m)), info)
            arestas_info.setdefault((min(m, b), max(m, b)), info)

    triangulos = list(malha.tris)
    if aresta_maxima and aresta_maxima > 0:
        # isenção por ponto prioritário (>= 5): triângulo incidente fica
        prios = vertices.prioridades
        isentos = [tid for tid, t in enumerate(triangulos)
                   if any(prios[v] >= LIMIAR_ISENCAO_PONTO for v in t)]
        triangulos = filtra_aresta_maxima(
            vertices.pontos, triangulos, aresta_maxima, isentos)

    impostas = sorted(e for e in arestas_info if malha.tem(*e))
    dt = time.time() - t0
    estatisticas = {
        "vertices": len(vertices.pontos),
        "triangulos": len(triangulos),
        "breaklines": len(cadeias),
        "arestas_impostas": len(impostas),
        "arestas_falhadas": len([e for e in arestas_info if not malha.tem(*e)]),
        "densificacao": passo,
        "segundos": round(dt, 3),
    }
    return {
        "vertices": np.array(vertices.pontos),
        "triangulos": np.array(triangulos, dtype=int),
        "arestas_impostas": impostas,
        "falhas": [e for e in arestas_info if not malha.tem(*e)],
        "falhas_info": [
            (a, b, arestas_info[(a, b)][0], arestas_info[(a, b)][1])
            for (a, b) in arestas_info if not malha.tem((a, b)[0], (a, b)[1])
        ],
        "estatisticas": estatisticas,
    }
