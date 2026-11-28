# SPDX-License-Identifier: LGPL-2.1-or-later
"""Perfis longitudinais do terreno (R8): motor puro de amostragem.

Recebe a geometria horizontal de uma Polilinha (``pontos`` e
``conectores`` do :func:`~freecad.topografia.objetos.polilinha.
resolve_vertices`, em ABSOLUTAS) e o ``ModeloTIN`` de uma superfície
(vértices/triângulos absolutos) e devolve a amostra de cotas por
estação — o perfil do terreno existente ao longo do alinhamento.

Tudo aqui é testável em consola (sem FreeCAD): o arco de 3 pontos é o
mesmo que a Polilinha desenha (``Part.Arc(a, m, b)`` — validado por
cross-check nos testes), as estações são globais desde o início do
traçado e a amostragem usa um índice espacial por grelha (o
``interp_z`` linear da terraplenagem é O(triângulos) por consulta e
não escala para TINs grandes).
"""
from __future__ import annotations

import math

import numpy as np

INTERVALO_MINIMO = 0.1   # m — evita listas gigantes em Pontos


def _dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _colineares(a, b, c) -> bool:
    """True se b está (praticamente) sobre o segmento a-c — a mesma
    tolerância do ``_colineares`` da polilinha (distância ≤ 1 µm)."""
    ax, ay = a[0] - c[0], a[1] - c[1]
    bx, by = b[0] - c[0], b[1] - c[1]
    area = abs(ax * by - ay * bx)
    base = (ax * ax + ay * ay) ** 0.5
    return base <= 1e-12 or area / base <= 1e-6


# ------------------------------------------------------------------ arcos
def arco_de_tres_pontos(a, m, b):
    """Arco que passa por ``m`` entre ``a`` e ``b`` (o da Polilinha).

    Devolve ``{"centro": (x, y), "raio": r, "ang_ini": t0, "delta": dt,
    "comprimento": L}`` onde ``delta`` é o ângulo varrido COM SINAL
    (positivo = contrário aos ponteiros); a varredura escolhida é a que
    contém ``m`` — exactamente o arco do ``Part.Arc(a, m, b)``.
    Pontos colineares (ou coincidentes) devolvem ``None``: o chamador
    degrada para linha.
    """
    if _colineares(a, m, b) or _dist(a, b) <= 0.0:
        return None
    d = 2.0 * (a[0] * (m[1] - b[1]) + m[0] * (b[1] - a[1])
               + b[0] * (a[1] - m[1]))
    if abs(d) < 1e-12:
        return None
    a2 = a[0] * a[0] + a[1] * a[1]
    m2 = m[0] * m[0] + m[1] * m[1]
    b2 = b[0] * b[0] + b[1] * b[1]
    cx = (a2 * (m[1] - b[1]) + m2 * (b[1] - a[1])
          + b2 * (a[1] - m[1])) / d
    cy = (a2 * (b[0] - m[0]) + m2 * (a[0] - b[0])
          + b2 * (m[0] - a[0])) / d
    raio = _dist((cx, cy), a)
    if raio <= 0.0:
        return None

    t0 = math.atan2(a[1] - cy, a[0] - cx)
    tm = math.atan2(m[1] - cy, m[0] - cx)
    t1 = math.atan2(b[1] - cy, b[0] - cx)
    dois_pi = 2.0 * math.pi
    d1 = (t1 - t0) % dois_pi          # varredura CCW a→b
    dm = (tm - t0) % dois_pi          # posição de m nessa varredura
    delta = d1 if dm <= d1 else d1 - dois_pi   # CW se m está na outra
    comprimento = raio * abs(delta)
    if comprimento <= 1e-9:
        return None
    return {"centro": (cx, cy), "raio": raio, "ang_ini": t0,
            "delta": delta, "comprimento": comprimento}


