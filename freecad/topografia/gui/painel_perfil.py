# SPDX-License-Identifier: LGPL-2.1-or-later
"""Painel de perfil (R8): terreno amostrado ao longo de uma Polilinha.

A detecção das entradas é uma varredura do documento (funções puras,
testáveis): Alinhamento = objecto ``Topografia::Polilinha``; TIN =
objecto com ``ModeloTIN`` (o mesmo teste da terraplenagem). O painel
cria o ``Perfil`` e, opcionalmente, a ``VistaPerfil`` (folha 2D
estação × cota com escala e exagero).
"""
import FreeCAD as App
import numpy as np

from ..i18n import tr
from . import Painel, em_scroll
from .selecao import ModoPicking, raio_de_clique, triangulo_sob_raio


def e_polilinha(obj):
    return getattr(getattr(obj, "Proxy", None), "Type", "") \
        == "Topografia::Polilinha"


def e_tin(obj):
    return "ModeloTIN" in obj.PropertiesList


def candidatos(doc):
    """Devolve (polilinhas, tins) por varredura do documento."""
    return ([o for o in doc.Objects if e_polilinha(o)],
            [o for o in doc.Objects if e_tin(o)])


def ponto_no_plano_z(origem, direcao, z: float = 0.0):
    """Ponto do raio no plano Z = z (puro); ``None`` se paralelo ou atrás.

    Não é o fallback do «Pick in 3D view»: em perspectiva um clique no
    vazio intersecta o plano a centenas de metros do que se VÊ — usa-se
    o ponto FOCAL sob o cursor (o sítio visual do clique).
    """
    O = np.asarray(origem, dtype=float)
    D = np.asarray(direcao, dtype=float)
    if abs(D[2]) < 1e-12:
        return None
    t = (float(z) - O[2]) / D[2]
    if t <= 1e-9:
        return None
    return tuple(O + t * D)


def ponto_do_hit(vertices, triangulos, indice, origem, direcao):
    """Ponto 3D do hit do raio no triângulo ``indice`` (Möller–Trumbore
    num único triângulo; ``None`` se falhou a revalidação)."""
    V = np.asarray(vertices, dtype=float)
    T = np.asarray(triangulos, dtype=int)
    O = np.asarray(origem, dtype=float)
    D = np.asarray(direcao, dtype=float)
    norma = float(np.linalg.norm(D))
    if norma < 1e-12:
        return None
    D = D / norma
    v0, v1, v2 = V[T[indice, 0]], V[T[indice, 1]], V[T[indice, 2]]
    e1, e2 = v1 - v0, v2 - v0
    p = np.cross(D, e2)
    det = float(e1 @ p)
    if abs(det) < 1e-12:
        return None
    inv = 1.0 / det
    tt = O - v0
    u = float(tt @ p) * inv
    q = np.cross(tt, e1)
    v = float(D @ q) * inv
    t = float(e2 @ q) * inv
    if u < -1e-9 or v < -1e-9 or u + v > 1 + 1e-9 or t <= 1e-9:
        return None
    return tuple(O + t * D)


class ModoPosicaoFolha(ModoPicking):
    """Um clique na vista escolhe o canto da folha (R8, pedido do
    utilizador). Hit na TIN → (x, y) do ponto tocado; clique no vazio →
    o PONTO FOCAL sob o cursor (o sítio visual do clique — o plano z=0
    ao longo do raio ficaria a centenas de metros). A folha vive
    deitada no plano XY: só X e Y interessam (z=0)."""

    def __init__(self, painel, tin, view=None):
        super().__init__(view)
        self.painel = painel
        modelo = getattr(tin, "ModeloTIN", {}) or {}
        vertices = np.asarray(modelo.get("vertices", []), dtype=float)
        origem = np.asarray(modelo.get("origem", (0.0, 0.0, 0.0)),
                            dtype=float)
        if len(vertices):
            vertices = vertices - origem          # LOCAIS: como o ModoTriangulos
        self.vertices = vertices
        self.triangulos = np.asarray(modelo.get("triangulos", []),
                                     dtype=int)

    def clique(self, pos, shift):
        ponto = None
        try:
            origem, direcao = raio_de_clique(self.view, *pos)
            if len(self.triangulos):
                i = triangulo_sob_raio(self.vertices, self.triangulos,
                                       origem, direcao)
                if i is not None:
                    ponto = ponto_do_hit(self.vertices, self.triangulos, i,
                                         origem, direcao)
        except Exception:
            ponto = None
        if ponto is None:
            try:                      # vazio: onde o cursor ESTÁ a apontar
                focal = self.view.getPoint(int(round(pos[0])),
                                            int(round(pos[1])))
                ponto = (focal.x, focal.y, 0.0)
            except Exception:
                return
        self.fechar()
        if self.ao_fechar is not None:
            self.ao_fechar()
        self.painel._aplica_ponto((ponto[0], ponto[1], 0.0))


