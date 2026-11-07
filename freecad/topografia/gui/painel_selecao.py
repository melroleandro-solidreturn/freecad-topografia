# SPDX-License-Identifier: LGPL-2.1-or-later
"""Painel de selecção no desenho (R1, e depois R4/R6/R7).

M1: separador "Pontos" — captação de pontos do Levantamento por clique no
viewport (``ModoPontos``), com alterna por Shift+clique, remoção do último
(Backspace), apagar do modelo e tolerância de captação configurável.

M3: separador "Segmentos" — selecção de segmentos/polilinhas das breaklines
desenhadas pelas arestas do compound ("Edge<n>" do Gui.Selection), com
expansão a polilinha completa, e edição (apagar, prioridade, activa).
"""
import re

import FreeCAD as App

from ..i18n import tr
from . import Painel, em_scroll
from .selecao import ModoPontos, tolerancia_automatica


def _levantamentos_do_documento(doc):
    return [o for o in doc.Objects
            if getattr(getattr(o, "Proxy", None), "Type", "") ==
            "Topografia::Levantamento"]


def _breaklines_do_documento(doc):
    return [o for o in doc.Objects
            if getattr(getattr(o, "Proxy", None), "Type", "") ==
            "Topografia::Breaklines"]


def _tins_do_documento(doc):
    return [o for o in doc.Objects
            if getattr(getattr(o, "Proxy", None), "Type", "") ==
            "Topografia::TIN"]


_ARISTA = re.compile(r"^Edge(\d+)$")


def edges_para_segmentos(mapa, subnames):
    """Converte subnomes "Edge<n>" em (i_polilinha, i_segmento) válidos.

    Função pura: ignora subnomes fora de padrão/alcance.
    """
    saida = []
    for sub in subnames or []:
        m = _ARISTA.match(str(sub))
        if not m:
            continue
        idx = int(m.group(1)) - 1
        if 0 <= idx < len(mapa):
            saida.append(tuple(mapa[idx]))
    return saida


