# SPDX-License-Identifier: LGPL-2.1-or-later
"""Objecto VistaPerfil: a folha do perfil DEITADA no plano XY (z=0).

O «objecto perfil» posicionável: a folha vive directamente no desenho
(estações ao longo de +X, cotas ao longo de +Y com exagero ×k, âncora no
``Posicao`` — tipicamente z=0, escolhível com um clique na vista 3D).
A grelha não é uma Shape opaca: **cada traço é um Draft Line e cada
rótulo um Draft Text, filhos do objecto** (aninhados na árvore,
seleccionáveis/editáveis um a um — o padrão dos Pontos do
Levantamento), sincronizados de forma idempotente a cada recompute:
bookkeeping por Label, remove os stalados, actualiza in place, cria os
faltantes — nunca duplica.

A geometria da folha vive em :func:`geometria_folha` (pura, mm); o
modelo de segmentos/declives vem de :mod:`..perfil_dados`. O TechDraw
saiu (v0.4.0) — a folha é 100% desenho.
"""
from __future__ import annotations

import datetime
import math

import FreeCAD as App

from ..i18n import tr
from ..perfis import limites
from ..perfil_dados import (
    MINIMO_ROTULO_PREDEFINIDO,
    formato_comprimento,
    formato_declive,
    formato_estacao as _formato_estacao,
    formato_razao,
    pontos_notaveis,
    segmentos_do_perfil,
)

# re-export para compatibilidade de imports (tests importam daqui)
formato_estacao = _formato_estacao

MAXIMO_LINHAS_GRELHA = 400   # cap de densidade: acima disto dobra os intervalos
ALTURA_BANDA = 8.0           # mm por banda de dados
FOLGA_ROTULOS_ESTACAO = 10.0  # mm — tira de rótulos de estação sob a moldura
ALTURA_ESCALA = 12.0         # mm — área da escala gráfica
ALTURA_TITULO = 14.0         # mm — tira de título


# ----------------------------------------------------------- funções puras
def _multiplos(inicio: float, fim: float, passo: float):
    """Múltiplos de ``passo`` (alinhados a 0) em [inicio, fim]."""
    primeiro = math.ceil(inicio / passo - 1e-9) * passo
    saida, valor = [], primeiro
    while valor <= fim + 1e-9 * passo:
        saida.append(round(valor, 6))
        valor += passo
    return saida


def _cota_na_estacao(pontos, estacao: float):
    """Cota interpolada na estação, entre amostras válidas que a
    enquadram (``None`` na falha, extremo ou fora da amostra)."""
    anterior = None
    for p in pontos:
        if p["estacao"] == estacao:
            return p["z"]
        if p["estacao"] > estacao:
            if anterior is None or anterior["z"] is None or p["z"] is None:
                return None
            t = ((estacao - anterior["estacao"])
                 / (p["estacao"] - anterior["estacao"]))
            return anterior["z"] + t * (p["z"] - anterior["z"])
        anterior = p
    return None


def _declive_do_intervalo(segmentos, a: float, b: float):
    """Declive médio (i%) ponderado pela sobreposição em estação dos
    segmentos válidos dentro de [a, b] (``None`` sem nada válido)."""
    soma, peso = 0.0, 0.0
    for s in segmentos:
        if not s["valido"]:
            continue
        w = min(s["estacao1"], b) - max(s["estacao0"], a)
        if w > 1e-9:
            soma += s["i_pct"] * w
            peso += w
    return soma / peso if peso > 1e-9 else None


def _texto_declive(declive, razao) -> str:
    """Rótulo de declive de célula/banda: ``-2.50% · 1:40``."""
    texto = formato_declive(declive) or "—"
    if razao:
        texto += f" · {razao}"
    return texto


