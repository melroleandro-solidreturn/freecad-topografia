# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes do painel Editar pontos (G3-lite)."""
from __future__ import annotations

import pytest

from freecad.topografia.gui.painel_editar_pontos import PainelEditarPontos
from freecad.topografia.objetos.levantamento import importar
from freecad.topografia.objetos.tin import TIN

AMOSTRA = "levantamento_pnezd.csv"


@pytest.fixture()
def lev(doc, dados):
    lev, _ = importar(str(dados / AMOSTRA), doc)
    return lev


def test_tabela_carrega_e_filtra(qapp, lev):
    painel = PainelEditarPontos(lev)
    assert painel.tabela.rowCount() == 20
    painel.campo_filtro.setText("BERMA")
    assert painel.tabela.rowCount() == 2
    painel.campo_filtro.setText("12")
    assert painel.tabela.rowCount() == 1
    assert painel.tabela.item(0, 0).text() == "12"


def test_edicao_com_filtro_preserva_o_resto(qapp, doc, lev):
    """Regressão do walkthrough: gravar com filtro activo NÃO perde os
    pontos fora do filtro."""
    painel = PainelEditarPontos(lev)
    painel.campo_filtro.setText("12")
    assert painel.tabela.rowCount() == 1
    painel.tabela.item(0, 1).setText("EIXO")   # era LANCIL_ESQ
    assert painel.gravar() is True
    assert len(lev.Model) == 20                 # nada se perdeu
    assert lev.Points.CountPoints == 20
    ponto = next(p for p in lev.Model.values() if p["Numero"] == "12")
    assert ponto["Codigo"] == "EIXO"            # a edição foi aplicada

    # a TIN ligada regenera com o novo código como breakline
    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev]
    tin.CodigosBreakline = ["EIXO"]
    doc.recompute()
    assert "arestas_impostas=0" not in tin.Estatisticas


def test_coordenada_edited_e_validada(qapp, lev):
    painel = PainelEditarPontos(lev)
    assert painel.tabela.item(0, 0).text() == "1"
    painel.tabela.item(0, 4).setText("150,5")  # decimal vírgula aceita
    assert painel.gravar() is True
    ponto = next(p for p in lev.Model.values() if p["Numero"] == "1")
    assert ponto["Z"] == 150.5

    painel.tabela.item(0, 4).setText("lixo")
    painel.gravar()
    assert "non-numeric coordinate" in painel.rotulo_info.text()


def test_apagar_e_duplicado(qapp, lev):
    painel = PainelEditarPontos(lev)
    painel.tabela.selectRow(0)
    painel.apagar_seleccionados()
    assert painel.tabela.rowCount() == 19
    assert painel.gravar() is True
    assert len(lev.Model) == 19
    assert not any(p["Numero"] == "1" for p in lev.Model.values())

    # nº duplicado: a edição é descartada com aviso; o ponto original sobrevive
    painel2 = PainelEditarPontos(lev)
    painel2.tabela.item(1, 0).setText(painel2.tabela.item(0, 0).text())
    n_antes = len(lev.Model)
    painel2.gravar()
    assert "duplicate number" in painel2.rotulo_info.text()
    assert len(lev.Model) == n_antes            # nada destruído
    assert lev.Points.CountPoints == n_antes
