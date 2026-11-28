# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes do objecto Perfil (R8): amostragem paramétrica, falhas fora da
superfície e persistência (save/reopen)."""
from __future__ import annotations

import pytest

from freecad.topografia.objetos.levantamento import importar
from freecad.topografia.objetos.perfil import criar_perfil
from freecad.topografia.objetos.polilinha import criar_polilinha
from freecad.topografia.objetos.tin import TIN

# chaves do Model = ordem de importação (pontos_ordenados por número)
EIXO = ["1", "8", "15", "22", "29", "36", "43", "50", "57", "64", "71"]


@pytest.fixture()
def cena(doc, dados):
    """Levantamento pt-PT + TIN + polilinha sobre o eixo (código EIX)."""
    lev, _ = importar(str(dados / "levantamento_ptpt_v2.csv"), doc)
    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev]
    polilinha = criar_polilinha(
        doc, [(lev.Name, c, "v") for c in EIXO], descricao="eixo")
    doc.recompute()
    return lev, tin, polilinha


def test_perfil_amostra_o_eixo(doc, cena):
    lev, tin, polilinha = cena
    perfil = criar_perfil(doc, polilinha, tin, intervalo=10.0)
    doc.recompute()
    assert not perfil.Shape.isNull()
    assert "estacoes=" in perfil.Estatisticas
    assert "falhas=0" in perfil.Estatisticas
    assert len(perfil.Shape.Wires) == 1          # sem falhas: um traço
    pontos = perfil.Pontos
    assert len(pontos) >= 2
    assert pontos[0]["estacao"] == 0.0
    assert pontos[0]["z"] == pytest.approx(100.0)   # P001 é vértice da TIN
    # cota interpolada não sai da amplitude da superfície
    assert all(96.0 <= p["z"] <= 104.0 for p in pontos)


def test_editar_ponto_reamostra_o_perfil(doc, cena):
    lev, tin, polilinha = cena
    perfil = criar_perfil(doc, polilinha, tin, intervalo=10.0)
    doc.recompute()
    assert perfil.Pontos[0]["z"] == pytest.approx(100.0)

    modelo = dict(lev.Model)
    primeiro = dict(modelo["1"])
    primeiro["Z"] = 105.0
    modelo["1"] = primeiro
    lev.Model = modelo                       # Levantamento→TIN→Perfil
    doc.recompute()
    assert perfil.Pontos[0]["z"] == pytest.approx(105.0)


def test_mudar_intervalo_muda_a_amostra(doc, cena):
    lev, tin, polilinha = cena
    perfil = criar_perfil(doc, polilinha, tin, intervalo=10.0)
    doc.recompute()
    finas = len(perfil.Pontos)
    perfil.Intervalo = 25.0
    doc.recompute()
    grossas = len(perfil.Pontos)
    assert grossas < finas


def test_sem_tin_entradas_incompletas(doc, cena):
    lev, tin, polilinha = cena
    perfil = criar_perfil(doc, polilinha, None)
    doc.recompute()
    assert perfil.Shape.isNull()
    assert perfil.Estatisticas == "entradas incompletas"
    assert perfil.Pontos == []


# --------------------------------------------------- falhas fora da TIN
_PATCH = """ponto;codigo;X;Y;cota
A1;TER;0;0;100
A2;TER;20;0;100
A3;TER;40;0;100
B1;TER;0;20;100.5
B2;TER;20;20;100.5
B3;TER;40;20;100.5
C1;TER;0;40;101
C2;TER;20;40;101
C3;TER;40;40;101
"""

_FORA = """ponto;codigo;X;Y;cota
F1;FORA;60;0;99
F2;FORA;80;0;99
"""


@pytest.fixture()
def cena_falhas(doc, tmp_path):
    """TIN só no quadrado [0,40]²; a polilinha sai dele e volta (A1→C3
    →F1→F2→B2) — falhas no meio e no fim, dois traços."""
    f_patch = tmp_path / "patch.csv"
    f_patch.write_text(_PATCH, encoding="utf-8")
    f_fora = tmp_path / "fora.csv"
    f_fora.write_text(_FORA, encoding="utf-8")
    lev_patch, _ = importar(str(f_patch), doc)
    lev_fora, _ = importar(str(f_fora), doc)
    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev_patch]
    vertices = [(lev_patch.Name, "1", "v"),    # A1 (0,0)
                (lev_patch.Name, "9", "v"),    # C3 (40,40)
                (lev_fora.Name, "1", "v"),     # F1 (60,0)  fora
                (lev_fora.Name, "2", "v"),     # F2 (80,0)  fora
                (lev_patch.Name, "5", "v")]    # B2 (20,20) dentro
    polilinha = criar_polilinha(doc, vertices)
    doc.recompute()
    return tin, polilinha


def test_falhas_partem_a_polilinha(doc, cena_falhas):
    tin, polilinha = cena_falhas
    perfil = criar_perfil(doc, polilinha, tin, intervalo=10.0)
    doc.recompute()
    pontos = perfil.Pontos
    assert any(p["z"] is None for p in pontos)          # há falhas
    assert any(p["z"] is not None for p in pontos)      # e acertos
    assert perfil.Pontos[0]["z"] == pytest.approx(100.0)  # A1 na TIN
    assert len(perfil.Shape.Wires) == 2                  # dois traços
    falhas = int(perfil.Estatisticas.split("falhas=")[1].split()[0])
    assert falhas == sum(1 for p in pontos if p["z"] is None)


# ------------------------------------------------------------- persistência
def test_save_reopen_conserva_o_perfil(dados, tmp_path):
    """Documento próprio: saveAs → fecho → reabertura (sem partilhar fixture)."""
    import FreeCAD

    doc = FreeCAD.newDocument("PerfilReopen")
    try:
        lev, _ = importar(str(dados / "levantamento_ptpt_v2.csv"), doc)
        tin = doc.addObject("Mesh::FeaturePython", "TIN")
        TIN(tin)
        tin.Levantamentos = [lev]
        polilinha = criar_polilinha(
            doc, [(lev.Name, c, "v") for c in EIXO], descricao="eixo")
        perfil = criar_perfil(doc, polilinha, tin, intervalo=10.0)
        doc.recompute()
        antes = perfil.Estatisticas
        n_pontos = len(perfil.Pontos)

        ficheiro = str(tmp_path / "perfil.FCStd")
        doc.saveAs(ficheiro)
        FreeCAD.closeDocument(doc.Name)
        doc2 = FreeCAD.openDocument(ficheiro)
        try:
            perfil2 = doc2.getObject("Perfil")
            assert perfil2 is not None
            assert getattr(perfil2.Proxy, "Type", "") == "Topografia::Perfil"
            assert len(perfil2.Pontos) == n_pontos
            assert perfil2.Pontos[0]["z"] == pytest.approx(100.0)
            doc2.recompute()
            assert perfil2.Estatisticas == antes
        finally:
            FreeCAD.closeDocument(doc2.Name)
    except Exception:
        if "PerfilReopen" in FreeCAD.listDocuments():
            FreeCAD.closeDocument("PerfilReopen")
        raise
