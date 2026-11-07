# SPDX-License-Identifier: LGPL-2.1-or-later
"""Modelo de dados de apresentação do perfil (Fase 1 da vista profissional).

Funções PURAS sobre a amostra do Perfil (``[{estacao, x, y, z}]`` —
exactamente os ``Pontos`` já produzidos pelo objecto): segmentos com
Δs/Δz/i%/1:n/L e casos-limite tratados, formatadores (estações
quilométricas ``PK 0+000``, declives ``−2.50%``, razões ``1:40``) e
pontos notáveis para rótulos de cota. Nada aqui altera a amostragem.
"""
from __future__ import annotations

import math

MINIMO_ROTULO_PREDEFINIDO = 20.0    # m — segmentos mais curtos não levam rótulo
MAXIMO_NOTAVEIS = 40                # tecto de rótulos de cota por vista
SEM_DECLIVE = 0.005                 # |i%| abaixo disto é "0.00%" (sem −0.00%)
TOLERANCIA_RAZAO_INTEIRA = 0.05     # 1:n sai inteiro se |n − round(n)| ≤ isto


# ------------------------------------------------------------- formatadores
def formato_estacao(estacao: float, prefixo: str = "PK ") -> str:
    """Estação em notação quilométrica: ``50`` → ``PK 0+050`` (estações
    ≥ 0; arredondamento ao metro)."""
    metros = int(round(estacao))
    return f"{prefixo}{metros // 1000}+{metros % 1000:03d}"


def formato_declive(i_pct) -> str | None:
    """Declive com sinal: ``-2.50%`` / ``+2.50%``; ``0.00%`` perto do
    zero (nunca ``-0.00%``); ``None`` devolve ``None`` (vertical/inválido)."""
    if i_pct is None:
        return None
    if abs(i_pct) < SEM_DECLIVE:
        return "0.00%"
    return f"{i_pct:+.2f}%"


def formato_razao(i_pct) -> str | None:
    """Razão do declive ``1:n`` com ``n = 100/|i%|`` — inteiro quando
    cai na tolerância, senão 1 decimal. ``None`` se horizontal
    (|i%| < SEM_DECLIVE), vertical/inválido ou |i%| ≥ 100 (a
    percentagem chega)."""
    if i_pct is None or abs(i_pct) < SEM_DECLIVE or abs(i_pct) >= 100.0:
        return None
    n = 100.0 / abs(i_pct)
    inteiro = round(n)
    if abs(n - inteiro) <= TOLERANCIA_RAZAO_INTEIRA:
        return f"1:{inteiro:.0f}"
    return f"1:{n:.1f}"


def formato_comprimento(comprimento) -> str:
    """Comprimento/distância humana: ``50 m`` (≥ 10 m, inteiro),
    ``12.3 m`` (< 10 m, 1 decimal); ``None`` → ``—``."""
    if comprimento is None:
        return "—"
    if comprimento >= 10.0:
        return f"{comprimento:.0f} m"
    return f"{comprimento:.1f} m"