def geometria_folha(pontos, escala_h=1.0, exagero=10, i_est=50.0,
                    i_cota=5.0, maximo_linhas=MAXIMO_LINHAS_GRELHA,
                    minimo_rotulo=MINIMO_ROTULO_PREDEFINIDO):
    """Geometria da folha em unidades de desenho (pura; a 1:1 = metros).

    Devolve ``None`` sem cotas; caso contrário, além das chaves
    históricas (``largura``, ``altura``, ``estacoes``, ``cotas``,
    ``est0``, ``z_base``, ``k_h``, ``trajos``, ``dilatado``):
    ``k_v`` (mm por metro de cota, com exagero), ``cotas_estacoes``
    (cota interpolada em cada estação-mestre), ``celulas`` (intervalos
    entre estações-mestre com comprimento/declive médio/razão),
    ``altura_bandas``/``altura_escala``/``altura_titulo``/``altura_total``
    e ``segmentos`` (o modelo de :func:`segmentos_do_perfil`). Os
    intervalos da grelha dobram até a densidade caber em
    ``maximo_linhas`` (assinado em ``dilatado``).
    """
    lim = limites(pontos)
    if lim is None:
        return None
    est0, est_fim, zmin, zmax = lim
    escala_h = max(float(escala_h), 1.0)
    exagero = max(int(exagero), 1)
    i_est = max(float(i_est), 0.1)
    i_cota = max(float(i_cota), 0.1)

    dilatado = False
    while True:
        estacoes_ = _multiplos(est0, est_fim, i_est)
        z_base = math.floor(zmin / i_cota + 1e-9) * i_cota
        z_topo = math.ceil(zmax / i_cota - 1e-9) * i_cota
        cotas = _multiplos(z_base, z_topo, i_cota)
        if (len(estacoes_) + len(cotas) <= maximo_linhas
                or (len(estacoes_) <= 2 and len(cotas) <= 2)):
            break
        i_est *= 2.0
        i_cota *= 2.0
        dilatado = True

    k_h = 1.0 / escala_h        # m reais -> unidades de desenho (1:N; 1:1 = tamanho real)
    k_v = k_h * exagero                           # m de cota (com exagero)
    largura = (est_fim - est0) * k_h
    altura = (z_topo - z_base) * k_v

    def x_mm(estacao):
        return (estacao - est0) * k_h

    def y_mm(cota):
        return (cota - z_base) * k_v

    trajos, corrida = [], []
    for p in pontos:
        if p["z"] is None:
            if len(corrida) >= 2:
                trajos.append(corrida)
            corrida = []
        else:
            corrida.append((x_mm(p["estacao"]), y_mm(p["z"])))
    if len(corrida) >= 2:
        trajos.append(corrida)

    segmentos = segmentos_do_perfil(pontos, minimo_rotulo=minimo_rotulo)
    celulas = []
    pares = list(zip(estacoes_[:-1], estacoes_[1:]))
    if estacoes_ and estacoes_[-1] < est_fim - 1e-6:
        # célula parcial final: da última estação-mestre ao fim do perfil
        pares.append((estacoes_[-1], est_fim))
    for est_a, est_b in pares:
        declive = _declive_do_intervalo(segmentos, est_a, est_b)
        celulas.append({
            "estacao0": est_a, "estacao1": est_b,
            "x0": x_mm(est_a), "x1": x_mm(est_b),
            "comprimento": est_b - est_a,
            "declive": declive, "razao": formato_razao(declive),
        })
    cotas_estacoes = [(e, _cota_na_estacao(pontos, e)) for e in estacoes_]

    altura_bandas = 3 * ALTURA_BANDA
    return {"largura": largura, "altura": altura,
            "estacoes": estacoes_, "cotas": cotas,
            "est0": est0, "z_base": z_base, "k_h": k_h, "k_v": k_v,
            "trajos": trajos, "dilatado": dilatado,
            "cotas_estacoes": cotas_estacoes, "celulas": celulas,
            "segmentos": segmentos,
            "altura_bandas": altura_bandas,
            "altura_escala": ALTURA_ESCALA, "altura_titulo": ALTURA_TITULO,
            "altura_total": (altura + FOLGA_ROTULOS_ESTACAO
                             + altura_bandas + ALTURA_ESCALA + ALTURA_TITULO)}


# --------------------------------------------------- desenho (mm de folha)
def linhas_da_grelha(folha):
    """{chave: (p1, p2)} da moldura + verticais/horizontais interiores."""
    largura, altura = folha["largura"], folha["altura"]
    linhas = {
        "moldura_baixo": ((0.0, 0.0), (largura, 0.0)),
        "moldura_direita": ((largura, 0.0), (largura, altura)),
        "moldura_topo": ((largura, altura), (0.0, altura)),
        "moldura_esquerda": ((0.0, altura), (0.0, 0.0)),
    }
    for estacao in folha["estacoes"]:
        x = (estacao - folha["est0"]) * folha["k_h"]
        if 1e-6 < x < largura - 1e-6:
            linhas[f"grelha_v_{formato_estacao(estacao)}"] = (
                (x, 0.0), (x, altura))
    for cota in folha["cotas"]:
        y = (cota - folha["z_base"]) * folha["k_v"]
        if 1e-6 < y < altura - 1e-6:
            linhas[f"grelha_h_{cota:g}"] = ((0.0, y), (largura, y))
    return linhas


