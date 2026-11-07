# SPDX-License-Identifier: LGPL-2.1-or-later
"""Objecto VistaPerfil: folha do perfil em plano X-Z (estação × cota).

Desenha o ``Perfil`` num plano isolado à ``Posicao`` (folha «de lado»
no espaço 3D, em mm — a unidade interna do FreeCAD): linha do terreno,
moldura, grelha de estações/cotas e etiquetas Draft idempotentes (uma
recomputação actualiza/remove/cria por Label — nunca duplica; o
padrão das EtiquetasCurvas). A escala é horizontal 1:N com exagero
vertical ×k (folha clássica de projecto: 1:1000 / ×10).
"""
from __future__ import annotations

import math

import FreeCAD as App
import Part

from ..perfis import limites

MAXIMO_LINHAS_GRELHA = 400   # cap de densidade: acima disto dobra os intervalos


# ----------------------------------------------------------- funções puras
def formato_estacao(estacao: float) -> str:
    """Estação em notação quilométrica: ``50`` → ``0+050``, ``1234`` →
    ``1+234`` (arredondamento ao metro)."""
    metros = int(round(estacao))
    return f"{metros // 1000}+{metros % 1000:03d}"


def _multiplos(inicio: float, fim: float, passo: float):
    """Múltiplos de ``passo`` (alinhados a 0) em [inicio, fim]."""
    primeiro = math.ceil(inicio / passo - 1e-9) * passo
    saida, valor = [], primeiro
    while valor <= fim + 1e-9 * passo:
        saida.append(round(valor, 6))
        valor += passo
    return saida


def geometria_folha(pontos, escala_h=1000.0, exagero=10, i_est=50.0,
                    i_cota=5.0, maximo_linhas=MAXIMO_LINHAS_GRELHA):
    """Geometria da folha em mm (pura, sem FreeCAD).

    Devolve ``None`` sem cotas; caso contrário
    ``{"largura", "altura", "estacoes", "cotas", "est0", "z_base",
    "k_h", "trajos": [[(x_mm, z_mm), …], …], "dilatado"}`` onde
    ``trajos`` são os trechos contínuos do perfil (partidos nas
    falhas). Os intervalos da grelha dobram até a densidade caber em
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
    largura = (est_fim - est0) * k_h
    altura = (z_topo - z_base) * k_h * exagero

    def x_mm(estacao):
        return (estacao - est0) * k_h

    def z_mm(cota):
        return (cota - z_base) * k_h * exagero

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

    return {"largura": largura, "altura": altura,
            "estacoes": estacoes_, "cotas": cotas,
            "est0": est0, "z_base": z_base, "k_h": k_h,
            "trajos": trajos, "dilatado": dilatado}


def _nome_grupo(obj) -> str:
    return f"Etiquetas_{obj.Name}"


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
            obj.IntervaloEstacoesGrelha, obj.IntervaloCotasGrelha)
            if pontos else None)
        if folha is None:
            self._limpa_grupo(obj)
            obj.Shape = Part.Shape()
            obj.Resumo = "sem perfil"
            return

        base = obj.Posicao
        largura, altura = folha["largura"], folha["altura"]

        def v(x_mm, z_mm):
            return App.Vector(base.x + x_mm, base.y, base.z + z_mm)

        def linha(p1, p2):
            return Part.makeLine(v(*p1), v(*p2))

        arestas = []
        # perfil do terreno (trechos contínuos)
        for traco in folha["trajos"]:
            for a, b in zip(traco[:-1], traco[1:]):
                arestas.append(linha(a, b))
        # moldura
        arestas += [linha((0.0, 0.0), (largura, 0.0)),
                    linha((largura, 0.0), (largura, altura)),
                    linha((largura, altura), (0.0, altura)),
                    linha((0.0, altura), (0.0, 0.0))]
        # grelha: verticais/horizontais interiores (as bordas são a moldura)
        k_h = folha["k_h"]
        for estacao in folha["estacoes"]:
            x = (estacao - folha["est0"]) * k_h
            if 1e-6 < x < largura - 1e-6:
                arestas.append(linha((x, 0.0), (x, altura)))
        for cota in folha["cotas"]:
            z = (cota - folha["z_base"]) * k_h * int(obj.ExageroVertical)
            if 1e-6 < z < altura - 1e-6:
                arestas.append(linha((0.0, z), (largura, z)))
        obj.Shape = Part.makeCompound(arestas)

        # etiquetas idempotentes: estações no rodapé, cotas à esquerda
        grupo = self._grupo(obj)
        rotacao = App.Rotation(App.Vector(1, 0, 0), 90)  # texto no plano X-Z
        desejados = {}
        for estacao in folha["estacoes"]:
            x = (estacao - folha["est0"]) * k_h
            desejados[f"estacao_{formato_estacao(estacao)}"] = (
                formato_estacao(estacao), v(x, -8.0))
        for cota in folha["cotas"]:
            z = (cota - folha["z_base"]) * k_h * int(obj.ExageroVertical)
            desejados[f"cota_{cota:g}"] = (
                f"{cota:g}", v(-10.0, z))
        existentes = {t.Label: t for t in grupo.Group}
        for etiqueta in list(existentes):            # stalados fora
            if etiqueta not in desejados:
                texto = existentes[etiqueta]
                grupo.removeObject(texto)
                obj.Document.removeObject(texto.Name)
        for etiqueta, (texto_str, posicao) in desejados.items():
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
                        vo.FontSize = 6.0            # mm, à escala da folha
                    except Exception:
                        pass

        obj.Resumo = (f"folha {largura:.0f}×{altura:.0f} mm · "
                      f"estações {len(folha['estacoes'])} · "
                      f"cotas {len(folha['cotas'])}"
                      + (" · grelha dilatada" if folha["dilatado"] else ""))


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


def criar_vista(doc, perfil, escala=1000.0, exagero=10):
    """Cria a VistaPerfil ligada ao Perfil."""
    obj = doc.addObject("Part::FeaturePython", "VistaPerfil")
    VistaPerfil(obj)
    obj.Perfil = perfil
    obj.EscalaHorizontal = float(escala)
    obj.ExageroVertical = (int(exagero), 1, 50, 1)
    return obj