# ---------------------------------------------------------------- segmentos
def segmentos_do_perfil(pontos, minimo_rotulo: float = MINIMO_ROTULO_PREDEFINIDO):
    """Segmentos entre amostras CONSECUTIVAS (as falhas quebram).

    Cada segmento é ``{"estacao0", "estacao1", "ds", "dz", "i_pct",
    "razao", "comprimento", "valido", "rotular"}``:

    - ``valido=False`` quando algum extremo tem ``z=None`` (a falha
      propaga-se aos dois pares adjacentes): ``dz``/``i_pct``/
      ``comprimento`` ficam ``None`` e a banda mostra «—»; ``ds``
      mantém-se (as distâncias continuam a somar);
    - ``Δs = 0`` (estações duplicadas) é FUNDIDO: o par não gera
      segmento — um segmento vertical verdadeiro não existe numa
      função da estação e o guard cobre o caso residual;
    - ``i_pct`` = ``100·Δz/Δs`` com sinal; ``razao`` = formato_razao;
    - ``rotular=True`` nos válidos com ``ds ≥ minimo_rotulo``
      (distância HORIZONTAL — o espaço do rótulo depende dela, não do
      comprimento real).
    """
    segmentos = []
    for atual, seguinte in zip(pontos or [], (pontos or [])[1:]):
        ds = float(seguinte["estacao"]) - float(atual["estacao"])
        if ds <= 1e-9:                       # duplicado/vertical: funde
            continue
        comum = {"estacao0": atual["estacao"], "estacao1": seguinte["estacao"],
                 "ds": ds, "dz": None, "i_pct": None, "razao": None,
                 "comprimento": None, "valido": False, "rotular": False}
        if atual["z"] is None or seguinte["z"] is None:
            segmentos.append(comum)          # falha: célula «—» na banda
            continue
        dz = float(seguinte["z"]) - float(atual["z"])
        comum.update({
            "dz": dz,
            "z0": atual["z"],
            "z1": seguinte["z"],
            "i_pct": 100.0 * dz / ds,
            "comprimento": math.hypot(ds, dz),
            "valido": True,
            "rotular": ds >= max(float(minimo_rotulo), 0.0),
        })
        comum["razao"] = formato_razao(comum["i_pct"])
        segmentos.append(comum)
    return segmentos


# ---------------------------------------------------------- pontos notáveis
def pontos_notaveis(pontos, espacamento_minimo: float = 0.0,
                    maximo: int = MAXIMO_NOTAVEIS):
    """Âncoras de rótulo de cota: início, fim e extremos locais.

    Extremo local = amostra com cota cujo desnível muda de sinal nos
    vizinhos válidos (cume/fundo). Anti-sobreposição: entre âncoras
    médias medeia pelo menos ``espacamento_minimo`` (início e fim são
    obrigatórios e podem ficar mais próximos); acima de ``maximo``
    guardam-se os extremos de maior proeminência (o menor dos |Δz|
    adjacentes). O ``lado`` alterna cima/baixo ao longo da estação
    (rótulos nunca empilhados do mesmo lado). Devolve
    ``[{"estacao", "x", "y", "z", "lado", "motivo"}]``.
    """
    validos = [p for p in (pontos or []) if p["z"] is not None]
    if not validos:
        return []

    # extremos locais (mudança de sinal do desnível em tríades válidas)
    extremos = []
    for i in range(1, len(validos) - 1):
        d0 = validos[i]["z"] - validos[i - 1]["z"]
        d1 = validos[i + 1]["z"] - validos[i]["z"]
        if d0 * d1 < 0.0:
            extremos.append((min(abs(d0), abs(d1)), validos[i]))

    if len(extremos) > max(0, maximo - 2):
        extremos.sort(key=lambda t: -t[0])           # maior proeminência
        extremos = extremos[:max(0, maximo - 2)]
    meio = [p for _, p in sorted(extremos, key=lambda t: t[1]["estacao"])]

    keep = [validos[0]]
    ultima = float(validos[0]["estacao"])
    for p in meio:
        if float(p["estacao"]) - ultima >= espacamento_minimo:
            keep.append(p)
            ultima = float(p["estacao"])
    if len(validos) > 1 and validos[-1] is not keep[-1]:
        keep.append(validos[-1])                     # fim é obrigatório

    saida, lado = [], "cima"
    primeiro, ultimo = validos[0]["estacao"], validos[-1]["estacao"]
    viu_inicio = False
    for p in keep:
        if not viu_inicio and p["estacao"] == primeiro:
            motivo = "inicio"
            viu_inicio = True
        elif p["estacao"] == ultimo and len(validos) > 1:
            motivo = "fim"
        else:
            motivo = "extremo"
        saida.append({"estacao": p["estacao"], "x": p["x"], "y": p["y"],
                      "z": p["z"], "lado": lado, "motivo": motivo})
        lado = "baixo" if lado == "cima" else "cima"
    return saida