def linhas_do_terreno(folha):
    """{chave: (p1, p2)} da linha do terreno, partida nas falhas."""
    linhas = {}
    for traco in folha["trajos"]:
        for (x0, y0), (x1, y1) in zip(traco[:-1], traco[1:]):
            chave = f"terreno_{(x0 + x1) / 2.0:.6g}"
            linhas[chave] = ((x0, y0), (x1, y1))
    return linhas


def linhas_das_bandas(folha):
    """{chave: (p1, p2)} das bandas de dados + rótulos das células."""
    linhas, textos = {}, {}
    largura = folha["largura"]
    niveis = [-FOLGA_ROTULOS_ESTACAO - i * ALTURA_BANDA for i in range(4)]
    for i, z in enumerate(niveis):                   # horizontais
        linhas[f"banda_h{i}"] = ((0.0, z), (largura, z))
    for estacao in folha["estacoes"]:                # verticais interiores
        x = (estacao - folha["est0"]) * folha["k_h"]
        if 1e-6 < x < largura - 1e-6:
            linhas[f"banda_v_{formato_estacao(estacao)}"] = (
                (x, niveis[0]), (x, niveis[-1]))

    cabecalhos = (("cota", tr("Elev.")), ("dist", tr("Dist.")),
                  ("declive", tr("Slope")))
    for i, (chave, texto) in enumerate(cabecalhos):
        centro = (niveis[i] + niveis[i + 1]) / 2.0
        textos[f"banda_cab_{chave}"] = (texto, (-13.0, centro), None)

    k_h = folha["k_h"]
    for estacao, cota in folha["cotas_estacoes"]:
        x = (estacao - folha["est0"]) * k_h + 1.5
        texto = f"{cota:.2f}" if cota is not None else "—"
        textos[f"banda_cota_{formato_estacao(estacao)}"] = (
            texto, (x, (niveis[0] + niveis[1]) / 2.0), None)
    for cel in folha["celulas"]:
        xc = (cel["x0"] + cel["x1"]) / 2.0
        textos[f"banda_dist_{formato_estacao(cel['estacao0'])}"] = (
            formato_comprimento(cel["comprimento"]),
            (xc, (niveis[1] + niveis[2]) / 2.0), None)
        textos[f"banda_declive_{formato_estacao(cel['estacao0'])}"] = (
            _texto_declive(cel["declive"], cel["razao"]),
            (xc, (niveis[2] + niveis[3]) / 2.0), None)
    return linhas, textos


def linhas_da_escala_grafica(folha):
    """{chave: (p1, p2)} + rótulos da escala gráfica segmentada."""
    linhas, textos = {}, {}
    estacoes_ = folha["estacoes"]
    if len(estacoes_) < 2:
        return linhas, textos
    segmento_m = estacoes_[1] - estacoes_[0]           # m por segmento
    segmento_mm = segmento_m * folha["k_h"]
    n_seg = max(2, min(5, len(estacoes_) - 1))
    z_topo = -FOLGA_ROTULOS_ESTACAO - folha["altura_bandas"] - 7.0
    z_base = z_topo - 4.0
    for i in range(n_seg):
        x0, x1 = i * segmento_mm, (i + 1) * segmento_mm
        linhas[f"escala_caixa_{i}"] = ((x0, z_topo), (x1, z_base))
        if i % 2 == 0:                                 # preenchido (X)
            linhas[f"escala_diag_{i}a"] = ((x0, z_topo), (x1, z_base))
            linhas[f"escala_diag_{i}b"] = ((x0, z_base), (x1, z_topo))
        textos[f"escala_{i}"] = (
            f"{i * segmento_m:.0f}", (x0, z_topo + 2.5), None)
    textos["escala_fim"] = (
        f"{n_seg * segmento_m:.0f} m", (n_seg * segmento_mm, z_topo + 2.5),
        None)
    return linhas, textos