class TabPontos:
    """Separador de captação de pontos (composição: widget puro + lógica)."""

    def __init__(self, doc, raiz_tabs):
        from PySide import QtCore, QtWidgets

        self.doc = doc
        self.capturados = []  # chaves do Model, por ordem de captação
        self.modo = None

        widget = QtWidgets.QWidget()
        raiz = QtWidgets.QVBoxLayout(widget)

        topo = QtWidgets.QFormLayout()
        self.combo_levantamento = QtWidgets.QComboBox()
        rotulo_tol = QtWidgets.QLabel(tr("Snap tolerance:"))
        self.campo_tolerancia = QtWidgets.QDoubleSpinBox()
        self.campo_tolerancia.setRange(0.0, 1000.0)
        self.campo_tolerancia.setDecimals(2)
        self.campo_tolerancia.setSuffix(" m")
        self.campo_tolerancia.setToolTip(
            tr("0 = half the median nearest-neighbour distance"))
        topo.addRow(tr("Survey:"), self.combo_levantamento)
        topo.addRow(rotulo_tol, self.campo_tolerancia)
        raiz.addLayout(topo)

        self.lista = QtWidgets.QListWidget()
        raiz.addWidget(self.lista)

        rodape = QtWidgets.QHBoxLayout()
        self.rotulo_info = QtWidgets.QLabel("")
        self.botao_limpar = QtWidgets.QPushButton(tr("Clear list"))
        self.botao_apagar = QtWidgets.QPushButton(tr("Delete from survey"))
        rodape.addWidget(self.rotulo_info)
        rodape.addStretch()
        rodape.addWidget(self.botao_limpar)
        rodape.addWidget(self.botao_apagar)
        raiz.addLayout(rodape)

        prioridade = QtWidgets.QHBoxLayout()
        rotulo_prio = QtWidgets.QLabel(tr("Priority:"))
        self.campo_prioridade = QtWidgets.QSpinBox()
        self.campo_prioridade.setRange(0, 9)
        self.campo_prioridade.setToolTip(
            tr(">= 5 keeps incident triangles out of the max-edge filter"))
        self.botao_prioridade = QtWidgets.QPushButton(tr("Set priority"))
        prioridade.addWidget(rotulo_prio)
        prioridade.addWidget(self.campo_prioridade)
        prioridade.addWidget(self.botao_prioridade)
        raiz.addLayout(prioridade)

        self.widget = widget
        raiz_tabs.addTab(widget, tr("Points"))

        self.combo_levantamento.currentIndexChanged.connect(
            lambda *_: self.reiniciar_modo())
        self.campo_tolerancia.valueChanged.connect(
            lambda *_: self.reiniciar_modo())
        self.botao_limpar.clicked.connect(lambda: self.limpar())
        self.botao_apagar.clicked.connect(lambda: self.apagar_capturados())
        self.botao_prioridade.clicked.connect(
            lambda: self.aplicar_prioridade())
        self._mapear_atalhos()

        self._repovoar_combo()
        if self.combo_levantamento.count():
            self._preencher_tolerancia()
        self.reiniciar_modo()

    # ------------------------------------------------------------- modo
    def _repovoar_combo(self, nome_activo=None):
        """Repõe a lista de levantamentos (mantém a selecção actual)."""
        if nome_activo is None:
            nome_activo = self.combo_levantamento.currentData()
        self.combo_levantamento.blockSignals(True)
        self.combo_levantamento.clear()
        for obj in _levantamentos_do_documento(self.doc):
            self.combo_levantamento.addItem(obj.Label, obj.Name)
        indice = -1
        for i in range(self.combo_levantamento.count()):
            if self.combo_levantamento.itemData(i) == nome_activo:
                indice = i
                break
        if indice < 0 and self.combo_levantamento.count():
            indice = 0
        self.combo_levantamento.setCurrentIndex(indice)
        self.combo_levantamento.blockSignals(False)
        if self.combo_levantamento.currentData() != nome_activo:
            if self.combo_levantamento.count():
                self._preencher_tolerancia()
            self.reiniciar_modo()
    def _levantamento(self):
        nome = self.combo_levantamento.currentData()
        return self.doc.getObject(nome) if nome else None

    def _preencher_tolerancia(self):
        """Coloca no spin a tolerância automática do levantamento corrente."""
        lev = self._levantamento()
        if lev is None or not lev.Model:
            return
        import numpy as np

        pontos = [(p["E"], p["N"], p["Z"]) for p in lev.Model.values()]
        self.campo_tolerancia.setValue(tolerancia_automatica(np.array(pontos)))

    def _mapear_atalhos(self):
        """Backspace remove o último capturado (o ESC fecha o painel)."""
        # QShortcut/QKeySequence vivem em QtGui no PySide6 (Qt 6),
        # em QtWidgets no PySide antigo
        from PySide import QtWidgets
        try:
            from PySide.QtGui import QKeySequence, QShortcut
        except ImportError:
            from PySide.QtWidgets import QKeySequence, QShortcut

        atalho = QShortcut(QKeySequence("Backspace"), self.widget)
        atalho.activated.connect(lambda: self.remover_ultimo())

    def reiniciar_modo(self):
        """(Re)compõe o ModoPontos: novo levantamento/tolerância/captcha."""
        self.fechar_modo()
        lev = self._levantamento()
        if lev is None or not lev.Model:
            self.rotulo_info.setText(tr("No survey with points"))
            return
        self.modo = ModoPontos(
            lev, tolerancia=self.campo_tolerancia.value())
        self.modo.ao_capturar = self.ao_capturar
        if not self.modo.instalar():
            self.modo = None  # headless: sem vista, a lógica continua testável
            self.rotulo_info.setText(tr("Selection needs a 3D view"))
            return
        self.rotulo_info.setText(
            tr("Click: capture · Shift+click: toggle · Backspace: undo"))

    def fechar_modo(self):
        if self.modo is not None:
            self.modo.fechar()
            self.modo = None

    # ------------------------------------------------------------- lógica
    def ao_capturar(self, chave, shift):
        self.alternar(chave) if shift else self.adicionar(chave)

    def adicionar(self, chave):
        if chave not in self.capturados:
            self.capturados.append(chave)
            self._refrescar()

    def alternar(self, chave):
        if chave in self.capturados:
            self.capturados.remove(chave)
        else:
            self.capturados.append(chave)
        self._refrescar()

    def remover_ultimo(self):
        if self.capturados:
            self.capturados.pop()
            self._refrescar()

    def limpar(self):
        self.capturados = []
        self._refrescar()

    def apagar_capturados(self):
        """Remove os pontos capturados do Model (R7 — pontos)."""
        from ..objetos.levantamento import apagar_chaves

        lev = self._levantamento()
        if lev is None or not self.capturados:
            return
        removidos = apagar_chaves(lev, self.capturados)
        if removidos:
            self.doc.recompute()
            App.Console.PrintMessage(
                f"[Topografia] {removidos} {tr('points deleted')}\n")
        self.capturados = []
        self._preencher_tolerancia()
        self.reiniciar_modo()
        self._refrescar()

    def aplicar_prioridade(self):
        """Define a prioridade nos pontos capturados (R7 — pontos)."""
        from ..objetos.levantamento import definir_prioridade

        lev = self._levantamento()
        if lev is None or not self.capturados:
            return
        mudados = definir_prioridade(
            lev, self.capturados, self.campo_prioridade.value())
        if mudados:
            self.doc.recompute()
            App.Console.PrintMessage(
                f"[Topografia] {mudados} "
                f"{tr('points at priority')} "
                f"{self.campo_prioridade.value()}\n")
        self._refrescar()

    def _refrescar(self):
        from PySide import QtWidgets

        lev = self._levantamento()
        self.lista.clear()
        for chave in self.capturados:
            p = lev.Model.get(chave) if lev is not None else None
            if p:
                prio = int(p.get("Prioridade", 0) or 0)
                texto = (f"{p['Numero']} · {p['Codigo']}"
                         + (f" · P{prio}" if prio else ""))
            else:
                texto = f"{chave} · {tr('missing')}"
            item = QtWidgets.QListWidgetItem(texto)
            item.setData(0x0100, chave)
            self.lista.addItem(item)
        n = len(self.capturados)
        self.rotulo_info.setText(
            f"{n} {tr('captured')}" if n
            else tr("Click: capture · Shift+click: toggle · Backspace: undo"))


