# SPDX-License-Identifier: LGPL-2.1-or-later
"""Modos de *picking* no viewport: captura de pontos (R1) e de triângulos (R6).

Funciona por *ray casting* próprio em numpy — os ViewProviders de Points e
de Mesh usam o modelo de seleção antigo (subnome ``"Main"``, sem
subelementos individuais), pelo que o clique normal do FreeCAD nunca
identifica um ponto ou um triângulo. Os callbacks de evento são instalados
na vista activa (``addEventCallback``, o padrão dos *trackers* do Draft) e
removidos no fecho do modo.

Limitação conhecida: um callback de Python não pode consumir o evento, pelo
que o clique continua a chegar à navegação/seleção normal; os modos limpam
a seleção normal depois de processar cada clique capturado.

As funções de cálculo são puras (numpy/scipy) e testáveis em consola;
tudo o que toca na GUI tem guardas para funcionar *headless*.
"""
from __future__ import annotations

import os

import numpy as np


def _dbg(mensagem: str) -> None:
    """Rastreio da captação no Report View — DESLIGADO por omissão;
    ligar com a variável de ambiente TOPOGRAFIA_DEBUG=1."""
    if os.environ.get("TOPOGRAFIA_DEBUG", "0") != "1":
        return
    try:
        import FreeCAD

        FreeCAD.Console.PrintMessage(f"[Topografia captura] {mensagem}\n")
    except Exception:
        pass


# ------------------------------------------------------------------ cálculo
def ponto_sob_raio(pontos, origem, direcao, tolerancia):
    """Índice do ponto mais próximo do raio ``origem → origem+direção``, ou None.

    Candidatos: distância perpendicular (3D) <= ``tolerancia`` (unidades do
    modelo) e à frente da câmara (``t > 0``); desempate pelo menor ``t``
    (o mais próximo da câmara ganha).
    """
    P = np.asarray(pontos, dtype=float)
    if len(P) == 0:
        return None
    O = np.asarray(origem, dtype=float)
    D = np.asarray(direcao, dtype=float)
    norma = float(np.linalg.norm(D))
    if norma < 1e-12:
        return None
    D = D / norma
    w = P - O
    t = w @ D
    dist2 = np.clip((w * w).sum(axis=1) - t * t, 0.0, None)
    dentro = (dist2 <= float(tolerancia) ** 2) & (t > 0.0)
    if not dentro.any():
        return None
    indices = np.flatnonzero(dentro)
    return int(indices[np.argmin(t[indices])])


def tolerancia_automatica(pontos):
    """Metade da mediana da distância 2D ao vizinho mais próximo (mín. 5 cm).

    A mesma heurística do passo de densificação das breaklines
    (:func:`freecad.topografia.triangulacao._passo_adaptativo`),
    reutilizada como tolerância de captação sensível à densidade do
    levantamento.
    """
    from scipy.spatial import cKDTree

    P = np.asarray(pontos, dtype=float)
    if len(P) < 2:
        return 0.5
    dist, _ = cKDTree(P[:, :2]).query(P[:, :2], k=2)
    return float(max(np.median(dist[:, 1]) * 0.5, 0.05))


def raio_de_clique(view, x, y):
    """(origem, direcao) do raio de visão que passa pelo píxel (x, y).

    Envolve ``View3DInventorViewer.projectPointToLine`` (linha definida por
    dois pontos devolvida pelo viewer).
    """
    p1, p2 = view.projectPointToLine(int(round(x)), int(round(y)))
    origem = (p1.x, p1.y, p1.z)
    direcao = (p2.x - p1.x, p2.y - p1.y, p2.z - p1.z)
    return origem, direcao


