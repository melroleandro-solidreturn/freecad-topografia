# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes das etiquetas de cota das curvas principais (G2.1)."""
from __future__ import annotations

import pytest

from freecad.topografia.objetos.curvas import CurvasDeNivel
from freecad.topografia.objetos.etiquetas_curvas import EtiquetasCurvas
from freecad.topografia.objetos.levantamento import Levantamento
from freecad.topografia.objetos.tin import TIN


def _constroi_rampa(doc):
    """Grelha 11×11 com cotas 0..10 m — contornos reais nos níveis 1..9."""
    lev = doc.addObject("Points::FeaturePython", "Levantamento")
    Levantamento(lev)
    modelo, k = {}, 0
    for i in range(11):
        for j in range(11):
            k += 1
            modelo[str(k)] = {"Numero": str(k), "Codigo": "DEM",
                              "E": i * 5.0, "N": j * 5.0, "Z": (i + j) * 0.5}
    lev.Model = modelo
    doc.recompute()
    return lev


@pytest.fixture()
def rampa(doc):
    return _constroi_rampa(doc)


@pytest.fixture()
def curvas(doc, rampa):
    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [rampa]
    doc.recompute()
    obj = doc.addObject("Part::FeaturePython", "Curvas")
    CurvasDeNivel(obj)
    obj.TIN = tin
    doc.recompute()
    return obj


def _etiquetas(doc, curvas):
    obj = doc.addObject("App::FeaturePython", "EtiquetasCurvas")
    EtiquetasCurvas(obj)
    obj.Curvas = curvas
    doc.recompute()
    return obj


def _textos(doc, etiquetas):
    from freecad.topografia.objetos.etiquetas_curvas import _nome_grupo

    grupo = doc.getObject(_nome_grupo(etiquetas))
    return sorted(grupo.Group, key=lambda t: t.Label) if grupo else []


def test_curvas_expoem_os_niveis_principais(curvas):
    # z=0 e z=10 degeneram num ponto (canto da grelha): sem fio, sem etiqueta
    assert [n["nivel"] for n in curvas.Niveis] == [5.0]
    for n in curvas.Niveis:  # âncoras dentro da grelha 50×50 m
        assert 0.0 <= n["x"] <= 50.0 and 0.0 <= n["y"] <= 50.0
        assert n["z"] == n["nivel"]


def test_etiquetas_cria_um_texto_por_nivel_principal(doc, curvas):
    et = _etiquetas(doc, curvas)
    textos = _textos(doc, et)
    assert [t.Label for t in textos] == ["cota_5"]
    assert [list(t.Text)[0] for t in textos] == ["5 m"]
    assert textos[0].Placement.Base.z == 5.0


def test_etiquetas_idempotente_apos_tres_recomputes(doc, curvas):
    et = _etiquetas(doc, curvas)
    for _ in range(3):
        doc.recompute()
    assert len(_textos(doc, et)) == 1


def test_etiquetas_regenam_ao_mudar_o_intervalo_maior(doc, curvas):
    et = _etiquetas(doc, curvas)
    curvas.IntervaloMaior = 2.0
    doc.recompute()
    textos = _textos(doc, et)
    assert [t.Label for t in textos] == ["cota_2", "cota_4", "cota_6", "cota_8"]


def test_etiquetas_desactivadas_limpa_o_grupo(doc, curvas):
    et = _etiquetas(doc, curvas)
    assert len(_textos(doc, et)) == 1
    et.Activar = False
    doc.recompute()
    assert _textos(doc, et) == []


def test_etiquetas_sobrevivem_a_save_e_reopen(tmp_path):
    """Documento próprio: saveAs → fecho → reabertura (sem partilhar fixture)."""
    import FreeCAD

    doc = FreeCAD.newDocument("EtiquetasReopen")
    try:
        lev = _constroi_rampa(doc)
        tin = doc.addObject("Mesh::FeaturePython", "TIN")
        TIN(tin)
        tin.Levantamentos = [lev]
        doc.recompute()
        curvas = doc.addObject("Part::FeaturePython", "Curvas")
        CurvasDeNivel(curvas)
        curvas.TIN = tin
        _etiquetas(doc, curvas)
        ficheiro = str(tmp_path / "etiquetas.FCStd")
        doc.saveAs(ficheiro)
        FreeCAD.closeDocument(doc.Name)
        doc2 = FreeCAD.openDocument(ficheiro)
        try:
            et2 = [o for o in doc2.Objects
                   if getattr(getattr(o, "Proxy", None), "Type", "") ==
                   "Topografia::EtiquetasCurvas"][0]
            doc2.recompute()
            from freecad.topografia.objetos.etiquetas_curvas import _nome_grupo
            grupo = doc2.getObject(_nome_grupo(et2))
            assert grupo is not None and len(grupo.Group) == 1
        finally:
            FreeCAD.closeDocument(doc2.Name)
    except Exception:
        if "EtiquetasReopen" in FreeCAD.listDocuments():
            FreeCAD.closeDocument("EtiquetasReopen")
        raise
