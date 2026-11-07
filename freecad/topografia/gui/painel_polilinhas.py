# SPDX-License-Identifier: LGPL-2.1-or-later
"""Painel de desenho de polilinhas sobre pontos do levantamento.

A lógica do protocolo vive na :class:`MaquinaPolilinha` (pura, testável);
este painel é casca fina: capta pontos com o ``ModoPontos`` (raio sobre o
desenho), alimenta a máquina, mostra a cadeira com o tipo de cada vértice
e grava cada polilinha concluída num objecto próprio dentro da pasta
"Polylines" do Levantamento.

Estados (espelhados no botão e no rótulo): ``normal`` — cliques
acrescentam vértices (linhas); ``armado`` (tecla A ou botão) — o próximo
clique é a PASSAGEM do arco; ``pendente`` — o clique seguinte fecha o
arco. Backspace cancela o arco/desfaz; Enter conclui; clicar de novo no
primeiro ponto (ou "Fechar anel") conclui fechada.
"""
import FreeCAD as App

from ..i18n import tr
from . import Painel, em_scroll
from .selecao import ModoPontos, _dbg


def _levantamentos_do_documento(doc):
    return [o for o in doc.Objects
            if getattr(getattr(o, "Proxy", None), "Type", "") ==
            "Topografia::Levantamento"]


