# SPDX-License-Identifier: LGPL-2.1-or-later
"""Código do ponto sob o cursor: tooltip *on-hover* do workbench.

Complemento passivo do motor de *picking* (:mod:`freecad.topografia.gui.selecao`):
a cada movimento do rato faz *ray casting* silencioso sobre os pontos de
TODOS os levantamentos do documento activo e, havendo ponto sob o cursor,
mostra um tooltip do sistema junto dele com ``Código nº Número`` — sem
clique, sem objectos temporários no documento e sem consumir eventos (os
modos de captação continuam a receber tudo).

Ligado pelo workbench (``Activated``/``Deactivated``): um observador de
documentos reancora o modo quando muda o documento activo e marca a cache
"suja" quando os pontos mudam (importação, edição, remoção) — a cache
reconstrói-se no movimento seguinte. Como os restantes modos, tudo degrada
em silêncio *headless* (sem vista, sem GUI).

Limitações conhecidas (as mesmas dos modos de captação): o modo fica
ancorado à vista activa no momento da instalação — abrir uma segunda vista
3D do mesmo documento não reancora; e se o cursor sair da vista exactamente
sobre um ponto, o tooltip só desaparece no movimento seguinte.
"""
from __future__ import annotations

import numpy as np

from .selecao import (
    ModoPicking,
    _dbg,
    ponto_sob_raio,
    raio_de_clique,
    tolerancia_automatica,
)


def _levantamentos(doc):
    """Os objectos Levantamento do documento."""
    return [o for o in doc.Objects
            if getattr(getattr(o, "Proxy", None), "Type", "") ==
            "Topografia::Levantamento"]


# ------------------------------------------------------------------ cálculo
def _caixa(pontos):
    """(mínimos, máximos) da nuvem — bounding box por levantamento."""
    return (pontos.min(axis=0), pontos.max(axis=0))


def raio_corta_caixa(origem, direcao, caixa, margem=0.0):
    """True se o semirraio ``origem → origem+direcção`` intersecta a caixa.

    *Slab test* clássico; ``margem`` engorda a caixa (pela tolerância de
    captação: um ponto pode estar dentro da tolerância do raio com a caixa
    stricta a falhar por pouco).
    """
    O = np.asarray(origem, dtype=float)
    D = np.asarray(direcao, dtype=float)
    norma = float(np.linalg.norm(D))
    if norma < 1e-12:
        return False
    D = D / norma
    mins = np.asarray(caixa[0], dtype=float) - margem
    maxs = np.asarray(caixa[1], dtype=float) + margem
    t0, t1 = 0.0, float("inf")
    for eixo in range(3):
        d = float(D[eixo])
        if abs(d) < 1e-12:  # paralelo às faces: a origem tem de estar na fatia
            if O[eixo] < mins[eixo] or O[eixo] > maxs[eixo]:
                return False
            continue
        a = (mins[eixo] - O[eixo]) / d
        b = (maxs[eixo] - O[eixo]) / d
        if a > b:
            a, b = b, a
        t0 = max(t0, a)
        t1 = min(t1, b)
        if t0 > t1:
            return False
    return True


def constroi_cache(levantamentos):
    """Cache de *hover*: ``(pontos, infos, blocos)``.

    ``pontos`` são LOCAIS (absoluto − ``Geolocalizacao.Base`` — o referencial
    DESENHADO, o mesmo do ``ModoPontos``: é nele que vive o raio), ``infos``
    alinha por índice com ``(chave, Codigo, Numero)`` e cada bloco é
    ``(i0, i1, tolerancia, caixa)`` — o intervalo e a tolerância automática
    do levantamento que o produziu (levantamentos de densidades diferentes
    captam com tolerâncias diferentes).
    """
    pontos = []
    infos = []
    blocos = []
    for lev in levantamentos:
        modelo = getattr(lev, "Model", None) or {}
        origem = lev.Geolocalizacao.Base
        i0 = len(infos)
        for chave, p in modelo.items():
            pontos.append((p["E"] - origem.x,
                           p["N"] - origem.y,
                           p["Z"] - origem.z))
            infos.append((chave,
                          str(p.get("Codigo", "") or ""),
                          str(p.get("Numero", "") or "")))
        if len(infos) > i0:
            bloco = np.array(pontos[i0:], dtype=float)
            blocos.append((i0, len(infos),
                           float(tolerancia_automatica(bloco)),
                           _caixa(bloco)))
    P = (np.array(pontos, dtype=float) if pontos
         else np.zeros((0, 3), dtype=float))
    return P, infos, blocos