class ObservadorArestas:
    """Observador de selecção (Gui.Selection.addObserver) para as arestas
    do compound de um objecto Breaklines (R4).

    O protocolo chama ``addSelection(docname, objname, sub, pnt)`` — só
    "Edge<n>" do alvo interessa; o resto é ignorado em silêncio.
    """

    def __init__(self, tab):
        self.tab = tab
        self.instalado = False
        self._a_expandir = False  # evita recursão na auto-selecção

    def instalar(self):
        try:
            import FreeCADGui as Gui

            Gui.Selection.addObserver(self)
            self.instalado = True
        except Exception:
            self.instalado = False
        return self.instalado

    def fechar(self):
        if not self.instalado:
            return
        try:
            import FreeCADGui as Gui

            Gui.Selection.removeObserver(self)
        except Exception:
            pass
        self.instalado = False

    # -- protocolo do observador -------------------------------------------
    def addSelection(self, docname, objname, sub, pnt=None):
        self._processa(objname, sub)

    def removeSelection(self, docname, objname, sub):
        self.tab.refrescar_da_seleccao()

    def setSelection(self, docname):
        self.tab.refrescar_da_seleccao()

    def clearSelection(self, docname):
        self.tab.refrescar_da_seleccao()

    def _processa(self, objname, sub):
        alvo = self.tab.obj
        if alvo is None or objname != alvo.Name or self._a_expandir:
            return
        segmentos = edges_para_segmentos(alvo.MapaArestas, [sub])
        if not segmentos:
            return
        if self.tab.modo_polilinha():
            # expande à polilinha completa: (re)seleciona todas as arestas
            i_poli = segmentos[0][0]
            self._a_expandir = True
            try:
                import FreeCADGui as Gui

                arestas = [f"Edge{k + 1}" for k, par in
                           enumerate(alvo.MapaArestas) if par[0] == i_poli]
                Gui.Selection.addSelection(alvo, arestas)
            except Exception:
                pass
            finally:
                self._a_expandir = False
        self.tab.refrescar_da_seleccao()


