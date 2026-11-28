# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes das etiquetas de pontos (G2.5) — número/cota/descrição em layers."""
from __future__ import annotations

import pytest

from freecad.topografia.objetos.etiquetas_pontos import EtiquetasPontos
from freecad.topografia.objetos.levantamento import importar
from freecad.topografia.objetos.tin import TIN

AMOSTRA = "levantamento_pnezd.csv"  # 20 pts; elegíveis por omissão: 15


@pytest.fixture()
def lev(doc, dados):
    lev, _ = importar(str(dados / AMOSTRA), doc)
    return lev


@pytest.fixture()
def et(doc, lev):
    obj = doc.addObject("App::FeaturePython", "EtiquetasPontos")
    EtiquetasPontos(obj)
    obj.Levantamento = lev
    doc.recompute()
    return obj


def _grupos(doc, et):
    nomes = dict(et.LayerNomes)
    return {k: doc.getObject(n) for k, n in nomes.items()}


def _textos(layer):
    return [o for o in layer.Group if o.Label.startswith(("ptn_", "ptc_", "ptd_"))]


def test_cria_tres_layers_com_as_contagens_certas(doc, et):
    grupos = _grupos(doc, et)
    assert set(grupos) == {"n", "c", "d"}
    assert len(_textos(grupos["n"])) == 15
    assert len(_textos(grupos["c"])) == 15
    assert len(_textos(grupos["d"])) == 15
    assert len([o for o in grupos["n"].Group
                if o.Label.startswith("ptm_")]) == 15  # marcadores
    assert len(doc.getObject("Levantamento").Model) == 20  # nada tocado


def test_lados_e_justificacoes_sem_sobreposicao(doc, et, lev):
    grupos = _grupos(doc, et)
    ponto = next(p for p in lev.Model.values() if p["Numero"] == "1")
    d = float(et.Deslocamento)
    cota = next(t for t in _textos(grupos["c"])
                if t.Placement.Base.x == pytest.approx(ponto["E"] - d)
                and t.Placement.Base.y == pytest.approx(ponto["N"]))
    desc = next(t for t in _textos(grupos["d"])
                if t.Placement.Base.x == pytest.approx(ponto["E"] + d)
                and t.Placement.Base.y == pytest.approx(ponto["N"]))
    assert cota.Label.startswith("ptc_")
    assert desc.Label.startswith("ptd_")
    assert list(cota.Text)[0] == f"{ponto['Z']:.2f}"
    assert list(desc.Text)[0] == ponto["Codigo"]
    assert cota.Placement.Base.x < ponto["E"] < desc.Placement.Base.x
    numero = next(t for t in _textos(grupos["n"])
                  if t.Label == f"ptn_{next(k for k, v in lev.Model.items() if v is ponto)}")
    assert numero.Placement.Base.y == pytest.approx(ponto["N"] - float(et.AlturaTexto))


def test_idempotente_apos_tres_recomputes(doc, et):
    for _ in range(3):
        doc.recompute()
    grupos = _grupos(doc, et)
    for k in ("n", "c", "d"):
        assert len(_textos(grupos[k])) == 15


def test_mudar_codigos_remove_stalados(doc, et):
    et.Codigos = ["CASA_01_C1"]
    doc.recompute()
    grupos = _grupos(doc, et)
    assert len(_textos(grupos["c"])) == 1
    assert list(_textos(grupos["c"])[0].Text)[0] != ""  # cota do C1
    assert all(o.Label.startswith(("ptc_", "ptn_", "ptd_", "ptm_"))
               for o in grupos["n"].Group)
    et.Codigos = []
    doc.recompute()
    assert len(_textos(grupos["c"])) == 20  # vazio = todos


def test_desactivar_esvazia_mantendo_layers(doc, et):
    grupos = _grupos(doc, et)
    assert len(_textos(grupos["c"])) == 15
    et.Activar = False
    doc.recompute()
    grupos = _grupos(doc, et)
    assert all(grupos[k] is not None for k in ("n", "c", "d"))
    assert all(len(_textos(grupos[k])) == 0 for k in ("n", "c", "d"))
    et.Activar = True
    doc.recompute()
    assert len(_textos(_grupos(doc, et)["c"])) == 15


def test_deslocamento_move_as_ancoras(doc, et, lev):
    et.Deslocamento = 2.0
    doc.recompute()
    grupos = _grupos(doc, et)
    ponto = next(p for p in lev.Model.values() if p["Numero"] == "1")
    assert any(t.Placement.Base.x == pytest.approx(ponto["E"] - 2.0)
               for t in _textos(grupos["c"]))
    assert any(t.Placement.Base.x == pytest.approx(ponto["E"] + 2.0)
               for t in _textos(grupos["d"]))


def test_tin_regenera_com_as_etiquetas_no_documento(doc, lev, et):
    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev]
    tin.CodigosBreakline = ["EIXO"]
    doc.recompute()
    assert "arestas_impostas=0" not in tin.Estatisticas
    assert len(_textos(_grupos(doc, et)["c"])) == 15


def test_sobrevivem_a_save_e_reopen(dados, tmp_path):
    """Documento próprio: saveAs → fecho → reabertura (sem partilhar fixture)."""
    import FreeCAD

    doc = FreeCAD.newDocument("EtpReopen")
    try:
        lev, _ = importar(str(dados / AMOSTRA), doc)
        et = doc.addObject("App::FeaturePython", "EtiquetasPontos")
        EtiquetasPontos(et)
        et.Levantamento = lev
        doc.recompute()
        ficheiro = str(tmp_path / "etp.FCStd")
        doc.saveAs(ficheiro)
        FreeCAD.closeDocument(doc.Name)
        doc2 = FreeCAD.openDocument(ficheiro)
        try:
            et2 = [o for o in doc2.Objects
                   if getattr(getattr(o, "Proxy", None), "Type", "") ==
                   "Topografia::EtiquetasPontos"][0]
            doc2.recompute()
            nomes = dict(et2.LayerNomes)
            assert len(nomes) == 3
            cota = doc2.getObject(nomes["c"])
            assert cota is not None and len(cota.Group) == 15
        finally:
            FreeCAD.closeDocument(doc2.Name)
    except Exception:
        if "EtpReopen" in FreeCAD.listDocuments():
            FreeCAD.closeDocument("EtpReopen")
        raise