def triangulo_sob_raio(vertices, triangulos, origem, direcao):
    """Índice do triângulo intersectado pelo raio, ou None (R6).

    Möller–Trumbore vectorizado em numpy sobre todos os triângulos;
    devolve o hit com menor ``t`` (mais próximo da câmara). A ordem de
    ``triangulos`` é a das facetas da ``Mesh`` e do ``ModeloTIN``.
    """
    V = np.asarray(vertices, dtype=float)
    T = np.asarray(triangulos, dtype=int)
    if len(T) == 0:
        return None
    O = np.asarray(origem, dtype=float)
    D = np.asarray(direcao, dtype=float)
    nD = float(np.linalg.norm(D))
    if nD < 1e-12:
        return None
    D = D / nD

    v0, v1, v2 = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
    e1, e2 = v1 - v0, v2 - v0
    p = np.cross(D, e2)
    det = (e1 * p).sum(axis=1)
    valido = np.abs(det) > 1e-12
    inv = 1.0 / np.where(valido, det, 1.0)
    tt = O - v0
    u = (tt * p).sum(axis=1) * inv
    q = np.cross(tt, e1)
    v = (D * q).sum(axis=1) * inv
    t = (e2 * q).sum(axis=1) * inv
    tol = 1e-9
    dentro = (valido & (u >= -tol) & (v >= -tol)
              & (u + v <= 1 + tol) & (t > tol))
    if not dentro.any():
        return None
    indices = np.flatnonzero(dentro)
    return int(indices[np.argmin(t[indices])])


# ------------------------------------------------------------------- modo
class ModoPicking:
    """Base dos modos de interacção: callbacks de rato/teclado na vista activa.

    Subclasses definem ``clique(pos, shift)`` e, opcionalmente,
    ``movimento(pos)``, ``enter()`` e ``desfazer()``. ``ESC`` pede o fecho
    (o painel dono fecha o diálogo de tarefa, que por sua vez chama
    ``fechar()`` — dupla chamada é inofensiva).
    """

    def __init__(self, view=None):
        self.view = view if view is not None else self._vista_activa()
        self._callbacks = []  # pares (tipo_evento, callable) instalados
        self.ao_fechar = None  # hook opcional do painel dono

    @staticmethod
    def _vista_activa():
        try:
            import FreeCADGui as Gui

            return Gui.ActiveDocument.ActiveView
        except Exception:
            return None  # headless: sem vista, o modo fica inactivo

    def instalar(self) -> bool:
        """Instala os callbacks; False (e não instala nada) sem vista activa."""
        if self.view is None:
            return False
        pares = [
            ("SoMouseButtonEvent", self._no_rato),
            ("SoLocation2Event", self._no_movimento),
            ("SoKeyboardEvent", self._no_teclado),
        ]
        for tipo, callback in pares:
            self.view.addEventCallback(tipo, callback)
            self._callbacks.append((tipo, callback))
        return True

    def fechar(self):
        """Remove os callbacks (idempotente; seguro sem vista)."""
        while self._callbacks:
            tipo, callback = self._callbacks.pop()
            try:
                self.view.removeEventCallback(tipo, callback)
            except Exception:
                pass

    # -- despacho dos eventos (formato do dict verificado em M1) ----------
    def _depois_do_evento(self, fn):
        """Corre ``fn`` DEPOIS de o Coin completar o despacho do evento.

        Criar objectos/recomputar/toques de GUI dentro do callback Coin pode
        re-entrar no ciclo de eventos e congelar a GUI (o QTimer 0 sai do
        despacho); sem QApplication corre em linha (headless/testes).
        """
        try:
            from PySide import QtCore, QtWidgets

            if QtWidgets.QApplication.instance() is not None:
                QtCore.QTimer.singleShot(0, fn)
                return
        except Exception:
            pass
        fn()

    def _no_rato(self, ev):
        if ev.get("State") != "DOWN":
            return
        if ev.get("Button") != "BUTTON1":
            return
        pos = ev.get("Position", (0, 0))
        shift = bool(ev.get("ShiftDown", False))
        # o clique também chega à selecção normal (não consumível): remove
        # a marca colateral do alvo ANTES (estado anterior) e DEPOIS do
        # processamento — preservando as selecções feitas pelo próprio
        # clique (p.ex. o objecto Ponto do capturado, que a árvore segue)
        self._depois_do_evento(lambda: (
            self._remove_seleccao_colateral(),
            self.clique(pos, shift),
            self._remove_seleccao_colateral(),
        ))

    def _remove_seleccao_colateral(self):
        try:
            import FreeCADGui as Gui

            alvo = getattr(self, "objeto_alvo", None)
            if alvo is not None:
                Gui.Selection.removeSelection(alvo)
            else:
                Gui.Selection.clearSelection()
        except Exception:
            pass

    def _no_movimento(self, ev):
        self.movimento(ev.get("Position", (0, 0)))

    def _no_teclado(self, ev):
        if ev.get("State") != "DOWN":
            return
        tecla = str(ev.get("Key", "")).upper()
        if tecla == "ESCAPE":
            self.fechar()
            if self.ao_fechar is not None:
                self.ao_fechar()
            return
        # os restantes também saem do despacho Coin (ver _depois_do_evento)
        if tecla == "RETURN":
            self._depois_do_evento(self.enter)
        elif tecla == "BACKSPACE":
            self._depois_do_evento(self.desfazer)
        else:
            self._depois_do_evento(lambda: self.atalho(tecla))

    # -- hooks das subclasses ---------------------------------------------
    def atalho(self, tecla):
        """Tecla adicional do modo (p.ex. 'A' arma o arco das polilinhas)."""

    # -- hooks das subclasses ---------------------------------------------
    def clique(self, pos, shift):
        pass

    def movimento(self, pos):
        pass

    def enter(self):
        pass

    def desfazer(self):
        pass


