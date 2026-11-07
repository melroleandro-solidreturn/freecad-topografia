# SPDX-License-Identifier: LGPL-2.1-or-later
"""Painel de perfil (R8): terreno amostrado ao longo de uma Polilinha.

A detecção das entradas é uma varredura do documento (funções puras,
testáveis): Alinhamento = objecto ``Topografia::Polilinha``; TIN =
objecto com ``ModeloTIN`` (o mesmo teste da terraplenagem). O painel
cria o ``Perfil`` e, opcionalmente, a ``VistaPerfil`` (folha 2D
estação × cota com escala e exagero).
"""
import FreeCAD as App

from ..i18n import tr
from . import Painel, em_scroll


def e_polilinha(obj):
    return getattr(getattr(obj, "Proxy", None), "Type", "") \
        == "Topografia::Polilinha"


def e_tin(obj):
    return "ModeloTIN" in obj.PropertiesList


def candidatos(doc):
    """Devolve (polilinhas, tins) por varredura do documento."""
    return ([o for o in doc.Objects if e_polilinha(o)],
            [o for o in doc.Objects if e_tin(o)])


class PainelPerfil(Painel):
    """Cria o objecto Perfil (e a VistaPerfil opcional)."""

    def __init__(self, doc=None):
        self.doc = doc or App.ActiveDocument or App.newDocument("Topografia")
        self.objecto_criado = None
        self.vista_criada = None
        self.form = self._criar_ui()
        self._ligar_sinais()
        self._pre_seleccionar()

    # ------------------------------------------------------------------ UI
    def _criar_ui(self):
        from PySide import QtWidgets

        widget = QtWidgets.QWidget()
        raiz = QtWidgets.QVBoxLayout(widget)

        entradas = QtWidgets.QFormLayout()
        self.combo_polilinha = QtWidgets.QComboBox()
        self.combo_tin = QtWidgets.QComboBox()
        entradas.addRow(tr("Alignment (polyline):"), self.combo_polilinha)
        entradas.addRow(tr("Terrain (TIN):"), self.combo_tin)

        amostragem = QtWidgets.QFormLayout()
        self.campo_intervalo = QtWidgets.QDoubleSpinBox()
        self.campo_intervalo.setRange(0.1, 500.0)
        self.campo_intervalo.setValue(10.0)
        self.campo_intervalo.setSuffix(" m")
        amostragem.addRow(tr("Sampling interval:"), self.campo_intervalo)

        self.caixa_vista = QtWidgets.QCheckBox(
            tr("Create 2D view (station × elevation)"))
        self.caixa_vista.setChecked(True)
        folha = QtWidgets.QFormLayout()
        self.campo_escala = QtWidgets.QDoubleSpinBox()
        self.campo_escala.setRange(100.0, 100000.0)
        self.campo_escala.setDecimals(0)
        self.campo_escala.setValue(1000.0)
        self.campo_exagero = QtWidgets.QSpinBox()
        self.campo_exagero.setRange(1, 50)
        self.campo_exagero.setValue(10)
        self.campo_exagero.setSuffix(" ×")
        folha.addRow(tr("Horizontal scale 1:"), self.campo_escala)
        folha.addRow(tr("Vertical exaggeration:"), self.campo_exagero)

        self.rotulo_aviso = QtWidgets.QLabel("")
        self.rotulo_aviso.setWordWrap(True)

        botoes = QtWidgets.QHBoxLayout()
        self.botao_criar = QtWidgets.QPushButton(tr("Create profile"))
        botoes.addWidget(self.botao_criar)
        botoes.addStretch()

        raiz.addLayout(entradas)
        raiz.addLayout(amostragem)
        raiz.addWidget(self.caixa_vista)
        raiz.addLayout(folha)
        raiz.addWidget(self.rotulo_aviso)
        raiz.addLayout(botoes)

        self._povoar_combos()
        self._actualiza_folha(self.caixa_vista.isChecked())
        return em_scroll(widget)

    def _povoar_combos(self):
        polilinhas, tins = candidatos(self.doc)
        for combo, lista in ((self.combo_polilinha, polilinhas),
                             (self.combo_tin, tins)):
            combo.clear()
            for obj in lista:
                combo.addItem(obj.Label, obj.Name)
        if not (polilinhas and tins):
            self.rotulo_aviso.setText(tr(
                "A polyline over survey points and a TIN are required "
                "(draw the polyline and create the TIN first)."))

    def _ligar_sinais(self):
        self.botao_criar.clicked.connect(lambda: self.criar())
        self.caixa_vista.toggled.connect(self._actualiza_folha)

    def _actualiza_folha(self, activo: bool):
        self.campo_escala.setEnabled(activo)
        self.campo_exagero.setEnabled(activo)

    def _pre_seleccionar(self):
        try:
            import FreeCADGui as Gui

            seleccionados = {o.Name for o in Gui.Selection.getSelection()}
        except Exception:
            seleccionados = set()
        for combo in (self.combo_polilinha, self.combo_tin):
            for i in range(combo.count()):
                if combo.itemData(i) in seleccionados:
                    combo.setCurrentIndex(i)
                    break

    # --------------------------------------------------------------- acção
    def _objecto(self, combo):
        nome = combo.currentData()
        return self.doc.getObject(nome) if nome else None

    def criar(self):
        """Cria o Perfil (e a VistaPerfil se pedida); devolve o êxito."""
        polilinha = self._objecto(self.combo_polilinha)
        tin = self._objecto(self.combo_tin)
        if not (polilinha and tin):
            App.Console.PrintError(
                tr("[Topografia] a polyline and a TIN are required") + "\n")
            return False
        from ..objetos.perfil import criar_perfil

        obj = criar_perfil(self.doc, polilinha, tin,
                           self.campo_intervalo.value())
        if self.caixa_vista.isChecked():
            from ..objetos.vista_perfil import criar_vista

            self.vista_criada = criar_vista(
                self.doc, obj, self.campo_escala.value(),
                self.campo_exagero.value())
        self.doc.recompute()
        self.objecto_criado = obj
        App.Console.PrintMessage(
            f"[Topografia] {obj.Label}: {obj.Estatisticas}\n")
        if self.vista_criada is not None:
            App.Console.PrintMessage(
                f"[Topografia] {self.vista_criada.Label}: "
                f"{self.vista_criada.Resumo}\n")
        return bool(obj.Pontos)

    def accept(self):
        if self.objecto_criado is None and not self.criar():
            return False
        try:
            import FreeCADGui as Gui

            Gui.Control.closeDialog()
        except Exception:
            pass
        return True