# -------------------------------------------------------------- segmentos
def segmentos(pontos, conectores, fechada=False):
    """Segmentos avaliáveis do traçado, por ordem, com estação acumulada.

    Cada segmento é ``("linha", p0, p1, s0, s1)`` ou
    ``("arco", arco, p0, p1, s0, s1)`` (``arco`` de
    :func:`arco_de_tres_pontos`; ``p0``/``p1`` são os extremos absolutos
    — úteis para dar à vista 2D). O fecho recto de uma polilinha
    fechada é acrescentado aqui (o ``resolve_vertices`` NÃO o traz nos
    ``conectores`` — ver ``_edges_locais`` da polilinha).
    """
    segs = []
    s = 0.0
    for c in conectores or []:
        if c[0] == "linha":
            a, b = pontos[c[1]], pontos[c[2]]
            comprimento = _dist(a, b)
            if comprimento <= 1e-9:
                continue
            segs.append(("linha", a, b, s, s + comprimento))
            s += comprimento
        else:                                   # ("arco", i, m, j)
            a, m, b = pontos[c[1]], pontos[c[2]], pontos[c[3]]
            arco = arco_de_tres_pontos(a, m, b)
            if arco is None:                    # segurança extra: linha
                comprimento = _dist(a, b)
                if comprimento <= 1e-9:
                    continue
                segs.append(("linha", a, b, s, s + comprimento))
            else:
                comprimento = arco["comprimento"]
                segs.append(("arco", arco, a, b, s, s + comprimento))
            s += comprimento
    if (fechada and len(pontos) >= 2
            and _dist(pontos[0], pontos[-1]) > 1e-9):
        comprimento = _dist(pontos[-1], pontos[0])
        segs.append(("linha", pontos[-1], pontos[0],
                     s, s + comprimento))
        s += comprimento
    return segs


def comprimento_total(segs) -> float:
    return segs[-1][-1] if segs else 0.0


def avalia(segs, s: float):
    """Ponto ``(x, y)`` do traçado na estação acumulada ``s`` (limitada
    a [0, comprimento])."""
    if not segs:
        return None
    s = min(max(s, 0.0), comprimento_total(segs))
    for seg in segs:
        if s <= seg[-1] + 1e-12:
            s0, s1 = seg[-2], seg[-1]
            t = 0.0 if s1 <= s0 else (s - s0) / (s1 - s0)
            if seg[0] == "linha":
                a, b = seg[1], seg[2]
            else:
                arco = seg[1]
                ang = arco["ang_ini"] + t * arco["delta"]
                cx, cy = arco["centro"]
                return (cx + arco["raio"] * math.cos(ang),
                        cy + arco["raio"] * math.sin(ang))
            return (a[0] + (b[0] - a[0]) * t,
                    a[1] + (b[1] - a[1]) * t)
    return None


def estacoes(comprimento: float, intervalo: float):
    """Estações globais desde o início: ``[0, i, 2i, …]`` + sempre o
    comprimento final; arredondadas a 6 casas (padrão da terraplenagem)."""
    intervalo = max(float(intervalo), INTERVALO_MINIMO)
    if comprimento <= 1e-9:
        return [0.0]
    saida, s = [], 0.0
    while s < comprimento - 1e-6:
        saida.append(round(s, 6))
        s += intervalo
    saida.append(round(comprimento, 6))
    if len(saida) >= 2 and saida[-1] == saida[-2]:
        saida.pop()
    return saida