class ModoPontos(ModoPicking):
    """Captura pontos de um Levantamento por proximidade ao raio de visão.

    A cache numpy é em coordenadas LOCAIS (absoluto − ``Geolocalizacao.Base``)
    — o referencial em que a cena é DESENHADA (vértices dos objectos Ponto,
    malha da TIN): o raio do clique vive aí; os absolutos do ``Model``
    estariam deslocados pela origem e nunca seriam apanhados. Cada captação
    chama ``ao_capturar(chave, shift)``.
    """

    def __init__(self, levantamento, tolerancia=0.0, view=None):
        super().__init__(view)
        self.levantamento = levantamento
        self.objeto_alvo = levantamento  # marca colateral a remover por clique
        self.chaves = list(levantamento.Model.keys())
        origem = levantamento.Geolocalizacao.Base
        self.pontos = np.array(
            [(p["E"] - origem.x, p["N"] - origem.y, p["Z"] - origem.z)
             for p in levantamento.Model.values()],
            dtype=float,
        )
        self.tolerancia = (
            float(tolerancia) if tolerancia
            else tolerancia_automatica(self.pontos)
        )
        self.ao_capturar = None  # hook opcional do painel dono
        self.marcador = None
        _dbg(f"ModoPontos: {len(self.chaves)} pontos LOCAIS, "
             f"tolerância {self.tolerancia:.3f} m")

    # ---------------------------------------------------------------- capture
    def instalar(self) -> bool:
        instalado = super().instalar()
        if instalado:
            try:
                self.marcador = MarcadorPontos(
                    self.levantamento.Document, self.tolerancia)
            except Exception:
                self.marcador = None  # headless / Part indisponível
            _dbg("ModoPontos: callbacks instalados na vista "
                 f"{getattr(self.view, 'Name', self.view)}")
        else:
            _dbg("ModoPontos: SEM vista activa — callbacks não instalados")
        return instalado

    def fechar(self):
        super().fechar()
        if self.marcador is not None:
            self.marcador.apagar()
            self.marcador = None
        _dbg("ModoPontos: fechado")

    def _indice_sob(self, pos, silencioso=False):
        try:
            origem, direcao = raio_de_clique(self.view, *pos)
        except Exception as exc:
            if not silencioso:
                _dbg(f"raio_de_clique falhou: {exc!r}")
            return None
        i = ponto_sob_raio(self.pontos, origem, direcao, self.tolerancia)
        if i is None and not silencioso:
            # diagnóstico: a que distância passa o raio do melhor candidato
            P, O = self.pontos, np.asarray(origem, dtype=float)
            D = np.asarray(direcao, dtype=float)
            D = D / max(float(np.linalg.norm(D)), 1e-12)
            w = P - O
            t = w @ D
            dist = np.sqrt(np.clip(
                (w * w).sum(axis=1) - t * t, 0.0, None))
            melhor = float(dist.min()) if len(dist) else float("nan")
            _dbg(f"nenhum ponto sob o raio: melhor candidato a "
                 f"{melhor:.2f} m (tolerância {self.tolerancia:.2f} m) — "
                 "raio e pontos em referenciais diferentes? cena longe?")
        return i

    def clique(self, pos, shift):
        _dbg(f"clique em {pos}, shift={shift}")
        i = self._indice_sob(pos)
        if i is None:
            return
        _dbg(f"capturado índice {i}, chave '{self.chaves[i]}'")
        if self.marcador is not None:
            self.marcador.realce(self.chaves[i], tuple(self.pontos[i]))
        self._selecciona_filho(self.chaves[i])
        if self.ao_capturar is not None:
            self.ao_capturar(self.chaves[i], shift)

    def _selecciona_filho(self, chave):
        """Selecciona o objecto Ponto capturado — a árvore segue a
        selecção (SyncSelection); falha em silêncio sem GUI/filho.

        A selecção é ADIADA (singleShot) para fora do callback Coin: operações
        de selecção síncronas dentro do despacho do evento podem re-entrar no
        ciclo de eventos e fazer o mesmo clique chegar duplicado/perdido.
        """
        try:
            import FreeCADGui as Gui

            from ..objetos.ponto import pontos_do_levantamento

            for filho in pontos_do_levantamento(self.levantamento):
                if getattr(filho, "Chave", "") == chave:
                    alvo = filho

                    def _selecciona():
                        try:
                            Gui.Selection.addSelection(alvo)
                        except Exception as exc:
                            _dbg(f"addSelection diferido falhou: {exc!r}")

                    from PySide import QtCore

                    QtCore.QTimer.singleShot(0, _selecciona)
                    _dbg(f"selecção do filho '{chave}' agendada")
                    return
            _dbg(f"sem objecto Ponto para a chave '{chave}'")
        except Exception as exc:
            _dbg(f"_selecciona_filho falhou: {exc!r}")  # headless

    def movimento(self, pos):
        if self.marcador is None:
            return
        i = self._indice_sob(pos, silencioso=True)  # hover: sem rastreio
        if i is None:
            self.marcador.sem_hover()
        else:
            self.marcador.hover(tuple(self.pontos[i]))