class PainelPerfil(Painel):
    """Cria o objecto Perfil (e a VistaPerfil opcional)."""

    def __init__(self, doc=None):
        self.doc = doc or App.ActiveDocument or App.newDocument("Topografia")
        self.objecto_criado = None
        self.vista_criada = None
        self.modo = None                    # captação da posição (se activa)
        self.form = self._criar_ui()
        self._ligar_sinais()
        self._pre_seleccionar()

    def reject(self):
        if self.modo is not None:
            self.modo.fechar()
            self.modo = None
        return True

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
        self.campo_escala.setRange(1.0, 100000.0)
        self.campo_escala.setDecimals(0)
        self.campo_escala.setValue(1.0)
        self.campo_escala.setToolTip(tr(
            "1:1 draws the sheet at the real profile size"))
        self.campo_exagero = QtWidgets.QSpinBox()
        self.campo_exagero.setRange(1, 50)
        self.campo_exagero.setValue(10)
        self.campo_exagero.setSuffix(" ×")
        folha.addRow(tr("Horizontal scale 1:"), self.campo_escala)
        folha.addRow(tr("Vertical exaggeration:"), self.campo_exagero)

        # posição da folha no projecto (pré-definida ao lado da TIN)
        self._posicao_editada = False
        caixa_pos = QtWidgets.QWidget()
        linha_pos = QtWidgets.QHBoxLayout(caixa_pos)
        linha_pos.setContentsMargins(0, 0, 0, 0)
        self.pos_x = QtWidgets.QDoubleSpinBox()
        self.pos_y = QtWidgets.QDoubleSpinBox()
        self.pos_z = QtWidgets.QDoubleSpinBox()
        for campo in (self.pos_x, self.pos_y, self.pos_z):
            campo.setRange(-1e6, 1e6)
            campo.setDecimals(3)
            campo.setSuffix(" m")
            linha_pos.addWidget(campo)
        folha.addRow(tr("Sheet position (X, Y, Z):"), caixa_pos)

        self.botao_captura = QtWidgets.QPushButton(tr("Pick in 3D view"))
        self.botao_captura.setToolTip(tr(
            "Click a point in the 3D view to anchor the sheet there "
            "(on the TIN, or on the XY plane at z=0)"))
        folha.addRow("", self.botao_captura)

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
        self._preenche_posicao()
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
        self.combo_tin.currentIndexChanged.connect(
            lambda _=0: self._preenche_posicao())
        self.botao_captura.clicked.connect(lambda: self._inicia_captura())
        for campo in (self.pos_x, self.pos_y, self.pos_z):
            campo.valueChanged.connect(self._posicao_manual)

    def _posicao_manual(self, *_):
        """O utilizador tocou na posição: deixa de ser pré-preenchida."""
        self._posicao_editada = True

    # ------------------------------------------------- posição via cursor
    def _inicia_captura(self):
        """Activa a escolha do canto da folha com um clique na vista 3D."""
        tin = self._objecto(self.combo_tin)
        try:
            import FreeCADGui as Gui

            view = Gui.ActiveDocument.ActiveView
        except Exception:
            view = None
        if view is None or tin is None:
            self.rotulo_aviso.setText(tr(
                "[Topografia] a 3D view and a TIN are required to pick"))
            return
        self.modo = ModoPosicaoFolha(self, tin, view=view)
        self.modo.ao_fechar = self._termina_captura
        if not self.modo.instalar():
            self.modo = None
            self.rotulo_aviso.setText(tr("Selection needs a 3D view"))
            return
        self.botao_captura.setEnabled(False)
        self.rotulo_aviso.setText(tr(
            "Click in the 3D view to place the sheet (ESC cancels)"))

    def _termina_captura(self):
        """Reactiva o botão (fim da captação — clique ou ESC)."""
        self.botao_captura.setEnabled(True)

    def _aplica_ponto(self, ponto):
        """O ponto escolhido na vista torna-se o canto da folha (no
        plano XY — só X e Y interessam; a folha fica a z=0)."""
        self._posicao_editada = True
        for campo, valor in ((self.pos_x, ponto[0]), (self.pos_y, ponto[1]),
                             (self.pos_z, 0.0)):
            campo.blockSignals(True)
            campo.setValue(float(valor))
            campo.blockSignals(False)
        self.rotulo_aviso.setText("")
        App.Console.PrintMessage(
            f"[Topografia] {tr('sheet position')}: "
            f"({ponto[0]:.3f}, {ponto[1]:.3f}, 0)\n")

    def _preenche_posicao(self):
        """Pré-definição da posição da folha: ao lado do terreno, deitada
        no plano XY a z=0 (a partir da bounding box da TIN seleccionada)."""
        if self._posicao_editada:
            return
        pos = App.Vector(0.0, -500.0, 0.0)
        tin = self._objecto(self.combo_tin)
        try:
            bb = tin.Mesh.BoundBox
            if bb.YLength > 0:
                pos = App.Vector(bb.XMin, bb.YMin - (bb.YLength + 50.0), 0.0)
        except Exception:
            pass
        for campo, valor in ((self.pos_x, pos.x), (self.pos_y, pos.y),
                             (self.pos_z, pos.z)):
            campo.blockSignals(True)
            campo.setValue(float(valor))
            campo.blockSignals(False)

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

            posicao = App.Vector(self.pos_x.value(), self.pos_y.value(),
                                 self.pos_z.value())
            self.vista_criada = criar_vista(
                self.doc, obj, self.campo_escala.value(),
                self.campo_exagero.value(), posicao=posicao)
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