# ------------------------------------------------- amostragem na superfície
def indice_espacial(modelo_tin: dict) -> dict:
    """Índice por grelha dos triângulos do ``ModeloTIN`` (bboxes).

    Célula ≈ extensão/sqrt(n) (padrão do TinSamplingService do
    CorridorRoad, 4–128 células por eixo); a consulta fica O(1) por
    ponto em vez de O(triângulos).
    """
    vertices = np.asarray(modelo_tin["vertices"], dtype=float)
    triangulos = np.asarray(modelo_tin["triangulos"], dtype=np.int64)
    xy = vertices[triangulos][:, :, :2]         # (n, 3, 2)
    mins = xy.min(axis=1)
    maxs = xy.max(axis=1)
    gmin = mins.min(axis=0)
    gmax = maxs.max(axis=0)
    n = len(triangulos)
    ncel = int(max(4, min(128, math.ceil(math.sqrt(n)))))
    celula = float(max(np.max(gmax - gmin) / ncel, 1e-9))
    grade = {}
    for t in range(n):
        ix0 = int((mins[t][0] - gmin[0]) // celula)
        ix1 = int((maxs[t][0] - gmin[0]) // celula)
        iy0 = int((mins[t][1] - gmin[1]) // celula)
        iy1 = int((maxs[t][1] - gmin[1]) // celula)
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                grade.setdefault((ix, iy), []).append(t)
    return {"vertices": vertices, "triangulos": triangulos,
            "gmin": gmin, "celula": celula, "grade": grade}


def interp_z_indice(indice: dict, x: float, y: float):
    """Cota Z interpolada baricêntricamente em ``(x, y)`` — a MESMA
    matemática e tolerâncias do ``terraplenagem.interp_z`` (brute
    force), com procura apenas nos triângulos da célula. ``None`` fora
    do domínio triangulado."""
    if indice is None:
        return None
    ix = int((x - indice["gmin"][0]) // indice["celula"])
    iy = int((y - indice["gmin"][1]) // indice["celula"])
    candidatos = indice["grade"].get((ix, iy))
    if not candidatos:
        return None
    vertices = indice["vertices"]
    triangulos = indice["triangulos"]
    for t in candidatos:
        ia, ib, ic = (int(triangulos[t][0]), int(triangulos[t][1]),
                      int(triangulos[t][2]))
        pa, pb, pc = vertices[ia], vertices[ib], vertices[ic]
        d = ((pb[1] - pc[1]) * (pa[0] - pc[0])
             + (pc[0] - pb[0]) * (pa[1] - pc[1]))
        if abs(d) < 1e-15:
            continue
        u = ((pb[1] - pc[1]) * (x - pc[0])
             + (pc[0] - pb[0]) * (y - pc[1])) / d
        if u < -1e-9:
            continue
        v = ((pc[1] - pa[1]) * (x - pc[0])
             + (pa[0] - pc[0]) * (y - pc[1])) / d
        if v < -1e-9 or u + v > 1 + 1e-9:
            continue
        return float(u * pa[2] + v * pb[2] + (1 - u - v) * pc[2])
    return None


def amostra_perfil(modelo_tin: dict, pontos, conectores, intervalo: float,
                   fechada: bool = False) -> dict:
    """Perfil do terreno ao longo do traçado, por estação.

    ``pontos``/``conectores`` vêm do ``resolve_vertices`` da Polilinha
    (ABSOLUTAS). Devolve ``{"pontos": [{"estacao", "x", "y", "z"}]``
    (``z=None`` nas estações fora da superfície — as falhas)`,
    "falhas": n, "comprimento": L}`. O índice espacial é construído
    UMA vez por chamada.
    """
    segs = segmentos(pontos, conectores, fechada)
    comprimento = comprimento_total(segs)
    ests = estacoes(comprimento, intervalo)
    tris = modelo_tin.get("triangulos") if modelo_tin else None
    indice = indice_espacial(modelo_tin) if tris is not None and len(tris) else None
    saida, falhas = [], 0
    for s in ests:
        x, y = avalia(segs, s)
        z = interp_z_indice(indice, x, y)
        if z is None:
            falhas += 1
        saida.append({"estacao": s, "x": x, "y": y, "z": z})
    return {"pontos": saida, "falhas": falhas, "comprimento": comprimento}


def limites(pontos_amostrados):
    """``(estacao0, estacaoF, zmin, zmax)`` da amostra — a amplitude de
    estações cobre TODO o alinhamento (falhas incluídas); a de cotas
    só os pontos com cota. ``None`` se não há nenhuma cota."""
    com_z = [p for p in pontos_amostrados if p["z"] is not None]
    if not com_z:
        return None
    estacoes_ = [p["estacao"] for p in pontos_amostrados]
    cotas = [p["z"] for p in com_z]
    return (min(estacoes_), max(estacoes_), min(cotas), max(cotas))