class MarcadorPontos:
    """Realce temporário: um círculo por ponto capturado + um hover movível.

    As coordenadas recebidas são as DESENHADAS (LOCAIS — a cena vive em
    absoluto − ``Geolocalizacao.Base``, Placement identidade), o mesmo
    referencial dos vértices dos objectos Ponto e da malha. Os objectos
    ``Part::Feature`` são removidos no fecho (nunca persistem no ficheiro).
    """

    def __init__(self, doc, raio):
        import FreeCAD
        import Part

        self.raio = float(raio)
        self._doc = doc
        self._marcados = []  # círculos persistentes dos capturados
        self.obj = doc.addObject("Part::Feature", "_MarcadorSelecao")
        self.obj.Label = "_MarcadorSelecao"
        self.obj.Shape = Part.makeCompound([])
        self.obj.Placement = FreeCAD.Placement()
        self.hover_obj = doc.addObject("Part::Feature", "_HoverSelecao")
        self.hover_obj.Label = "_HoverSelecao"
        self.hover_obj.Shape = Part.makeCircle(self.raio * 1.2)
        self.hover_obj.Placement = FreeCAD.Placement()
        self._hover_visivel = False
        self.sem_hover()
        self._aplicar_estilo()

    def _aplicar_estilo(self):
        vo = getattr(self.obj, "ViewObject", None)
        if vo is not None:
            try:
                vo.LineColor = (0.85, 0.35, 0.1)
                vo.LineWidth = 2
            except Exception:
                pass
        vh = getattr(self.hover_obj, "ViewObject", None)
        if vh is not None:
            try:
                vh.LineColor = (0.1, 0.6, 0.95)
                vh.LineWidth = 2
            except Exception:
                pass

    def realce(self, chave, ponto_desenhado):
        """Acrescenta/mantém o círculo do ponto capturado (idempotente)."""
        import Part

        if chave in [k for k, _ in self._marcados]:
            return
        import FreeCAD

        centro = FreeCAD.Vector(*ponto_desenhado)
        self._marcados.append((chave, Part.makeCircle(self.raio, centro)))
        self.obj.Shape = Part.makeCompound([c for _, c in self._marcados])

    def limpar(self):
        """Remove todos os círculos capturados (mantém o objecto)."""
        import Part

        self._marcados = []
        self.obj.Shape = Part.makeCompound([])

    def hover(self, ponto_desenhado):
        import FreeCAD

        self.hover_obj.Placement.Base = FreeCAD.Vector(*ponto_desenhado)
        self._visibilidade_hover(True)

    def sem_hover(self):
        self._visibilidade_hover(False)

    def _visibilidade_hover(self, visivel):
        if visivel != self._hover_visivel:
            self._hover_visivel = visivel
            vh = getattr(self.hover_obj, "ViewObject", None)
            if vh is not None:
                vh.Visibility = visivel

    def apagar(self):
        """Remove os objectos temporários do documento."""
        for nome in (self.obj.Name, self.hover_obj.Name):
            try:
                self._doc.removeObject(nome)
            except Exception:
                pass