class TabSegmentos:
    """Separador de selecção/edição de segmentos e polilinhas (R4 + R7)."""

    def __init__(self, doc, raiz_tabs):
        from PySide import QtCore, QtWidgets

        self.doc = doc
        self.obj = None
        self.observador = ObservadorArestas(self)

        widget = QtWidgets.QWidget()
        raiz = QtWidgets.QVBoxLayout(widget)

        topo = QtWidgets.QFormLayout()
        self.combo_alvo = QtWidgets.QComboBox()
        topo.addRow(tr("Breaklines:"), self.combo_alvo)
        raiz.addLayout(topo)

        modo_grp = QtWidgets.QGroupBox(tr("Pick"))
        col = QtWidgets.QVBoxLayout(modo_grp)
        self.radio_segmento = QtWidgets.QRadioButton(tr("Single segment"))
        self.radio_polilinha = QtWidgets.QRadioButton(tr("Whole polyline"))
        self.radio_segmento.setChecked(True)
        col.addWidget(self.radio_segmento)
        col.addWidget(self.radio_polilinha)
        raiz.addWidget(modo_grp)

        self.lista = QtWidgets.QListWidget()
        raiz.addWidget(self.lista)

        botoes = QtWidgets.QHBoxLayout()
        self.botao_apagar_seg = QtWidgets.QPushButton(tr("Delete segments"))
        self.botao_apagar_poli = QtWidgets.QPushButton(tr("Delete polyline"))
        botoes.addWidget(self.botao_apagar_seg)
        botoes.addWidget(self.botao_apagar_poli)
        raiz.addLayout(botoes)

        self.tabela = QtWidgets.QTableWidget(0, 5)
        self.tabela.setHorizontalHeaderLabels(
            [tr("Name"), tr("Points"), tr("Closed"), tr("Priority"),
             tr("Active")])
        self.tabela.verticalHeader().setVisible(False)
        self.tabela.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectRows)
        raiz.addWidget(self.tabela)

        rodape = QtWidgets.QHBoxLayout()
        self.rotulo_info = QtWidgets.QLabel("")
        self.botao_aplicar = QtWidgets.QPushButton(tr("Apply changes"))
        rodape.addWidget(self.rotulo_info)
        rodape.addStretch()
        rodape.addWidget(self.botao_aplicar)
        raiz.addLayout(rodape)

        self.widget = widget
        raiz_tabs.addTab(widget, tr("Segments"))

        self.combo_alvo.currentIndexChanged.connect(
            lambda *_: self._mudar_alvo())
        self.radio_polilinha.toggled.connect(
            lambda *_: self.refrescar_da_seleccao())
        self.botao_apagar_seg.clicked.connect(
            lambda: self.apagar_segmentos())
        self.botao_apagar_poli.clicked.connect(
            lambda: self.apagar_polilinha())
        self.botao_aplicar.clicked.connect(lambda: self.aplicar())

        self._repovoar_combo()
        if self.combo_alvo.count():
            self._mudar_alvo()
            self.observador.instalar()
        else:
            self.rotulo_info.setText(
                tr("Draw breaklines first (toolbar)"))

    # ------------------------------------------------------------- alvo
    def _repovoar_combo(self, nome_activo=None):
        """Repõe a lista de objectos Breaklines (mantém a selecção actual).

        Chamada ao abrir e ao mudar de separador: um objecto criado depois
        do painel aberto passa a aparecer sem reabrir nada.
        """
        from PySide import QtCore

        if nome_activo is None:
            nome_activo = self.combo_alvo.currentData()
        self.combo_alvo.blockSignals(True)
        self.combo_alvo.clear()
        for obj in _breaklines_do_documento(self.doc):
            self.combo_alvo.addItem(
                f"{obj.Label} ({len(obj.Polilinhas)})", obj.Name)
        indice = -1
        for i in range(self.combo_alvo.count()):
            if self.combo_alvo.itemData(i) == nome_activo:
                indice = i
                break
        if indice < 0 and self.combo_alvo.count():
            indice = 0
        self.combo_alvo.setCurrentIndex(indice)
        self.combo_alvo.blockSignals(False)
        # (re)activo o alvo se mudou; garanto o observador quando há alvo
        if (self.combo_alvo.currentData() != nome_activo
                and self.combo_alvo.count()):
            self._mudar_alvo()
        if self.obj is not None and not self.observador.instalado:
            self.observador.instalar()
    def _mudar_alvo(self):
        nome = self.combo_alvo.currentData()
        self.obj = self.doc.getObject(nome) if nome else None
        self._refrescar_tabela()
        self.refrescar_da_seleccao()

    def modo_polilinha(self):
        return self.radio_polilinha.isChecked()

    # ----------------------------------------------------------- selecção
    def _seleccao_actual(self):
        """(i_polilinha, i_segmento) presentes na selecção da GUI."""
        if self.obj is None:
            return []
        try:
            import FreeCADGui as Gui

            for sel in Gui.Selection.getSelectionEx():
                if sel.Object.Name == self.obj.Name:
                    return edges_para_segmentos(
                        self.obj.MapaArestas, sel.SubElementNames)
        except Exception:
            pass
        return []

    def refrescar_da_seleccao(self):
        from PySide import QtWidgets

        self.lista.clear()
        segmentos = self._seleccao_actual()
        nomes = {p["nome"]: p for p in (self.obj.Polilinhas
                                        if self.obj is not None else [])}
        for i_poli, i_seg in segmentos:
            poli = nomes.get(
                self.obj.Polilinhas[i_poli]["nome"]
                if self.obj is not None and i_poli < len(self.obj.Polilinhas)
                else "")
            base = (f"{poli['nome']} · {tr('segment')} {i_seg + 1}"
                    if poli else f"{i_poli} · {i_seg + 1}")
            item = QtWidgets.QListWidgetItem(base)
            item.setData(0x0100, (i_poli, i_seg))
            self.lista.addItem(item)
        self.rotulo_info.setText(
            f"{len(segmentos)} {tr('segments selected')}")

    # ------------------------------------------------------------- edição
    def apagar_segmentos(self):
        from ..objetos.breaklines import remover_segmentos

        if self.obj is None:
            return
        alteradas = remover_segmentos(self.obj, self._seleccao_actual())
        if alteradas:
            self.doc.recompute()
            self._refrescar_tabela()
            self.refrescar_da_seleccao()
            App.Console.PrintMessage(
                f"[Topografia] {alteradas} {tr('polylines changed')}\n")

    def apagar_polilinha(self):
        from ..objetos.breaklines import remover_polilinha

        if self.obj is None:
            return
        segmentos = self._seleccao_actual()
        alvas = {i_poli for i_poli, _ in segmentos}
        apagadas = 0
        for i_poli in sorted(alvas, reverse=True):
            if remover_polilinha(self.obj, i_poli):
                apagadas += 1
        if apagadas:
            self.doc.recompute()
            self._refrescar_tabela()
            self.refrescar_da_seleccao()
            App.Console.PrintMessage(
                f"[Topografia] {apagadas} {tr('polylines deleted')}\n")

    # ------------------------------------------------------------- tabela
    def _refrescar_tabela(self):
        from PySide import QtCore, QtWidgets

        self.tabela.setRowCount(0)
        if self.obj is None:
            return
        for i, poli in enumerate(self.obj.Polilinhas):
            self.tabela.insertRow(i)
            self.tabela.setItem(
                i, 0, QtWidgets.QTableWidgetItem(poli["nome"]))
            self.tabela.setItem(i, 1, QtWidgets.QTableWidgetItem(
                str(len(poli["pontos"]))))
            self.tabela.setItem(i, 2, QtWidgets.QTableWidgetItem(
                tr("yes") if poli.get("fechada") else tr("no")))
            prio = QtWidgets.QSpinBox()
            prio.setRange(0, 9)
            prio.setValue(int(poli.get("prioridade", 0)))
            self.tabela.setCellWidget(i, 3, prio)
            activa = QtWidgets.QCheckBox()
            activa.setChecked(bool(poli.get("ativa", True)))
            self.tabela.setCellWidget(i, 4, activa)

    def aplicar(self):
        """Grava prioridades/estado activo da tabela (R7)."""
        from ..objetos.breaklines import substituir_polilinha

        if self.obj is None:
            return
        n = 0
        for i, poli in enumerate(self.obj.Polilinhas):
            prio = self.tabela.cellWidget(i, 3)
            activa = self.tabela.cellWidget(i, 4)
            if (prio.value() != int(poli.get("prioridade", 0))
                    or activa.isChecked() != bool(poli.get("ativa", True))):
                substituir_polilinha(
                    self.obj, i, prioridade=prio.value(),
                    ativa=activa.isChecked())
                n += 1
        if n:
            self.doc.recompute()
            self._refrescar_tabela()
            App.Console.PrintMessage(
                f"[Topografia] {n} {tr('polylines updated')}\n")

    def fechar(self):
        self.observador.fechar()