def linhas_do_titulo(folha, nome_projecto, nome_alinhamento, escala_h,
                     exagero):
    """Linha + rótulos da tira de título (com legenda)."""
    linhas, textos = {}, {}
    largura = folha["largura"]
    z_linha = (-FOLGA_ROTULOS_ESTACAO - folha["altura_bandas"]
               - folha["altura_escala"] - 2.0)
    linhas["titulo_linha"] = ((0.0, z_linha), (largura, z_linha))
    z1, z2 = z_linha - 4.0, z_linha - 9.0
    textos["titulo_projecto"] = (nome_projecto, (0.0, z1), None)
    textos["titulo_alinhamento"] = (
        f"{tr('Alignment')}: {nome_alinhamento}", (largura * 0.45, z1), None)
    textos["titulo_data"] = (
        datetime.date.today().isoformat(), (0.0, z2), None)
    textos["titulo_escala"] = (
        f"1:{escala_h:g} (×{exagero})", (largura * 0.45, z2), None)
    x_legenda = largura * 0.8
    linhas["titulo_amostra"] = ((x_legenda, z2), (x_legenda + 12.0, z2))
    textos["titulo_legenda"] = (tr("Existing ground"),
                                (x_legenda + 14.0, z2), None)
    return linhas, textos


def _nome_grupo(obj) -> str:
    return f"Etiquetas_{obj.Name}"


