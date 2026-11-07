# SPDX-License-Identifier: LGPL-2.1-or-later
"""Objecto VistaPerfil: folha do perfil em plano X-Z (estação × cota).

Desenha o ``Perfil`` num plano isolado à ``Posicao`` (folha «de lado»
no espaço 3D, em mm — a unidade interna do FreeCAD), com a escala
horizontal 1:N e exagero vertical ×k. A Fase 2 decompôs o desenho em
funções próprias (grelha, linha do terreno, **bandas de dados** por
estação-mestre — cotas, distâncias, declives —, **escala gráfica**
segmentada e **tira de título** com legenda) e as etiquetas Draft
continuam idempotentes por Label (uma recomputação actualiza/remove/
cria — nunca duplica; o padrão das EtiquetasCurvas).

A geometria da folha vive em :func:`geometria_folha` (pura); o modelo
de segmentos/declives vem de :mod:`..perfil_dados`.
"""
from __future__ import annotations

import datetime
import math

import FreeCAD as App
import Part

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


def geometria_folha(pontos, escala_h=1000.0, exagero=10, i_est=50.0,
                    i_cota=5.0, maximo_linhas=MAXIMO_LINHAS_GRELHA,
                    minimo_rotulo=MINIMO_ROTULO_PREDEFINIDO):
    """Geometria da folha em mm (pura, sem FreeCAD).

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

    k_h = 1000.0 / escala_h                       # m reais -> mm de folha
    k_v = k_h * exagero                           # m de cota -> mm (com exagero)
    largura = (est_fim - est0) * k_h
    altura = (z_topo - z_base) * k_v

    def x_mm(estacao):
        return (estacao - est0) * k_h

    def z_mm(cota):
        return (cota - z_base) * k_v

    trajos, corrida = [], []
    for p in pontos:
        if p["z"] is None:
            if len(corrida) >= 2:
                trajos.append(corrida)
            corrida = []
        else:
            corrida.append((x_mm(p["estacao"]), z_mm(p["z"])))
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


def _nome_grupo(obj) -> str:
    return f"Etiquetas_{obj.Name}"


# ------------------------------------------------------- desenho (mm folha)
def _desenha_grelha(folha):
    """Moldura + verticais/horizontais interiores (as bordas são a moldura)."""
    largura, altura = folha["largura"], folha["altura"]
    edges = [(0.0, 0.0, largura, 0.0), (largura, 0.0, largura, altura),
             (largura, altura, 0.0, altura), (0.0, altura, 0.0, 0.0)]
    for estacao in folha["estacoes"]:
        x = (estacao - folha["est0"]) * folha["k_h"]
        if 1e-6 < x < largura - 1e-6:
            edges.append((x, 0.0, x, altura))
    for cota in folha["cotas"]:
        z = (cota - folha["z_base"]) * folha["k_v"]
        if 1e-6 < z < altura - 1e-6:
            edges.append((0.0, z, largura, z))
    return edges


def _desenha_linha_terreno(folha):
    """A polilinha do terreno, partida nas falhas."""
    return [(a[0], a[1], b[0], b[1])
            for traco in folha["trajos"]
            for a, b in zip(traco[:-1], traco[1:])]


def _desenha_bandas(folha):
    """Bandas de dados sob a grelha, alinhadas com o estaqueamento-mestre.

    Filas (topo→base): cotas do terreno por estação, distâncias por
    intervalo, declive médio por intervalo. Célula sem dados válidos
    mostra «—». Devolve (edges, etiquetas).
    """
    edges, etiquetas = [], {}
    largura = folha["largura"]
    niveis = [-FOLGA_ROTULOS_ESTACAO - i * ALTURA_BANDA for i in range(4)]
    for z in niveis:                                   # horizontais
        edges.append((0.0, z, largura, z))
    for estacao in folha["estacoes"]:                  # verticais interiores
        x = (estacao - folha["est0"]) * folha["k_h"]
        if 1e-6 < x < largura - 1e-6:
            for z0, z1 in zip(niveis[:-1], niveis[1:]):
                edges.append((x, z0, x, z1))

    cabecalhos = (("cota", tr("Elev.")), ("dist", tr("Dist.")),
                  ("declive", tr("Slope")))
    for i, (chave, texto) in enumerate(cabecalhos):
        centro = (niveis[i] + niveis[i + 1]) / 2.0
        etiquetas[f"banda_cab_{chave}"] = (texto, (-13.0, centro), None)

    k_h = folha["k_h"]
    for estacao, cota in folha["cotas_estacoes"]:
        x = (estacao - folha["est0"]) * k_h + 1.5
        texto = f"{cota:.2f}" if cota is not None else "—"
        etiquetas[f"banda_cota_{formato_estacao(estacao)}"] = (
            texto, (x, (niveis[0] + niveis[1]) / 2.0), None)
    for cel in folha["celulas"]:
        xc = (cel["x0"] + cel["x1"]) / 2.0
        etiquetas[f"banda_dist_{formato_estacao(cel['estacao0'])}"] = (
            formato_comprimento(cel["comprimento"]),
            (xc, (niveis[1] + niveis[2]) / 2.0), None)
        etiquetas[f"banda_declive_{formato_estacao(cel['estacao0'])}"] = (
            _texto_declive(cel["declive"], cel["razao"]),
            (xc, (niveis[2] + niveis[3]) / 2.0), None)
    return edges, etiquetas


def _desenha_escala_grafica(folha):
    """Escala gráfica segmentada: 1 segmento = 1 intervalo-mestre,
    pares preenchidos com diagonais; rótulos em metros."""
    edges, etiquetas = [], {}
    estacoes_ = folha["estacoes"]
    if len(estacoes_) < 2:
        return edges, etiquetas
    segmento_m = estacoes_[1] - estacoes_[0]           # m por segmento
    segmento_mm = segmento_m * folha["k_h"]
    n_seg = max(2, min(5, len(estacoes_) - 1))
    z_topo = -FOLGA_ROTULOS_ESTACAO - folha["altura_bandas"] - 7.0
    z_base = z_topo - 4.0
    for i in range(n_seg):
        x0, x1 = i * segmento_mm, (i + 1) * segmento_mm
        edges += [(x0, z_topo, x1, z_topo), (x0, z_base, x1, z_base),
                  (x0, z_topo, x0, z_base), (x1, z_topo, x1, z_base)]
        if i % 2 == 0:                                 # preenchido
            edges += [(x0, z_topo, x1, z_base), (x0, z_base, x1, z_topo)]
        etiquetas[f"escala_{i}"] = (
            f"{i * segmento_m:.0f}", (x0, z_topo + 2.5), None)
    etiquetas["escala_fim"] = (
        f"{n_seg * segmento_m:.0f} m", (n_seg * segmento_mm, z_topo + 2.5),
        None)
    return edges, etiquetas


def _tira_titulo(folha, nome_projecto, nome_alinhamento, escala_h, exagero):
    """Tira de título: projecto · alinhamento · data · escala H:V e
    legenda com traço-amostra do terreno existente."""
    edges, etiquetas = [], {}
    largura = folha["largura"]
    z_linha = (-FOLGA_ROTULOS_ESTACAO - folha["altura_bandas"]
               - folha["altura_escala"] - 2.0)
    edges.append((0.0, z_linha, largura, z_linha))
    z1, z2 = z_linha - 4.0, z_linha - 9.0
    etiquetas["titulo_projecto"] = (nome_projecto, (0.0, z1), None)
    etiquetas["titulo_alinhamento"] = (
        f"{tr('Alignment')}: {nome_alinhamento}", (largura * 0.45, z1), None)
    etiquetas["titulo_data"] = (
        datetime.date.today().isoformat(), (0.0, z2), None)
    etiquetas["titulo_escala"] = (
        f"1:{escala_h:g} (×{exagero})", (largura * 0.45, z2), None)
    x_legenda = largura * 0.8
    edges.append((x_legenda, z2, x_legenda + 12.0, z2))   # traço-amostra
    etiquetas["titulo_legenda"] = (tr("Existing ground"),
                                   (x_legenda + 14.0, z2), None)
    return edges, etiquetas


# ------------------------------------------------------------------ objecto
class VistaPerfil:
    """Proxy do objecto Part::FeaturePython com a folha do perfil."""

    def __init__(self, obj):
        self.Type = "Topografia::VistaPerfil"

        obj.addProperty(
            "App::PropertyLink", "Perfil", "Entradas",
            "Perfil de terreno (Topografia::Perfil)").Perfil = None

        obj.addProperty(
            "App::PropertyFloat", "EscalaHorizontal", "Folha",
            "Escala horizontal 1:N (p.ex. 1000 = 1:1000)"
        ).EscalaHorizontal = 1000.0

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
            "Canto inferior esquerdo da folha (a folha vive no plano X-Z)"
        ).Posicao = App.Vector(0, -500, 0)

        obj.addProperty(
            "App::PropertyString", "Resumo", "Saídas",
            "Resumo da última folha gerada").Resumo = ""
        obj.setPropertyStatus("Resumo", "ReadOnly")

        obj.Proxy = self

        from ..gui.vistas import ViewProviderVistaPerfil, activa_renderizacao

        activa_renderizacao(obj, ViewProviderVistaPerfil)  # classe (vobj)
        vo = getattr(obj, "ViewObject", None)
        if vo is not None:
            try:
                vo.LineWidth = 1
                vo.LineColor = (0.15, 0.15, 0.15)
            except Exception:
                pass

    def onDocumentRestored(self, obj):
        self.Type = "Topografia::VistaPerfil"
        # migração: ComprimentoMinimoRotulo é posterior às primeiras vistas
        if "ComprimentoMinimoRotulo" not in obj.PropertiesList:
            obj.addProperty(
                "App::PropertyFloat", "ComprimentoMinimoRotulo", "Folha",
                "Comprimento mínimo (m) do segmento para levar rótulo de "
                "declive na linha do terreno"
            ).ComprimentoMinimoRotulo = MINIMO_ROTULO_PREDEFINIDO

    # ------------------------------------------------------------ etiquetas
    def _grupo(self, obj, criar=True):
        grupo = obj.Document.getObject(_nome_grupo(obj))
        if grupo is None and criar:
            grupo = obj.Document.addObject(
                "App::DocumentObjectGroup", _nome_grupo(obj))
            grupo.Label = "Etiquetas do perfil"
        return grupo

    def _limpa_grupo(self, obj):
        """Apaga as etiquetas (mantém o grupo — o bookkeeping recria)."""
        grupo = self._grupo(obj, criar=False)
        if grupo is None:
            return
        for texto in list(grupo.Group):
            grupo.removeObject(texto)
            obj.Document.removeObject(texto.Name)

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
        if folha is None:
            self._limpa_grupo(obj)
            obj.Shape = Part.Shape()
            obj.Resumo = "sem perfil"
            return

        base = obj.Posicao
        arestas = _desenha_grelha(folha)
        arestas += _desenha_linha_terreno(folha)
        e_bandas, et_bandas = _desenha_bandas(folha)
        arestas += e_bandas
        e_escala, et_escala = _desenha_escala_grafica(folha)
        arestas += e_escala
        alinhamento = getattr(getattr(perfil, "Polilinha", None), "Label", "—")
        e_titulo, et_titulo = _tira_titulo(
            folha, obj.Document.Label, alinhamento,
            obj.EscalaHorizontal, int(obj.ExageroVertical))
        arestas += e_titulo

        # cotas notáveis (com líder, lados alternados) e declives rodados
        etiquetas = {}
        k_h, k_v = folha["k_h"], folha["k_v"]
        exagero = int(obj.ExageroVertical)
        i_efetivo = (folha["estacoes"][1] - folha["estacoes"][0]
                     if len(folha["estacoes"]) >= 2 else 0.0)
        for ancora in pontos_notaveis(pontos, espacamento_minimo=i_efetivo):
            x = (ancora["estacao"] - folha["est0"]) * k_h
            z = (ancora["z"] - folha["z_base"]) * k_v
            desvio = 4.0 if ancora["lado"] == "cima" else -4.0
            arestas.append((x, z, x, z + desvio))               # líder
            etiquetas[f"notavel_{ancora['estacao']:.6g}"] = (
                f"{ancora['z']:.2f}",
                (x, z + desvio + (1.5 if desvio > 0 else -1.5)), None)
        for seg in folha["segmentos"]:
            if not seg["rotular"]:
                continue
            x0 = (seg["estacao0"] - folha["est0"]) * k_h
            x1 = (seg["estacao1"] - folha["est0"]) * k_h
            z0 = (seg["z0"] - folha["z_base"]) * k_v
            z1 = (seg["z1"] - folha["z_base"]) * k_v
            # ângulo VISUAL do traçado (com exagero), ±60° por legibilidade
            graus = max(-60.0, min(60.0, math.degrees(
                math.atan2(seg["dz"] * exagero, seg["ds"]))))
            etiquetas[f"declive_{formato_estacao(seg['estacao0'])}"] = (
                _texto_declive(seg["i_pct"], seg["razao"]),
                ((x0 + x1) / 2.0, (z0 + z1) / 2.0 + 2.5), graus)

        def v(x_mm, z_mm):
            return App.Vector(base.x + x_mm, base.y, base.z + z_mm)

        obj.Shape = Part.makeCompound(
            [Part.makeLine(v(*e[:2]), v(*e[2:])) for e in arestas])

        # rótulos da grelha: estações (sob a moldura) e cotas (à esquerda)
        for estacao in folha["estacoes"]:
            x = (estacao - folha["est0"]) * k_h
            etiquetas[f"estacao_{formato_estacao(estacao)}"] = (
                formato_estacao(estacao), (x, -5.0), None)
        for cota in folha["cotas"]:
            z = (cota - folha["z_base"]) * k_v
            etiquetas[f"cota_{cota:g}"] = (f"{cota:g}", (-10.0, z), None)
        etiquetas["escala_hv"] = (
            f"1:{obj.EscalaHorizontal:g} (×{int(obj.ExageroVertical)})",
            (0.0, folha["altura"] + 6.0), None)
        etiquetas.update(et_bandas)
        etiquetas.update(et_escala)
        etiquetas.update(et_titulo)
        self._sincroniza_etiquetas(obj, etiquetas, v)

        obj.Resumo = (f"folha {folha['largura']:.0f}×{folha['altura']:.0f} mm · "
                      f"estações {len(folha['estacoes'])} · "
                      f"cotas {len(folha['cotas'])} · bandas 3"
                      + (" · grelha dilatada" if folha["dilatado"] else ""))

    def _sincroniza_etiquetas(self, obj, desejados, v):
        """Bookkeeping idempotente: remove stalados, actualiza in place,
        cria os que faltam. ``desejados``: {chave: (texto, (x, z), graus)}
        — ``graus`` inclina o rótulo no plano da folha (rotulado de
        declive; ``None`` = texto horizontal). Os rótulos são cosméticos:
        uma falha aqui avisa na consola mas NUNCA derruba a folha."""
        try:
            self._sincroniza_etiquetas_nucleo(obj, desejados, v)
        except Exception as exc:  # noqa: BLE001 — cosmético
            App.Console.PrintWarning(
                f"[Topografia] etiquetas da folha falharam: {exc!r}\n")

    def _sincroniza_etiquetas_nucleo(self, obj, desejados, v):
        grupo = self._grupo(obj)
        rot_base = App.Rotation(App.Vector(1, 0, 0), 90)  # texto no plano X-Z
        existentes = {t.Label: t for t in grupo.Group}
        for etiqueta in list(existentes):            # stalados fora
            if etiqueta not in desejados:
                texto = existentes[etiqueta]
                grupo.removeObject(texto)
                obj.Document.removeObject(texto.Name)
        for etiqueta, (texto_str, (x, z), graus) in desejados.items():
            rotacao = rot_base
            if graus is not None:                    # rótulo inclinado
                rotacao = App.Rotation(App.Vector(0, 1, 0),
                                       -graus).multiply(rot_base)
            posicao = v(x, z)
            if etiqueta in existentes:               # actualiza in place
                texto = existentes[etiqueta]
                texto.Text = [texto_str]
                texto.Placement = App.Placement(posicao, rotacao)
            else:                                    # cria o que falta
                import Draft
                texto = Draft.make_text(texto_str, posicao)
                texto.Label = etiqueta
                texto.Placement = App.Placement(posicao, rotacao)
                grupo.addObject(texto)
                vo = getattr(texto, "ViewObject", None)
                if vo is not None:
                    try:
                        # 6 mm de folha: legível com zoom à folha (a cena
                        # vive em metros — 3.5 era invisível na prática)
                        vo.FontSize = 6.0
                        vo.Justification = "Center"  # centrados na âncora
                    except Exception:
                        pass


# --------------------------------------------------------------- API objecto
def limpar(obj) -> None:
    """Apaga as etiquetas e o grupo (delete em cascata do Perfil/Vista)."""
    grupo = obj.Document.getObject(_nome_grupo(obj))
    if grupo is None:
        return
    for texto in list(grupo.Group):
        grupo.removeObject(texto)
        obj.Document.removeObject(texto.Name)
    obj.Document.removeObject(grupo.Name)


def criar_vista(doc, perfil, escala=1000.0, exagero=10, posicao=None):
    """Cria a VistaPerfil ligada ao Perfil (opcionalmente posicionada)."""
    obj = doc.addObject("Part::FeaturePython", "VistaPerfil")
    VistaPerfil(obj)
    obj.Perfil = perfil
    obj.EscalaHorizontal = float(escala)
    obj.ExageroVertical = (int(exagero), 1, 50, 1)
    if posicao is not None:
        obj.Posicao = App.Vector(posicao)
    return obj
