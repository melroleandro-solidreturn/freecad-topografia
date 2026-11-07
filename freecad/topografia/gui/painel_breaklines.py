# SPDX-License-Identifier: LGPL-2.1-or-later
"""Painel de desenho de breaklines por selecção sequencial de pontos (R2/R3).

Modo *Segmento*: cada par de cliques é guardado como uma polilinha de 2
vértices. Modo *Polilinha*: os cliques acumulam-se numa cadeia; Enter (ou
"Concluir") guarda a cadeia; clicar de novo no primeiro ponto (ou
"Fechar") guarda-a como anel fechado. Backspace desfaz o último ponto.

O objecto ``Breaklines`` é criado no arranque (alvo "novo") e cada
polilinha é gravada imediatamente — o desenho fica visível enquanto se
trabalha, e o Cancelar apenas descarta a cadeia em curso (o que já foi
concluído permanece; apagar polilinhas é feito no painel de Selecção).
"""
import FreeCAD as App

from ..i18n import tr
from . import Painel, em_scroll
from .selecao import ModoPontos


def _breaklines_do_documento(doc):
    return [o for o in doc.Objects
            if getattr(getattr(o, "Proxy", None), "Type", "") ==
            "Topografia::Breaklines"]


def _levantamentos_do_documento(doc):
    return [o for o in doc.Objects
            if getattr(getattr(o, "Proxy", None), "Type", "") ==
            "Topografia::Levantamento"]