class TabTriangulos:
    """Separador de selecção/edição de triângulos da malha (R6 + R7)."""

    def __init__(self, doc, raiz_tabs):
        from PySide import QtCore, QtWidgets

        self.doc = doc
        self.tin = None
        self.capturados = []  # índices de triângulos (ordem do ModeloTIN)
        self.modo = None

        widget = QtWidgets.QWidget()
        raiz = QtWidgets.QVBoxLayout(widget)

        topo = QtWidgets.QFormLayout()
        self.combo_tin = QtWidgets.QComboBox()
        topo.addRow(tr("TIN:"), self.combo_tin)
        raiz.addLayout(topo)

        self.lista = QtWidgets.QListWidget()
        raiz.addWidget(self.lista)

        parametros = QtWidgets.QFormLayout()
        self.campo_prioridade = QtWidgets.QSpinBox()
        self.campo_prioridade.setRange(0, 9)
        self.campo_prioridade.setToolTip(
            tr("Priority > 0 keeps the triangle out of the max-edge filter"))
        parametros.addRow(tr("Priority:"), self.campo_prioridade)
        raiz.addLayout(parametros)

        botoes = QtWidgets.QHBoxLayout()
        self.botao_prioridade = QtWidgets.QPushButton(tr("Set priority"))
        self.botao_apagar = QtWidgets.QPushButton(tr("Delete triangles"))
        self.botao_limpar = QtWidgets.QPushButton(tr("Clear list"))
        botoes.addWidget(self.botao_limpar)
        botoes.addStretch()
        botoes.addWidget(self.botao_prioridade)
        botoes.addWidget(self.botao_apagar)
        raiz.addLayout(botoes)

        self.rotulo_info = QtWidgets.QLabel("")
        self.rotulo_info.setWordWrap(True)
        raiz.addWidget(self.rotulo_info)

        self.widget = widget
        raiz_tabs.addTab(widget, tr("Triangles"))

        self.combo_tin.currentIndexChanged.connect(
            lambda *_: self._mudar_alvo())
        self.botao_limpar.clicked.connect(lambda: self.limpar())
        self.botao_prioridade.clicked.connect(lambda: self.aplicar_prioridade())
        self.botao_apagar.clicked.connect(lambda: self.apagar())

        self._repovoar_combo()
        if self.combo_tin.count():
            self._mudar_alvo()
        else:
            self.rotulo_info.setText(tr("Create a TIN first"))

    # ------------------------------------------------------------- alvo
    def _repovoar_combo(self, nome_activo=None):
        """Repõe a lista de TINs (mantém a selecção); um objecto criado
        depois do painel aberto passa a aparecer ao mudar de separador."""
        if nome_activo is None:
            nome_activo = self.combo_tin.currentData()
        self.combo_tin.blockSignals(True)
        self.combo_tin.clear()
        for obj in _tins_do_documento(self.doc):
            self.combo_tin.addItem(obj.Label, obj.Name)
        indice = -1
        for i in range(self.combo_tin.count()):
            if self.combo_tin.itemData(i) == nome_activo:
                indice = i
                break
        if indice < 0 and self.combo_tin.count():
            indice = 0
        self.combo_tin.setCurrentIndex(indice)
        self.combo_tin.blockSignals(False)
        # (re)activo o modo se o alvo mudou ou se ainda não há modo
        if (self.combo_tin.currentData() != nome_activo
                and self.combo_tin.count()):
            self._mudar_alvo()
        elif self.tin is not None and self.modo is None:
            self._reiniciar_modo()
    def _mudar_alvo(self):
        nome = self.combo_tin.currentData()
        self.tin = self.doc.getObject(nome) if nome else None
        self.limpar()
        self._reiniciar_modo()

    def _reiniciar_modo(self):
        self.fechar_modo()
        from .selecao import ModoTriangulos

        if self.tin is None or not getattr(self.tin, "ModeloTIN", None):
            self.rotulo_info.setText(
                self.rotulo_info.text() if self.tin is None
                else tr("TIN without triangles"))
            return
        self.modo = ModoTriangulos(self.tin)
        self.modo.ao_capturar = self.ao_capturar
        if not self.modo.instalar():
            self.modo = None
            self.rotulo_info.setText(tr("Selection needs a 3D view"))
            return
        self._refrescar()

    def fechar_modo(self):
        if self.modo is not None:
            self.modo.fechar()
            self.modo = None

    # ------------------------------------------------------------- lógica
    def ao_capturar(self, indice, shift):
        if shift and indice in self.capturados:
            self.capturados.remove(indice)
        elif indice not in self.capturados:
            self.capturados.append(indice)
        else:
            return
        if self.modo is not None:
            self.modo.realcar(self.capturados)
        self._refrescar()

    def limpar(self):
        self.capturados = []
        if self.modo is not None:
            self.modo.limpar_realce()
        self._refrescar()

    def _refrescar(self):
        from PySide import QtWidgets

        self.lista.clear()
        modelo = getattr(self.tin, "ModeloTIN", None) if self.tin else None
        total = len(modelo["triangulos"]) if modelo else 0
        for i in self.capturados:
            item = QtWidgets.QListWidgetItem(self._texto(i, modelo))
            item.setData(0x0100, i)
            self.lista.addItem(item)
        self.rotulo_info.setText(
            f"{len(self.capturados)} / {total} {tr('triangles')} · "
            + tr("Click: capture · Shift+click: toggle"))

    def _texto(self, i, modelo):
        import numpy as np

        try:
            a, b, c = (np.asarray(modelo["vertices"])[v]
                       for v in modelo["triangulos"][i])
            area = float(np.linalg.norm(np.cross(b - a, c - a)) / 2.0)
            return f"#{i} · {area:.1f} m²"
        except Exception:
            return f"#{i}"

    # -------------------------------------------------------------- acções
    def aplicar_prioridade(self):
        """Grava a prioridade escolhida nos triângulos capturados (R7)."""
        from ..objetos.tin import _chave_triangulo

        if self.tin is None or not self.capturados:
            return
        modelo = self.tin.ModeloTIN
        vertices = modelo["vertices"]
        prioridades = dict(self.tin.PrioridadeTriangulos or {})
        valor = self.campo_prioridade.value()
        for i in self.capturados:
            chave = _chave_triangulo(vertices, modelo["triangulos"][i])
            if valor > 0:
                prioridades[chave] = valor
            else:
                prioridades.pop(chave, None)
        self.tin.PrioridadeTriangulos = prioridades
        self.doc.recompute()
        App.Console.PrintMessage(
            f"[Topografia] {len(self.capturados)} "
            f"{tr('triangles at priority')} {valor}\n")
        self._refrescar()

    def apagar(self):
        """Exclui os triângulos capturados da malha (R7) — máscara por
        centroide, aplicada em cada recompute."""
        from ..objetos.tin import _chave_triangulo

        if self.tin is None or not self.capturados:
            return
        modelo = self.tin.ModeloTIN
        vertices = modelo["vertices"]
        excluidos = list(self.tin.TriangulosExcluidos or [])
        for i in self.capturados:
            chave = _chave_triangulo(vertices, modelo["triangulos"][i])
            if chave not in excluidos:
                excluidos.append(chave)
        self.tin.TriangulosExcluidos = excluidos
        self.doc.recompute()
        apagados = self.capturados
        self.limpar()
        self._reiniciar_modo()  # a malha mudou: repõe o modo
        App.Console.PrintMessage(
            f"[Topografia] {len(apagados)} {tr('triangles deleted')}\n")


