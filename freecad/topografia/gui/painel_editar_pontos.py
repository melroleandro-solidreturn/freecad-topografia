# SPDX-License-Identifier: LGPL-2.1-or-later
"""Painel de edição de pontos de um Levantamento.

Tabela filtrável do ``Model`` (nº, código, E, N, Z) com edição inline,
apagar e adicionar. Gravação = cópia editada atribuída de volta ao
``Model`` (o padrão que dispara ``onChanged`` e regenera ``Points`` —
verificado na consola); a TIN/curvas a jusante recomputam por si.
"""
import FreeCAD as App

from ..i18n import tr
from . import Painel, em_scroll

_COLUNAS = ("Numero", "Codigo", "E", "N", "Z")


class PainelEditarPontos(Painel):
    """Edita os pontos do Levantamento seleccionado."""

    def __init__(self, levantamento, doc=None):
        self.levantamento = levantamento
        self.doc = doc or levantamento.Document
        self._removidas = set()  # chaves removidas da tabela nesta sessão
        self.form = self._criar_ui()
        self._ligar_sinais()
        self._carregar()

    # ------------------------------------------------------------------ UI
    def _criar_ui(self):
        from PySide import QtWidgets

        widget = QtWidgets.QWidget()
        raiz = QtWidgets.QVBoxLayout(widget)

        topo = QtWidgets.QHBoxLayout()
        topo.addWidget(QtWidgets.QLabel(tr("Filter (code or number):")))
        self.campo_filtro = QtWidgets.QLineEdit()
        self.campo_filtro.setClearButtonEnabled(True)
        topo.addWidget(self.campo_filtro)
        topo.addStretch()

        self.tabela = QtWidgets.QTableWidget(0, 5)
        self.tabela.setHorizontalHeaderLabels(
            [tr("Point"), tr("Code"), "E", "N", tr("Elevation")])
        self.tabela.verticalHeader().setVisible(False)
        self.tabela.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectRows)

        rodape = QtWidgets.QHBoxLayout()
        self.rotulo_info = QtWidgets.QLabel("")
        self.botao_apagar = QtWidgets.QPushButton(tr("Delete selected"))
        self.botao_adicionar = QtWidgets.QPushButton(tr("Add point"))
        self.botao_gravar = QtWidgets.QPushButton(tr("Apply changes"))
        rodape.addWidget(self.rotulo_info)
        rodape.addStretch()
        rodape.addWidget(self.botao_apagar)
        rodape.addWidget(self.botao_adicionar)
        rodape.addWidget(self.botao_gravar)

        raiz.addLayout(topo)
        raiz.addWidget(self.tabela)
        raiz.addLayout(rodape)
        return em_scroll(widget)

    def _ligar_sinais(self):
        self.campo_filtro.textChanged.connect(lambda *_: self._carregar())
        self.botao_apagar.clicked.connect(lambda: self.apagar_seleccionados())
        self.botao_adicionar.clicked.connect(lambda: self.adicionar_linha())

    # ------------------------------------------------------------ conteúdo
    def _carregar(self):
        from PySide import QtWidgets

        filtro = self.campo_filtro.text().strip().upper()
        modelo = self.levantamento.Model
        linhas = [(chave, p) for chave, p in modelo.items()
                  if not filtro or filtro in p["Codigo"].upper()
                  or filtro in p["Numero"].upper()]
        self.tabela.setRowCount(len(linhas))
        for i, (chave, p) in enumerate(linhas):
            valores = [p["Numero"], p["Codigo"], f"{p['E']:.3f}",
                       f"{p['N']:.3f}", f"{p['Z']:.3f}"]
            for coluna, texto in enumerate(valores):
                self.tabela.setItem(
                    i, coluna, QtWidgets.QTableWidgetItem(texto))
            self.tabela.item(i, 0).setData(0x0100, chave)  # chave original
        self.rotulo_info.setText(
            f"{len(linhas)} / {len(modelo)} {tr('points')} · "
            f"{tr('unsaved changes')}")

    def _ponto_da_linha(self, i):
        def celula(c):
            item = self.tabela.item(i, c)
            return item.text().strip() if item else ""
        return {coluna: celula(c) for c, coluna in enumerate(_COLUNAS)}

    # ------------------------------------------------------------- acções
    def apagar_seleccionados(self):
        for i in sorted({r.row() for r in self.tabela.selectedItems()},
                        reverse=True):
            chave = self.tabela.item(i, 0).data(0x0100)  # UserRole
            if chave:
                self._removidas.add(chave)
            self.tabela.removeRow(i)
        self.rotulo_info.setText(
            f"{self.tabela.rowCount()} {tr('rows in table')} · "
            f"{tr('unsaved changes')}")

    def adicionar_linha(self):
        from PySide import QtWidgets

        i = self.tabela.rowCount()
        self.tabela.insertRow(i)
        self.tabela.setItem(i, 0, QtWidgets.QTableWidgetItem(""))

    def gravar(self):
        """Aplica a tabela sobre o modelo COMPLETO — devolve True se gravou.

        As linhas fora do filtro nunca são tocadas (sem perda silenciosa):
        parte-se do ``Model`` actual, excluem-se as chaves removidas
        explicitamente, aplicam-se as edições (por chave original) e
        acrescentam-se as linhas novas. Avisa (consola + rótulo) sem gravar
        as linhas inválidas/duplicadas.
        """
        modelo_novo = {k: dict(p) for k, p in self.levantamento.Model.items()
                       if k not in self._removidas}
        avisos = []
        for i in range(self.tabela.rowCount()):
            valores = self._ponto_da_linha(i)
            numero = valores["Numero"]
            if not numero:
                avisos.append(f"{tr('row')} {i + 1}: {tr('empty number')}")
                continue
            try:
                ponto = {"Numero": numero,
                         "Codigo": valores["Codigo"].upper(),
                         "E": float(valores["E"].replace(",", ".")),
                         "N": float(valores["N"].replace(",", ".")),
                         "Z": float(valores["Z"].replace(",", "."))}
            except ValueError:
                avisos.append(f"{numero}: {tr('non-numeric coordinate')}")
                continue
            chave = self.tabela.item(i, 0).data(0x0100)
            if not chave:  # linha nova
                chave = str(max(
                    [int(k) for k in modelo_novo if k.isdigit()] or [0]) + 1)
            if any(p["Numero"] == numero
                   for k, p in modelo_novo.items() if k != chave):
                avisos.append(f"{numero}: {tr('duplicate number')}")
                continue  # a linha original sobrevive; só a edição é descartada
            modelo_novo[chave] = ponto

        if avisos:
            App.Console.PrintWarning(
                "[Topografia] " + "; ".join(avisos[:10]) + "\n")
        self.levantamento.Model = modelo_novo  # dispara a regeneração
        self.doc.recompute()
        self._removidas = set()
        self._carregar()
        self.rotulo_info.setText(
            f"{len(modelo_novo)} {tr('points')} · {tr('saved')}"
            + (f" · {len(avisos)} {tr('warnings in console')}: "
               + "; ".join(avisos[:3]) if avisos else ""))
        return bool(modelo_novo)

    def accept(self):
        if self.tabela.rowCount() and not self.gravar():
            return False
        import FreeCADGui as Gui
        Gui.Control.closeDialog()
        return True
