# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes do motor com prioridades (M5/R7): cruzamentos resolvidos por
prioridade, ordem de imposição, isenções do filtro ArestaMaxima e
retrocompatibilidade das entradas antigas."""
from __future__ import annotations

import numpy as np

from freecad.topografia.triangulacao import (
    _resolve_cruzamentos,
    triangula,
)


def _cruzam_as_arestas(res, cadeias):
    """True se alguma aresta da malha cruza algum segmento das cadeias."""
    from freecad.topografia.triangulacao import _cruzam

    vertices = res["vertices"]
    segs = []
    for c in cadeias:
        for p, q in zip(c[:-1], c[1:]):
            segs.append((p[:2], q[:2]))
    for a, b, _ in res["triangulos"]:
        for u, w in ((a, b), (b, _), (a, _)):
            p2, q2 = tuple(vertices[u][:2]), tuple(vertices[w][:2])
            if p2 == q2:
                continue
            for p, q in segs:
                if _cruzam(p2, q2, p, q):
                    return True
    return False


# ------------------------------------------------- retrocompatibilidade
def test_breaklines_como_sequencias_continuam_a_funcionar():
    pontos = [(-10.0, -10.0, 0.0), (10.0, -10.0, 0.0), (10.0, 10.0, 0.0),
              (-10.0, 10.0, 0.0), (0.0, 0.0, 8.0)]
    breakline = [[(-10.0, -10.0, 0.0), (0.0, 0.0, 8.0), (10.0, 10.0, 0.0)]]
    res = triangula(pontos, breaklines=breakline)
    assert res["estatisticas"]["arestas_falhadas"] == 0
    assert res["estatisticas"]["arestas_impostas"] > 0
    assert "falhas_info" in res


def test_dict_sem_prioridade_equivale_a_sequencia():
    pontos = [(-10.0, -10.0, 0.0), (10.0, -10.0, 0.0), (10.0, 10.0, 0.0),
              (-10.0, 10.0, 0.0), (0.0, 0.0, 8.0)]
    cadeia = [[(-10.0, -10.0, 0.0), (0.0, 0.0, 8.0), (10.0, 10.0, 0.0)]]
    a = triangula(pontos, breaklines=cadeia)
    b = triangula(pontos, breaklines=[
        {"pontos": cadeia[0], "prioridade": 0}])
    assert len(a["vertices"]) == len(b["vertices"])
    assert len(a["triangulos"]) == len(b["triangulos"])


# ------------------------------------------------- cruzamentos (M5)
def _cruzadas(prio_ns, prio_ew):
    """Duas breaklines que se cruzam em (0,0): NS sobe 0->10, EW plana a 100."""
    ns = {"pontos": [(0.0, -5.0, 0.0), (0.0, 5.0, 10.0)],
          "prioridade": prio_ns, "etiqueta": "NS"}
    ew = {"pontos": [(-5.0, 0.0, 100.0), (5.0, 0.0, 100.0)],
          "prioridade": prio_ew, "etiqueta": "EW"}
    # densificação 100 m = sem intermédios (o passo auto com pontos=[]
    # seria 1 m e esconderia o nó de partilha na multidão)
    res = triangula([], breaklines=[ns, ew], densificacao=100.0)
    return res


def test_cruzamento_partilha_no_com_prioridade_alta():
    res = _cruzadas(prio_ns=9, prio_ew=0)
    assert res["estatisticas"]["arestas_falhadas"] == 0
    # 4 extremos + 1 nó partilhado; sem subdivisões cegas
    assert len(res["vertices"]) == 5
    # a cota do nó vem da cadeia NS (prioridade 9): z=5 no meio de 0->10
    nos = [tuple(np.round(v, 6)) for v in res["vertices"]]
    assert (0.0, 0.0, 5.0) in nos


def test_trocar_prioridades_muda_a_cota_do_cruzamento():
    """Efeito observável e reproduzível de R7 na malha."""
    alta_ns = _cruzadas(prio_ns=9, prio_ew=1)
    alta_ew = _cruzadas(prio_ns=1, prio_ew=9)
    nos_ns = [tuple(np.round(v, 6)) for v in alta_ns["vertices"]]
    nos_ew = [tuple(np.round(v, 6)) for v in alta_ew["vertices"]]
    assert (0.0, 0.0, 5.0) in nos_ns   # NS manda: interpolada a meio (z=5)
    assert (0.0, 0.0, 100.0) in nos_ew  # EW manda: plana a 100


def test_cruzamento_auto_interseccao_e_resolvida():
    # cadeia em X: (0,-5)->(0,5) e salto (-5,0)->(5,0) na MESMA cadeia
    cadeia = {"pontos": [(0.0, -5.0, 0.0), (0.0, 5.0, 10.0),
                         (0.0, 5.0, 10.0), (-5.0, 0.0, 100.0),
                         (5.0, 0.0, 100.0)],
              "prioridade": 3}
    res = triangula([], breaklines=[cadeia])
    assert res["estatisticas"]["arestas_falhadas"] == 0


def test_resolve_cruzamentos_insere_vertice_na_interseccao():
    cadeias = [
        ([(0.0, -5.0, 0.0), (0.0, 5.0, 10.0)], 9, "NS"),
        ([(-5.0, 0.0, 100.0), (5.0, 0.0, 100.0)], 0, "EW"),
    ]
    saida = _resolve_cruzamentos(cadeias)
    assert len(saida[0][0]) == 3  # NS dividida no nó
    assert len(saida[1][0]) == 3  # EW dividida no nó
    # cota do nó vem da NS (prioridade 9)
    assert saida[0][0][1] == (0.0, 0.0, 5.0)
    assert saida[1][0][1] == (0.0, 0.0, 5.0)


def test_malha_nao_tem_arestas_a_cruzar_cadeias_cruzadas():
    ns = {"pontos": [(0.0, -5.0, 0.0), (0.0, 5.0, 10.0)], "prioridade": 9}
    ew = {"pontos": [(-5.0, 0.0, 100.0), (5.0, 0.0, 100.0)], "prioridade": 0}
    res = triangula([], breaklines=[ns, ew])
    cadeias = [ns["pontos"], ew["pontos"]]
    assert not _cruzam_as_arestas(res, cadeias)


# ------------------------------------------------- isenções (R7)
def _grelha_com_ponto_remoto():
    xx, yy = np.meshgrid(np.arange(0.0, 101.0, 10.0),
                         np.arange(0.0, 101.0, 10.0))
    zz = np.full(xx.size, 10.0)
    pontos = list(zip(xx.ravel(), yy.ravel(), zz))
    # ponto isolado a ~25 m do vizinho mais próximo
    pontos.append((50.0, 120.0, 10.0))
    return pontos


def test_aresta_maxima_filtra_o_ponto_remoto_sem_prioridade():
    res = triangula(_grelha_com_ponto_remoto(), aresta_maxima=15.0)
    # o ponto remoto (50, 120) não aparece em nenhum triângulo
    remoto = next(i for i, v in enumerate(res["vertices"])
                  if round(v[0]) == 50 and round(v[1]) == 120)
    assert all(remoto not in t for t in res["triangulos"])


def test_ponto_prioritario_isento_do_filtro_aresta_maxima():
    pontos = _grelha_com_ponto_remoto()
    prioridades = [0] * (len(pontos) - 1) + [5]
    res = triangula(pontos, prioridades_pontos=prioridades,
                    aresta_maxima=15.0)
    remoto = next(i for i, v in enumerate(res["vertices"])
                  if round(v[0]) == 50 and round(v[1]) == 120)
    assert any(remoto in t for t in res["triangulos"])  # manteve-se


def test_ponto_prioridade_abaixo_do_limiar_nao_isenta():
    pontos = _grelha_com_ponto_remoto()
    prioridades = [0] * (len(pontos) - 1) + [4]  # abaixo de 5
    res = triangula(pontos, prioridades_pontos=prioridades,
                    aresta_maxima=15.0)
    remoto = next(i for i, v in enumerate(res["vertices"])
                  if round(v[0]) == 50 and round(v[1]) == 120)
    assert all(remoto not in t for t in res["triangulos"])


def test_desempate_de_duplicados_pela_prioridade():
    # semântica do mecanismo: coincidência ao nível do dedup (6 casas 3D),
    # o vértice de maior prioridade prevalece (coordenadas e prioridade)
    from freecad.topografia.triangulacao import _ConjuntoVertices

    c = _ConjuntoVertices()
    c.adiciona((5.0, 5.0, 7.0000004), prioridade=0)
    c.adiciona((5.0, 5.0, 7.0000001), prioridade=9)
    assert c.pontos[0] == (5.0, 5.0, 7.0000001)
    assert c.prioridades[0] == 9
    assert len(c.pontos) == 1
    # sem prioridade maior: o primeiro fica (comportamento de sempre)
    c.adiciona((5.0, 5.0, 7.0000009), prioridade=0)
    assert c.pontos[0] == (5.0, 5.0, 7.0000001)