class PainelPolilinhas(Painel):
    """Desenha polilinhas (linhas e arcos de 3 pontos) sobre os pontos."""

    def __init__(self, doc=None):
        from ..objetos.polilinha import MaquinaPolilinha

        self.doc = doc or App.ActiveDocument or App.newDocument("Topografia")
        self.form = self._criar_ui()
        self.maquina = MaquinaPolilinha()
        self.modo = None  # ModoPontos activo
        self._reiniciar_modo()

    # ------------------------------------------------------------------ UI
    def _criar_ui(self):
        from PySide import QtWidgets

        widget = QtWidgets.QWidget()
        raiz = QtWidgets.QVBoxLayout(widget)

        topo = QtWidgets.QFormLayout()
        self.combo_levantamento = QtWidgets.QComboBox()
        self.campo_tolerancia = QtWidgets.QDoubleSpinBox()
        self.campo_tolerancia.setRange(0.0, 1000.0)
        self.campo_tolerancia.setDecimals(2)
        self.campo_tolerancia.setSuffix(" m")
        self.campo_tolerancia.setToolTip(
            tr("0 = half the median nearest-neighbour distance"))
        topo.addRow(tr("Survey:"), self.combo_levantamento)
        topo.addRow(tr("Snap tolerance:"), self.campo_tolerancia)
        raiz.addLayout(topo)

        estado = QtWidgets.QHBoxLayout()
        self.botao_arco = QtWidgets.QPushButton(tr("Arc (A)"))
        self.botao_arco.setCheckable(True)
        self.botao_arco.setToolTip(
            tr("Next point is the arc pass-through; one arc per arm"))
        estado.addWidget(self.botao_arco)
        estado.addStretch()
        raiz.addLayout(estado)

        self.lista = QtWidgets.QListWidget()
        raiz.addWidget(self.lista)

        rodape = QtWidgets.QHBoxLayout()
        self.botao_desfazer = QtWidgets.QPushButton(tr("Undo point"))
        self.botao_fechar = QtWidgets.QPushButton(tr("Close ring"))
        self.botao_concluir = QtWidgets.QPushButton(tr("Finish"))
        rodape.addWidget(self.botao_desfazer)
        rodape.addStretch()
        rodape.addWidget(self.botao_fechar)
        rodape.addWidget(self.botao_concluir)
        raiz.addLayout(rodape)

        self.rotulo_info = QtWidgets.QLabel("")
        self.rotulo_info.setWordWrap(True)
        raiz.addWidget(self.rotulo_info)

        for obj in _levantamentos_do_documento(self.doc):
            self.combo_levantamento.addItem(obj.Label, obj.Name)

        self.combo_levantamento.currentIndexChanged.connect(
            lambda *_: self._reiniciar_modo())
        self.campo_tolerancia.valueChanged.connect(
            lambda *_: self._reiniciar_modo())
        self.botao_arco.clicked.connect(lambda: self.alternar_arco())
        self.botao_desfazer.clicked.connect(lambda: self.desfazer())
        self.botao_fechar.clicked.connect(lambda: self.concluir(fechada=True))
        self.botao_concluir.clicked.connect(lambda: self.concluir(False))
        return em_scroll(widget)

    # ---------------------------------------------------------------- modo
    def _levantamento(self):
        nome = self.combo_levantamento.currentData()
        return self.doc.getObject(nome) if nome else None

    def _reiniciar_modo(self):
        self.fechar_modo()
        lev = self._levantamento()
        if lev is None or not lev.Model:
            _dbg(f"painel: sem alvo (lev={lev!r})")
            self.rotulo_info.setText(
                tr("No survey with points") if lev is None else "")
            return
        _dbg(f"painel: alvo '{lev.Name}' ({len(lev.Model)} pontos), "
             f"tolerância {self.campo_tolerancia.value()} m")
        self.modo = ModoPontos(lev, tolerancia=self.campo_tolerancia.value())
        self.modo.ao_capturar = self.ao_capturar
        self.modo.enter = lambda: self.concluir(False)
        self.modo.desfazer = self.desfazer
        self.modo.atalho = self.atalho  # tecla A arma/desarma o arco
        if not self.modo.instalar():
            self.modo = None
            _dbg("painel: modo NÃO instalado — sem vista 3D")
            self.rotulo_info.setText(tr("Drawing needs a 3D view"))
            return
        _dbg("painel: modo instalado, captação activa")
        self._refrescar()

    def fechar_modo(self):
        if self.modo is not None:
            self.modo.fechar()
            self.modo = None
        # troca de levantamento/tolerância (ou fecho do painel): a cadeia
        # em curso já não faz sentido — descarta-se
        self.maquina.cadeia = []
        self.maquina.estado = self.maquina.NORMAL
        self.maquina.aviso = ""

    # --------------------------------------------------------------- lógica
    def ao_capturar(self, chave, shift):
        if shift:
            return  # shift+clique é selecção multi do FreeCAD: ignora
        try:
            lev = self._levantamento()
            if lev is None:
                return
            evento = self.maquina.clique((lev.Name, chave))
            _dbg(f"painel: clique chave='{chave}' → evento={evento}, "
                 f"cadeia={len(self.maquina.cadeia)}")
            if evento == "fechada":
                self.concluir(fechada=True)
                return
            if evento is None:
                App.Console.PrintWarning(
                    "[Topografia] " + self.maquina.aviso + "\n")
            self._refrescar()
        except Exception:
            import traceback

            App.Console.PrintError(
                "[Topografia] erro na captação da polilinha:\n"
                + traceback.format_exc())

    def alternar_arco(self):
        self.maquina.alternar_arco()
        self._refrescar()

    def atalho(self, tecla):
        _dbg(f"painel: atalho '{tecla}'")
        if tecla == "A":
            self.alternar_arco()

    def desfazer(self):
        self.maquina.desfazer()
        self._refrescar()

    def concluir(self, fechada):
        from ..objetos.polilinha import criar_polilinha

        vertices = self.maquina.concluir(fechada=fechada)
        _dbg(f"painel: concluir(fechada={fechada}) → "
             f"{len(vertices) if vertices is not None else 'inválida'} vértices")
        if vertices is None:
            App.Console.PrintWarning(
                "[Topografia] " + self.maquina.aviso + "\n")
            self._refrescar()
            return
        lev = self._levantamento()
        obj = criar_polilinha(self.doc, vertices, fechada=fechada,
                              levantamento=lev)
        self.doc.recompute()
        arcos = sum(1 for _, _, t in vertices if t == "m")
        App.Console.PrintMessage(
            f"[Topografia] {obj.Label}: {len(vertices)} {tr('points')}"
            + f" · {arcos} {tr('arcs')}"
            + (" · " + tr("closed") if fechada else "") + "\n")
        self._refrescar()

    # ------------------------------------------------------------ interface
    def _refrescar(self):
        from PySide import QtWidgets

        self.lista.clear()
        cadeia = self.maquina.cadeia
        for i, (nome_lev, chave, tipo) in enumerate(cadeia):
            m = (self.doc.getObject(nome_lev).Model
                 if self.doc.getObject(nome_lev) is not None else {})
            p = m.get(chave)
            # rótulo por tipo: v normal · m passagem · o v após m fecha arco
            anterior = cadeia[i - 1][2] if i > 0 else None
            if tipo == "m":
                sufixo = tr("pass-through")
            elif anterior == "m":
                sufixo = tr("arc end")
            else:
                sufixo = tr("line")
            base = (f"{p['Numero']} · {p['Codigo']}" if p
                    else f"{chave} · {tr('missing')}")
            item = QtWidgets.QListWidgetItem(f"{base} · {sufixo}")
            item.setData(0x0100, (nome_lev, chave))
            self.lista.addItem(item)

        self.botao_arco.setChecked(self.maquina.armado())
        estado = self.maquina.estado
        if estado == self.maquina.PENDENTE:
            dica = tr("Arc pending: click the end point")
        elif estado == self.maquina.ARMADO:
            dica = tr("Arc armed: click the pass-through point")
        else:
            dica = tr("Next: line · A = arc")
        self.rotulo_info.setText(f"{len(self.maquina.cadeia)} "
                                 f"{tr('points')} · {dica}"
                                 + (f" · {self.maquina.aviso}"
                                    if self.maquina.aviso else ""))

    def accept(self):
        self.fechar_modo()
        import FreeCADGui as Gui

        Gui.Control.closeDialog()
        return True

    def reject(self):
        self.fechar_modo()
        return True