class PainelSelecao(Painel):
    """Painel de selecção no desenho (R1; cresce para R4/R6/R7)."""

    def __init__(self, doc=None):
        self.doc = doc or App.ActiveDocument or App.newDocument("Topografia")

        from PySide import QtWidgets

        widget = QtWidgets.QWidget()
        raiz = QtWidgets.QVBoxLayout(widget)
        self.tabs = QtWidgets.QTabWidget()
        raiz.addWidget(self.tabs)
        self.form = em_scroll(widget)

        self.tab_pontos = TabPontos(self.doc, self.tabs)
        self.tab_segmentos = TabSegmentos(self.doc, self.tabs)
        self.tab_triangulos = TabTriangulos(self.doc, self.tabs)

        # objectos criados com o painel aberto passam a aparecer ao mudar
        # de separador (as combos repovoam-se sem perder a selecção)
        self.tabs.currentChanged.connect(lambda *_: self.repovoar())

    def repovoar(self):
        """Repõe as combos dos três separadores (documentos mudaram)."""
        self.tab_pontos._repovoar_combo()
        self.tab_segmentos._repovoar_combo()
        self.tab_triangulos._repovoar_combo()

    def accept(self):
        self.tab_pontos.fechar_modo()
        self.tab_segmentos.fechar()
        self.tab_triangulos.fechar_modo()
        import FreeCADGui as Gui

        Gui.Control.closeDialog()
        return True

    def reject(self):
        self.tab_pontos.fechar_modo()
        self.tab_segmentos.fechar()
        self.tab_triangulos.fechar_modo()
        return True