class PainelBreaklines(Painel):
    """Desenha breaklines por cliques sobre os pontos do levantamento."""

    def __init__(self, doc=None):
        self.doc = doc or App.ActiveDocument or App.newDocument("Topografia")
        self.form = self._criar_ui()
        self.cadeia = []        # [(Name do levantamento, chave), ...]
        self.obj = None         # objecto Breaklines alvo
        self.modo = None        # ModoPontos activo
        self._preparar_alvo()
        self._reiniciar_modo()

    # ------------------------------------------------------------------ UI
    def _criar_ui(self):
        from PySide import QtCore, QtWidgets

        widget = QtWidgets.QWidget()
        raiz = QtWidgets.QVBoxLayout(widget)

        alvo = QtWidgets.QFormLayout()
        self.combo_alvo = QtWidgets.QComboBox()
        self.combo_levantamento = QtWidgets.QComboBox()
        alvo.addRow(tr("Save to:"), self.combo_alvo)
        alvo.addRow(tr("Survey:"), self.combo_levantamento)
        raiz.addLayout(alvo)

        modo_grp = QtWidgets.QGroupBox(tr("Mode"))
        col = QtWidgets.QVBoxLayout(modo_grp)
        self.radio_segmento = QtWidgets.QRadioButton(tr("Single segments"))
        self.radio_polilinha = QtWidgets.QRadioButton(tr("Polyline"))
        self.radio_polilinha.setChecked(True)
        col.addWidget(self.radio_segmento)
        col.addWidget(self.radio_polilinha)
        raiz.addWidget(modo_grp)

        parametros = QtWidgets.QFormLayout()
        self.campo_prioridade = QtWidgets.QSpinBox()
        self.campo_prioridade.setRange(0, 9)
        self.campo_prioridade.setToolTip(
            tr("Higher wins crossings and is enforced first (0 = normal)"))
        parametros.addRow(tr("Priority:"), self.campo_prioridade)
        raiz.addLayout(parametros)

        self.lista = QtWidgets.QListWidget()
        raiz.addWidget(self.lista)

        rodape = QtWidgets.QHBoxLayout()
        self.botao_fechar = QtWidgets.QPushButton(tr("Close ring"))
        self.botao_concluir = QtWidgets.QPushButton(tr("Finish"))
        self.botao_desfazer = QtWidgets.QPushButton(tr("Undo point"))
        rodape.addWidget(self.botao_desfazer)
        rodape.addStretch()
        rodape.addWidget(self.botao_fechar)
        rodape.addWidget(self.botao_concluir)
        raiz.addLayout(rodape)

        self.rotulo_info = QtWidgets.QLabel("")
        self.rotulo_info.setWordWrap(True)
        raiz.addWidget(self.rotulo_info)

        # preenchimento inicial dos combos
        self.combo_alvo.addItem(tr("New object"), None)
        for obj in _breaklines_do_documento(self.doc):
            self.combo_alvo.addItem(obj.Label, obj.Name)
        for obj in _levantamentos_do_documento(self.doc):
            self.combo_levantamento.addItem(obj.Label, obj.Name)

        self.combo_alvo.currentIndexChanged.connect(
            lambda *_: self._preparar_alvo())
        self.combo_levantamento.currentIndexChanged.connect(
            lambda *_: self._reiniciar_modo())
        self.botao_fechar.clicked.connect(lambda: self.concluir(fechada=True))
        self.botao_concluir.clicked.connect(lambda: self.concluir(fechada=False))
        self.botao_desfazer.clicked.connect(lambda: self.desfazer())
        self.radio_segmento.toggled.connect(lambda *_: self._cancelar_cadeia())

        return em_scroll(widget)

    # ---------------------------------------------------------------- alvo
    def _preparar_alvo(self):
        """Cria o objecto Breaklines quando o alvo é "novo"."""
        from ..objetos.breaklines import criar

        nome = self.combo_alvo.currentData()
        if nome is not None:
            self.obj = self.doc.getObject(nome)
            return
        if not _levantamentos_do_documento(self.doc):
            self.rotulo_info.setText(tr("Import a survey first"))
            self.obj = None
            return
        self.obj = criar(self.doc)
        self.combo_alvo.blockSignals(True)
        self.combo_alvo.insertItem(1, self.obj.Label, self.obj.Name)
        self.combo_alvo.setCurrentIndex(1)
        self.combo_alvo.blockSignals(False)

    def _levantamento(self):
        nome = self.combo_levantamento.currentData()
        return self.doc.getObject(nome) if nome else None

    # ---------------------------------------------------------------- modo
    def _reiniciar_modo(self):
        self.fechar_modo()
        lev = self._levantamento()
        if lev is None or not lev.Model or self.obj is None:
            self.rotulo_info.setText(
                tr("No survey with points") if lev is None else "")
            return
        self.modo = ModoPontos(lev)
        self.modo.ao_capturar = self.ao_capturar
        self.modo.enter = self.enter        # Enter no viewport conclui
        self.modo.desfazer = self.desfazer  # Backspace no viewport desfaz
        if not self.modo.instalar():
            self.modo = None
            self.rotulo_info.setText(tr("Drawing needs a 3D view"))
            return
        self._refrescar()

    def fechar_modo(self):
        if self.modo is not None:
            self.modo.fechar()
            self.modo = None
        self._cancelar_cadeia()

    # --------------------------------------------------------------- lógica
    def ao_capturar(self, chave, shift):
        """Um clique capturou a 'chave' do levantamento corrente."""
        lev = self._levantamento()
        if lev is None or shift:
            return  # shift+clique é selecção multi do FreeCAD: ignora
        ref = (lev.Name, chave)

        # clicar de novo no primeiro ponto fecha o anel (modo polilinha)
        if (self.radio_polilinha.isChecked() and len(self.cadeia) >= 3
                and ref == self.cadeia[0]):
            self.concluir(fechada=True)
            return

        self.cadeia.append(ref)
        if self.radio_segmento.isChecked() and len(self.cadeia) == 2:
            self.concluir(fechada=False)  # par completo: segmento fechado
            return
        self._refrescar()

    def desfazer(self):
        if self.cadeia:
            self.cadeia.pop()
            self._refrescar()

    def _cancelar_cadeia(self):
        self.cadeia = []
        self._refrescar()

    def concluir(self, fechada):
        """Grava a cadeia actual no objecto Breaklines."""
        from ..objetos.breaklines import adicionar_polilinha

        if self.obj is None or len(self.cadeia) < 2:
            return
        minimo = 3 if fechada else 2
        if len(self.cadeia) < minimo:
            App.Console.PrintWarning(
                tr("[Topografia] not enough points") + "\n")
            return
        nome = adicionar_polilinha(
            self.obj, self.cadeia, fechada=fechada,
            prioridade=self.campo_prioridade.value())
        self.doc.recompute()
        App.Console.PrintMessage(
            f"[Topografia] {nome}: {len(self.cadeia)} "
            f"{tr('points')}" + (" · " + tr("closed") if fechada else "")
            + "\n")
        self.cadeia = []
        self._refrescar()

    def enter(self):
        """Enter conclui a polilinha (modo polilinha)."""
        if self.radio_polilinha.isChecked():
            self.concluir(fechada=False)

    # ------------------------------------------------------------ interface
    def _refrescar(self):
        self.lista.clear()
        lev = self._levantamento()
        for nome_lev, chave in self.cadeia:
            model = (self.doc.getObject(nome_lev).Model
                     if self.doc.getObject(nome_lev) is not None else {})
            p = model.get(chave)
            texto = (f"{p['Numero']} · {p['Codigo']}" if p
                     else f"{chave} · {tr('missing')}")
            self.lista.addItem(texto)
        n = len(self.cadeia)
        modo_txt = (tr("2 clicks = 1 segment") if self.radio_segmento.isChecked()
                    else tr("Click adds · Enter finishes · 1st point closes"))
        self.rotulo_info.setText(f"{n} {tr('points')} · {modo_txt}")

    def accept(self):
        self.fechar_modo()
        import FreeCADGui as Gui

        Gui.Control.closeDialog()
        return True

    def reject(self):
        self.fechar_modo()
        return True