class ModoTriangulos(ModoPicking):
    """Captura triângulos da malha de um TIN (R6) por ray casting.

    Trabalha sobre o ``ModeloTIN`` em LOCAIS (absolutas − origem) — o
    referencial em que a ``Mesh`` é DESENHADA; a ordem dos triângulos é a
    mesma das facetas. Cada hit chama ``ao_capturar(índice, shift)``.
    """

    def __init__(self, tin, view=None):
        super().__init__(view)
        self.tin = tin
        modelo = getattr(tin, "ModeloTIN", {}) or {}
        vertices = np.asarray(modelo.get("vertices", []), dtype=float)
        origem = np.asarray(
            modelo.get("origem", (0.0, 0.0, 0.0)), dtype=float)
        if len(vertices):
            vertices = vertices - origem
        self.vertices = vertices
        self.triangulos = np.asarray(modelo.get("triangulos", []), dtype=int)
        self.ao_capturar = None
        self.marcador = None

    def _indice_sob(self, pos):
        try:
            origem, direcao = raio_de_clique(self.view, *pos)
        except Exception:
            return None
        return triangulo_sob_raio(
            self.vertices, self.triangulos, origem, direcao)

    def clique(self, pos, shift):
        i = self._indice_sob(pos)
        if i is None:
            return
        if self.ao_capturar is not None:
            self.ao_capturar(i, shift)

    # ------------------------------------------------------------- realce
    def realcar(self, indices):
        """Marca os triângulos: ViewObject da malha (facetas) ou overlay."""
        indices = list(indices)
        vo = getattr(self.tin, "ViewObject", None)
        if vo is not None:
            try:
                vo.addSelection(indices)  # ViewProviderMesh: facets
                return
            except Exception:
                pass  # cai no overlay
        try:
            if self.marcador is None:
                self.marcador = _OverlayTriangulos(self.tin.Document)
            self.marcador.acrescenta(self.vertices, self.triangulos, indices)
        except Exception:
            self.marcador = None

    def limpar_realce(self):
        vo = getattr(self.tin, "ViewObject", None)
        if vo is not None:
            try:
                vo.clearSelection()
            except Exception:
                pass
        if self.marcador is not None:
            self.marcador.apagar()
            self.marcador = None

    def fechar(self):
        super().fechar()
        self.limpar_realce()


class _OverlayTriangulos:
    """Fallback de realce: faces Part temporárias sobre os triângulos.

    Só usado quando o ViewObject da malha não aceita selecção de facetas;
    coordenadas LOCAIS (o referencial desenhado), Placement identidade.
    """

    def __init__(self, doc):
        import FreeCAD
        import Part

        self._doc = doc
        self._faces = []
        self.obj = doc.addObject("Part::Feature", "_MarcadorTriangulos")
        self.obj.Label = "_MarcadorTriangulos"
        self.obj.Shape = Part.makeCompound([])
        self.obj.Placement = FreeCAD.Placement()

    def acrescenta(self, vertices, triangulos, indices):
        import FreeCAD
        import Part

        for i in indices:
            a, b, c = triangulos[i]
            locais = [FreeCAD.Vector(*np.asarray(vertices[v]))
                      for v in (a, b, c)]
            contorno = Part.makePolygon(locais + [locais[0]])
            self._faces.append(Part.Face(contorno))
        self.obj.Shape = Part.makeCompound(self._faces)
        vo = getattr(self.obj, "ViewObject", None)
        if vo is not None:
            try:
                vo.ShapeColor = (0.95, 0.55, 0.1)
                vo.Transparency = 30
            except Exception:
                pass

    def apagar(self):
        try:
            self._doc.removeObject(self.obj.Name)
        except Exception:
            pass