# ------------------------------------------------------------------ objecto
class VistaPerfil:
    """Proxy da folha do perfil: contentor paramétrico dos filhos Draft."""

    def __init__(self, obj):
        self.Type = "Topografia::VistaPerfil"

        obj.addProperty(
            "App::PropertyLink", "Perfil", "Entradas",
            "Perfil de terreno (Topografia::Perfil)").Perfil = None

        obj.addProperty(
            "App::PropertyFloat", "EscalaHorizontal", "Folha",
            "Escala horizontal 1:N em unidades de desenho "
            "(1:1 = folha do tamanho real do perfil)"
        ).EscalaHorizontal = 1.0

        obj.addProperty(
            "App::PropertyIntegerConstraint", "ExageroVertical", "Folha",
            "Exagero da escala vertical (×k)"
        ).ExageroVertical = (10, 1, 50, 1)

        obj.addProperty(
            "App::PropertyFloat", "IntervaloEstacoesGrelha", "Folha",
            "Intervalo das verticais da grelha em m"
        ).IntervaloEstacoesGrelha = 50.0

        obj.addProperty(
            "App::PropertyFloat", "IntervaloCotasGrelha", "Folha",
            "Intervalo das horizontais da grelha em m"
        ).IntervaloCotasGrelha = 5.0

        obj.addProperty(
            "App::PropertyFloat", "ComprimentoMinimoRotulo", "Folha",
            "Comprimento mínimo (m) do segmento para levar rótulo de "
            "declive na linha do terreno"
        ).ComprimentoMinimoRotulo = MINIMO_ROTULO_PREDEFINIDO

        obj.addProperty(
            "App::PropertyVector", "Posicao", "Folha",
            "Canto inferior esquerdo da folha no plano XY "
            "(a folha vive deitada, tipicamente a z=0)"
        ).Posicao = App.Vector(0, -500, 0)

        obj.addProperty(
            "App::PropertyLinkList", "Group", "Saídas",
            "Draft Lines/Texts da grelha — filhos do objecto "
            "(a propriedade Group nativa aninha-os na árvore)"
        ).Group = []

        obj.addProperty(
            "App::PropertyString", "Resumo", "Saídas",
            "Resumo da última folha gerada").Resumo = ""
        obj.setPropertyStatus("Resumo", "ReadOnly")

        obj.Proxy = self

        from ..gui.vistas import ViewProviderVistaPerfil, activa_renderizacao

        activa_renderizacao(obj, ViewProviderVistaPerfil)  # classe (vobj)

    def onDocumentRestored(self, obj):
        self.Type = "Topografia::VistaPerfil"
        # migração: «Filhos» (v0.4.0 inicial) passa para o Group nativo
        if "Group" not in obj.PropertiesList:
            obj.addProperty(
                "App::PropertyLinkList", "Group", "Saídas",
                "Draft Lines/Texts da grelha — filhos do objecto "
                "(a propriedade Group nativa aninha-os na árvore)"
            ).Group = list(getattr(obj, "Filhos", None) or [])
        if "Filhos" in obj.PropertiesList:
            try:
                obj.removeProperty("Filhos")
            except Exception:
                pass
        if "ComprimentoMinimoRotulo" not in obj.PropertiesList:
            obj.addProperty(
                "App::PropertyFloat", "ComprimentoMinimoRotulo", "Folha",
                "Comprimento mínimo (m) do segmento para levar rótulo de "
                "declive na linha do terreno"
            ).ComprimentoMinimoRotulo = MINIMO_ROTULO_PREDEFINIDO

    # -------------------------------------------------------------- execute
    def execute(self, obj):
        if obj.Document.RecomputesFrozen:
            return
        perfil = obj.Perfil
        pontos = getattr(perfil, "Pontos", None) if perfil else None
        folha = (geometria_folha(
            pontos, obj.EscalaHorizontal, int(obj.ExageroVertical),
            obj.IntervaloEstacoesGrelha, obj.IntervaloCotasGrelha,
            minimo_rotulo=getattr(obj, "ComprimentoMinimoRotulo",
                                  MINIMO_ROTULO_PREDEFINIDO))
            if pontos else None)

        base = obj.Posicao

        def v(x_mm, y_mm):
            return App.Vector(base.x + x_mm, base.y + y_mm, base.z)

        if folha is None:
            self._sincroniza_filhos(obj, {}, {}, v)
            self._remove_grupo_antigo(obj)
            obj.Resumo = "sem perfil"
            return

        linhas = linhas_da_grelha(folha)
        linhas.update(linhas_do_terreno(folha))
        l_bandas, textos = linhas_das_bandas(folha)
        linhas.update(l_bandas)
        l_escala, t_escala = linhas_da_escala_grafica(folha)
        linhas.update(l_escala)
        alinhamento = getattr(getattr(perfil, "Polilinha", None), "Label", "—")
        l_titulo, t_titulo = linhas_do_titulo(
            folha, obj.Document.Label, alinhamento,
            obj.EscalaHorizontal, int(obj.ExageroVertical))
        linhas.update(l_titulo)

        # cotas notáveis (com líder, lados alternados) e declives rodados
        k_h, k_v = folha["k_h"], folha["k_v"]
        exagero = int(obj.ExageroVertical)
        i_efetivo = (folha["estacoes"][1] - folha["estacoes"][0]
                     if len(folha["estacoes"]) >= 2 else 0.0)
        for ancora in pontos_notaveis(pontos, espacamento_minimo=i_efetivo):
            x = (ancora["estacao"] - folha["est0"]) * k_h
            y = (ancora["z"] - folha["z_base"]) * k_v
            desvio = 4.0 if ancora["lado"] == "cima" else -4.0
            linhas[f"lider_{ancora['estacao']:.6g}"] = (
                (x, y), (x, y + desvio))
            textos[f"notavel_{ancora['estacao']:.6g}"] = (
                f"{ancora['z']:.2f}",
                (x, y + desvio + (1.5 if desvio > 0 else -1.5)), None)
        for seg in folha["segmentos"]:
            if not seg["rotular"]:
                continue
            x0 = (seg["estacao0"] - folha["est0"]) * k_h
            x1 = (seg["estacao1"] - folha["est0"]) * k_h
            y0 = (seg["z0"] - folha["z_base"]) * k_v
            y1 = (seg["z1"] - folha["z_base"]) * k_v
            # ângulo VISUAL do traçado (com exagero), ±60° por legibilidade
            graus = max(-60.0, min(60.0, math.degrees(
                math.atan2(seg["dz"] * exagero, seg["ds"]))))
            textos[f"declive_{formato_estacao(seg['estacao0'])}"] = (
                _texto_declive(seg["i_pct"], seg["razao"]),
                ((x0 + x1) / 2.0, (y0 + y1) / 2.0 + 2.5), graus)

        # rótulos da grelha: estações (sob a moldura) e cotas (à esquerda)
        for estacao in folha["estacoes"]:
            x = (estacao - folha["est0"]) * k_h
            textos[f"estacao_{formato_estacao(estacao)}"] = (
                formato_estacao(estacao), (x, -5.0), None)
        for cota in folha["cotas"]:
            y = (cota - folha["z_base"]) * k_v
            textos[f"cota_{cota:g}"] = (f"{cota:g}", (-10.0, y), None)
        textos["escala_hv"] = (
            f"1:{obj.EscalaHorizontal:g} (×{int(obj.ExageroVertical)})",
            (0.0, folha["altura"] + 6.0), None)
        textos.update(t_escala)
        textos.update(t_titulo)

        # a grelha vive nos filhos Draft (Group) — o objecto é o contentor
        self._sincroniza_filhos(obj, linhas, textos, v)
        self._remove_grupo_antigo(obj)
        obj.Resumo = (f"folha {folha['largura']:.1f}×{folha['altura']:.1f} · "
                      f"1:{obj.EscalaHorizontal:g} (×{int(obj.ExageroVertical)}) · "
                      f"estações {len(folha['estacoes'])} · "
                      f"cotas {len(folha['cotas'])} · bandas 3 · "
                      f"filhos {len(linhas) + len(textos)}"
                      + (" · grelha dilatada" if folha["dilatado"] else ""))

    # ---------------------------------------------------------------- filhos
    def _sincroniza_filhos(self, obj, linhas, textos, v):
        """Sincroniza os filhos (Draft Lines/Texts) com a folha desejada.

        Com o ``Group`` nativo os filhos aninham na árvore SEM a
        maquinaria de ``claimChildren`` — que desmontava o grafo Coin
        ao mutar filhos (erros ``SoGroup::removeChild`` e folhas que
        deixavam de renderizar, verificado em GUI offscreen). Sync
        mínimo: remove os stalados, actualiza in place, cria os que
        faltam. Uma falha aqui avisa na consola mas nunca derruba."""
        try:
            self._sincroniza_filhos_nucleo(obj, linhas, textos, v)
        except Exception as exc:  # noqa: BLE001 — cosmético
            App.Console.PrintWarning(
                f"[Topografia] filhos da folha falharam: {exc!r}\n")

    def _sincroniza_filhos_nucleo(self, obj, linhas, textos, v):
        import Draft

        doc = obj.Document
        existentes = {f.Label: f for f in (obj.Group or [])}
        for chave in list(existentes):                 # stalados fora
            if chave not in linhas and chave not in textos:
                alvo = existentes.pop(chave)
                doc.removeObject(alvo.Name)

        mantidos = []
        for chave, (p1, p2) in linhas.items():
            linha = existentes.get(chave)
            if linha is None:
                linha = Draft.make_line(v(*p1), v(*p2))
                linha.Label = chave
            else:
                # Points é a fonte da verdade do Draft Wire (Start/End
                # são espelhos — atribuí-los não move a geometria)
                linha.Points = [v(*p1), v(*p2)]
            mantidos.append(linha)
        for chave, (texto_str, pos, graus) in textos.items():
            texto = existentes.get(chave)
            colocacao = v(*pos)
            if texto is None:
                texto = Draft.make_text(texto_str, colocacao)
                texto.Label = chave
                vo = getattr(texto, "ViewObject", None)
                if vo is not None:
                    try:
                        vo.FontSize = 6.0
                        vo.Justification = "Center"
                    except Exception:
                        pass
            texto.Text = [texto_str]
            rotacao = (App.Rotation(App.Vector(0, 0, 1), graus)
                       if graus is not None else App.Rotation())
            texto.Placement = App.Placement(colocacao, rotacao)
            mantidos.append(texto)
        obj.Group = mantidos

    def _remove_grupo_antigo(self, obj):
        """Migração ≤ v0.3.0: as etiquetas viviam num grupo à parte."""
        grupo = obj.Document.getObject(_nome_grupo(obj))
        if grupo is None:
            return
        for texto in list(grupo.Group):
            grupo.removeObject(texto)
            obj.Document.removeObject(texto.Name)
        obj.Document.removeObject(grupo.Name)


# --------------------------------------------------------------- API objecto
def limpar(obj) -> None:
    """Apaga os filhos (e o grupo antigo) — delete em cascata."""
    doc = obj.Document
    for filho in list(getattr(obj, "Group", None) or []):
        try:
            doc.removeObject(filho.Name)
        except Exception:
            pass
    obj.Group = []
    grupo = doc.getObject(_nome_grupo(obj))
    if grupo is not None:
        for texto in list(grupo.Group):
            grupo.removeObject(texto)
            doc.removeObject(texto.Name)
        doc.removeObject(grupo.Name)


def criar_vista(doc, perfil, escala=1.0, exagero=10, posicao=None):
    """Cria a VistaPerfil ligada ao Perfil (escala 1:N; 1 = tamanho real)."""
    obj = doc.addObject("App::FeaturePython", "VistaPerfil")
    VistaPerfil(obj)
    obj.Perfil = perfil
    obj.EscalaHorizontal = float(escala)
    obj.ExageroVertical = (int(exagero), 1, 50, 1)
    if posicao is not None:
        obj.Posicao = App.Vector(posicao)
    return obj