def texto_do_codigo(codigo, numero) -> str:
    """Texto do tooltip: ``Código nº Número`` (só o que existir)."""
    codigo = str(codigo or "").strip()
    numero = str(numero or "").strip()
    if codigo and numero:
        return f"{codigo} nº {numero}"
    return numero or codigo


# ------------------------------------------------------------------- modo
class ModoCodigoHover(ModoPicking):
    """Tooltip com o código do ponto sob o cursor (só movimento do rato).

    Ao contrário dos modos de captação NÃO regista rato nem teclado: o
    clique e o ESC seguem intactos para a navegação e para os outros modos.
    O hit é desempatado entre levantamentos pelo menor ``t`` (o mais próximo
    da câmara), como o ``ponto_sob_raio`` faz dentro de cada um.
    """

    def __init__(self, doc, view=None):
        super().__init__(view)
        self.doc = doc
        self.pontos, self.infos, self.blocos = constroi_cache(
            _levantamentos(doc))
        self._sujo = False
        self.ultimo = None  # (chave, codigo, numero) do ponto em hover
        _dbg(f"hover código: cache com {len(self.infos)} pontos "
             f"em {len(self.blocos)} levantamento(s)")

    def instalar(self) -> bool:
        """Só o callback de movimento; False (e nada instalado) sem vista."""
        if self.view is None:
            return False
        self.view.addEventCallback("SoLocation2Event", self._no_movimento)
        self._callbacks.append(("SoLocation2Event", self._no_movimento))
        return True

    def fechar(self):
        super().fechar()
        self._sem_ponto()

    def marcar_sujo(self):
        """Pontos mudaram: a cache reconstrói no próximo movimento."""
        self._sujo = True

    def _reconstituir(self):
        self.pontos, self.infos, self.blocos = constroi_cache(
            _levantamentos(self.doc))
        self._sujo = False
        # o ponto em hover pode já não existir: esconde o tooltip (se o
        # cursor continuar sobre um ponto, o movimento volta a mostrá-lo)
        self._sem_ponto()
        _dbg(f"hover código: cache reconstruída ({len(self.infos)} pontos)")

    def _t_do_indice(self, origem, direcao, indice) -> float:
        """Distância ao longo do raio (desempate entre levantamentos)."""
        D = np.asarray(direcao, dtype=float)
        D = D / max(float(np.linalg.norm(D)), 1e-12)
        w = self.pontos[indice] - np.asarray(origem, dtype=float)
        return float(w @ D)

    def movimento(self, pos):
        if self._sujo:
            self._reconstituir()
        if not len(self.pontos):
            self._sem_ponto()
            return
        try:
            origem, direcao = raio_de_clique(self.view, *pos)
        except Exception:
            self._sem_ponto()
            return
        melhor = None  # (t, indice)
        for i0, i1, tol, caixa in self.blocos:
            if not raio_corta_caixa(origem, direcao, caixa, margem=tol):
                continue
            i = ponto_sob_raio(self.pontos[i0:i1], origem, direcao, tol)
            if i is None:
                continue
            i += i0
            t = self._t_do_indice(origem, direcao, i)
            if melhor is None or t < melhor[0]:
                melhor = (t, i)
        if melhor is None:
            self._sem_ponto()
            return
        chave, codigo, numero = self.infos[melhor[1]]
        self.ultimo = (chave, codigo, numero)
        self._mostrar_tooltip(texto_do_codigo(codigo, numero))

    # -- tooltip: isolado para os testes gravarem em vez de mostrar --------
    def _mostrar_tooltip(self, texto):
        try:
            from PySide import QtGui

            QtGui.QToolTip.showText(QtGui.QCursor.pos(), texto)
        except Exception:
            pass

    def _esconder_tooltip(self):
        try:
            from PySide import QtGui

            QtGui.QToolTip.hideText()
        except Exception:
            pass

    def _sem_ponto(self):
        """Esconde o tooltip — só quando havia hover (evita churn por
        movimento)."""
        if self.ultimo is not None:
            self.ultimo = None
            self._esconder_tooltip()


# ----------------------------------------------------------------- gestor
class _ObservadorDocumentos:
    """DocumentObserver do gestor: reancorar ao mudar de documento,
    marcar a cache suja quando os pontos mudam."""

    def __init__(self, gestor):
        self.gestor = gestor

    def _e_do_modo(self, obj) -> bool:
        modo = self.gestor.modo
        if modo is None:
            return False
        doc = getattr(obj, "Document", None)
        return doc is not None and doc.Name == modo.doc.Name

    @staticmethod
    def _e_levantamento(obj) -> bool:
        return getattr(getattr(obj, "Proxy", None), "Type", "") == \
            "Topografia::Levantamento"

    def slotActivateDocument(self, doc):
        self.gestor.reancorar(doc)

    def slotDeletedDocument(self, doc):
        self.gestor.reancorar(None)

    def slotChangedObject(self, obj, prop):
        if prop not in ("Model", "PontosAlterados", "Geolocalizacao"):
            return
        if self._e_levantamento(obj) and self._e_do_modo(obj):
            self.gestor.modo.marcar_sujo()

    def slotDeletedObject(self, obj):
        if self._e_levantamento(obj) and self._e_do_modo(obj):
            self.gestor.modo.marcar_sujo()


class GestorHover:
    """Liga o ``ModoCodigoHover`` ao documento activo e segue-o.

    O observador de documentos mantém o modo ancorado ao documento activo
    (reancorar) e a cache sincronizada com as edições de pontos (sujo →
    reconstrução no próximo movimento). Sem GUI, tudo em silêncio.
    """

    def __init__(self):
        self.modo = None
        self.observador = None

    def ligar(self):
        """(Re)ancora no documento activo; regista o observador uma vez."""
        self.desligar_modo()
        try:
            import FreeCAD as App

            doc = App.ActiveDocument
        except Exception:
            doc = None
        if doc is not None:
            try:
                self.modo = ModoCodigoHover(doc)
                self.modo.instalar()  # False sem vista: a lógica permanece
            except Exception as exc:
                _dbg(f"hover código: modo não criado ({exc!r})")
                self.modo = None
        if self.observador is None:
            observador = _ObservadorDocumentos(self)
            try:
                import FreeCAD as App

                App.addDocumentObserver(observador)
                self.observador = observador
            except Exception as exc:
                _dbg(f"hover código: observador não registado ({exc!r})")

    def desligar(self):
        """Fecha o modo e remove o observador (idempotente)."""
        self.desligar_modo()
        if self.observador is not None:
            try:
                import FreeCAD as App

                App.removeDocumentObserver(self.observador)
            except Exception:
                pass
            self.observador = None

    def desligar_modo(self):
        if self.modo is not None:
            self.modo.fechar()
            self.modo = None

    def reancorar(self, doc):
        """Mudou o documento activo: recoloca o modo no novo."""
        self.desligar_modo()
        if doc is None:
            return
        try:
            self.modo = ModoCodigoHover(doc)
            self.modo.instalar()
        except Exception as exc:
            _dbg(f"hover código: reancorar falhou ({exc!r})")
            self.modo = None


_gestor = None


def ligar_hover():
    """Liga o tooltip de código (chamado pelo ``Activated`` do workbench)."""
    global _gestor
    if _gestor is None:
        _gestor = GestorHover()
    _gestor.ligar()


def desligar_hover():
    """Desliga o tooltip de código (``Deactivated`` do workbench)."""
    if _gestor is not None:
        _gestor.desligar()
