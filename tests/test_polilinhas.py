# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes das Polilinhas: protocolo (máquina de estados), geometria
linha/arco/degradações, árvore (pasta Polylines) e persistência."""
from __future__ import annotations

import pytest

from freecad.topografia.objetos.levantamento import importar
from freecad.topografia.objetos.polilinha import (
    MaquinaPolilinha,
    ao_apagar,
    criar_polilinha,
    grupo_polilinhas_do_levantamento,
    polilinhas_do_levantamento,
)

AMOSTRA = "levantamento_pnezd.csv"


@pytest.fixture()
def lev(doc, dados):
    lev, _ = importar(str(dados / AMOSTRA), doc)
    return lev


def _v(lev, chave, tipo="v"):
    return (lev.Name, chave, tipo)


# ------------------------------------------------------------------ máquina
def test_maquina_linhas_simples():
    m = MaquinaPolilinha()
    assert m.clique(("L", "1")) == "inicio"
    assert m.clique(("L", "2")) == "vertice"
    assert m.concluir() == [("L", "1", "v"), ("L", "2", "v")]
    assert m.cadeia == [] and not m.armado()


def test_maquina_arco_one_shot():
    m = MaquinaPolilinha()
    m.clique(("L", "1"))
    m.clique(("L", "2"))
    assert m.alternar_arco() is True and m.armado()
    assert m.clique(("L", "10")) == "passagem" and m.pendente()
    assert m.clique(("L", "11")) == "arco" and m.estado == m.NORMAL
    vertices = m.concluir()
    assert vertices == [("L", "1", "v"), ("L", "2", "v"),
                        ("L", "10", "m"), ("L", "11", "v")]


def test_maquina_armado_antes_do_inicio():
    """A antes do primeiro clique: o clique é o início do arco (sem
    rejeições que prendam o utilizador)."""
    m = MaquinaPolilinha()
    m.alternar_arco()
    assert m.clique(("L", "1")) == "inicio" and m.armado()
    assert m.clique(("L", "2")) == "passagem"
    assert m.clique(("L", "3")) == "arco"
    assert m.concluir() == [("L", "1", "v"), ("L", "2", "m"),
                            ("L", "3", "v")]


def test_maquina_arme_desarme_e_pendente():
    m = MaquinaPolilinha()
    m.alternar_arco()
    assert m.alternar_arco() is True and not m.armado()   # desarma
    m.clique(("L", "1"))
    m.alternar_arco()
    m.clique(("L", "2"))                                   # passagem
    assert m.alternar_arco() is False and m.pendente()     # ignora em curso
    assert "arco" in m.aviso


def test_maquina_backspace_nas_tres_situacoes():
    m = MaquinaPolilinha()
    assert m.desfazer() is None                            # cadeia vazia
    m.alternar_arco()
    assert m.desfazer() == "desarma" and not m.armado()
    m.clique(("L", "1"))
    m.clique(("L", "2"))
    m.alternar_arco()
    m.clique(("L", "3"))                                   # passagem
    assert m.desfazer() == "cancela_arco"
    assert m.cadeia == [("L", "1", "v"), ("L", "2", "v")]
    assert m.estado == m.NORMAL
    assert m.desfazer() == "desfaz"
    assert m.cadeia == [("L", "1", "v")]


def test_maquina_clique_no_primeiro_fecha():
    m = MaquinaPolilinha()
    m.clique(("L", "1"))
    assert m.clique(("L", "1")) == "vertice"               # <3: não fecha
    m.clique(("L", "2"))
    m.clique(("L", "3"))
    assert m.clique(("L", "1")) == "fechada"
    assert m.concluir(fechada=True) is not None


def test_maquina_concluir_valida():
    m = MaquinaPolilinha()
    assert m.concluir() is None and "insuficientes" in m.aviso
    m.clique(("L", "1"))
    m.concluir()                                            # 1 vértice
    assert m.concluir(fechada=True) is None                 # fechar <3
    m.alternar_arco()
    m.clique(("L", "2"))                                    # passagem
    assert m.concluir() is None and "incompleto" in m.aviso
    m.clique(("L", "3"))
    assert len(m.concluir()) == 3


# --------------------------------------------------------------- geometria
def test_polilinha_de_linhas(doc, lev):
    obj = criar_polilinha(doc, [_v(lev, "1"), _v(lev, "2"), _v(lev, "3")])
    doc.recompute()
    assert len(obj.Shape.Edges) == 2
    assert all(e.Curve.TypeId == "Part::GeomLine" for e in obj.Shape.Edges)
    assert "linhas=2" in obj.Estatisticas and "arcos=0" in obj.Estatisticas
    assert obj.Label == "PL1"


def test_polilinha_com_arco(doc, lev):
    # 1 (0,0) → passagem 16 (27.451, 6.774) → 2 (0.35, 2.5): não colineares
    obj = criar_polilinha(
        doc, [_v(lev, "1"), _v(lev, "16", "m"), _v(lev, "2")])
    doc.recompute()
    assert len(obj.Shape.Edges) == 1
    assert hasattr(obj.Shape.Edges[0].Curve, "Radius")      # é um arco
    assert "arcos=1" in obj.Estatisticas
    assert obj.Shape.Edges[0].Length > 0


def test_polilinha_fechada_adiciona_fecho_recto(doc, lev):
    obj = criar_polilinha(doc, [_v(lev, "1"), _v(lev, "2"), _v(lev, "3")],
                          fechada=True)
    doc.recompute()
    assert obj.Fechada is True and len(obj.Shape.Edges) == 3


def test_arco_colinear_degrada_para_linhas(doc, lev):
    modelo = dict(lev.Model)
    for chave, (e, n) in {"900": (0.0, 0.0), "901": (5.0, 5.0),
                          "902": (10.0, 10.0)}.items():
        modelo[chave] = {"Numero": chave, "Codigo": "TST",
                         "E": e, "N": n, "Z": 100.0}
    lev.Model = modelo
    doc.recompute()
    obj = criar_polilinha(
        doc, [_v(lev, "900"), _v(lev, "901", "m"), _v(lev, "902")])
    doc.recompute()
    assert len(obj.Shape.Edges) == 2
    assert "degradados=1" in obj.Estatisticas


def test_ponto_perdido_e_meio_orfao_degradam(doc, lev):
    obj = criar_polilinha(
        doc, [_v(lev, "1"), _v(lev, "99"), _v(lev, "2")])   # 99 não existe
    doc.recompute()
    assert len(obj.Shape.Edges) == 1 and "perdidos=1" in obj.Estatisticas

    obj2 = criar_polilinha(
        doc, [_v(lev, "1"), _v(lev, "2"), _v(lev, "3", "m")])  # m no fim
    doc.recompute()
    assert len(obj2.Shape.Edges) == 2 and "degradados=1" in obj2.Estatisticas


# ------------------------------------------------------------------ árvore
def test_pasta_polylines_na_arvore(doc, lev):
    pasta = grupo_polilinhas_do_levantamento(lev)
    assert pasta is None                          # nada sem polilinhas
    obj = criar_polilinha(doc, [_v(lev, "1"), _v(lev, "2")])
    pasta = grupo_polilinhas_do_levantamento(lev)
    assert pasta is not None and pasta.Label == "Polylines"
    assert lev.GrupoPolilinhas == pasta.Name
    assert [o.Name for o in pasta.Group] == [obj.Name]

    obj2 = criar_polilinha(doc, [_v(lev, "2"), _v(lev, "3")])
    assert [o.Name for o in pasta.Group] == [obj.Name, obj2.Name]

    doc.removeObject(obj.Name)                    # FreeCAD quebra o link
    assert [o.Name for o in pasta.Group] == [obj2.Name]
    assert obj2.Label == "PL2"


def test_duas_pastas_independentes(doc, dados, lev):
    lev2, _ = importar(str(dados / "levantamento_ptpt.csv"), doc)
    doc.recompute()
    criar_polilinha(doc, [_v(lev, "1"), _v(lev, "2")])
    criar_polilinha(doc, [_v(lev2, "1"), _v(lev2, "2")])
    p1 = grupo_polilinhas_do_levantamento(lev)
    p2 = grupo_polilinhas_do_levantamento(lev2)
    assert p1 is not None and p2 is not None and p1.Name != p2.Name
    assert len(p1.Group) == 1 and len(p2.Group) == 1


def test_claim_children_do_levantamento_da_as_duas_pastas(doc, lev):
    from freecad.topografia.gui.vistas import ProxyVPLevantamento
    from freecad.topografia.objetos.ponto import grupo_do_levantamento

    criar_polilinha(doc, [_v(lev, "1"), _v(lev, "2")])
    vp = ProxyVPLevantamento()
    vp.Object = lev
    pastas = vp.claimChildren()                   # convenção: sem argumentos
    assert [o.Name for o in pastas] == [
        grupo_do_levantamento(lev).Name,
        grupo_polilinhas_do_levantamento(lev).Name]


def test_polilinhas_do_levantamento_por_link(doc, lev):
    criar_polilinha(doc, [_v(lev, "1"), _v(lev, "2")])
    criar_polilinha(doc, [_v(lev, "2"), _v(lev, "3")])
    assert len(polilinhas_do_levantamento(lev)) == 2


# ------------------------------------------- parametricidade/persistência
def test_polilinha_segue_a_cota_do_ponto(doc, lev):
    from freecad.topografia.objetos.ponto import pontos_do_levantamento

    obj = criar_polilinha(doc, [_v(lev, "1"), _v(lev, "2"), _v(lev, "3")])
    doc.recompute()
    filho3 = next(o for o in pontos_do_levantamento(lev) if o.Chave == "3")
    filho3.Z = 150.0                              # edição no editor de props
    doc.recompute()
    esperado = 150.0 - lev.Geolocalizacao.Base.z  # geometria LOCAL
    assert obj.Shape.BoundBox.ZMax == pytest.approx(esperado, abs=1e-3)


# ------------------------------------------------------ linha de corte
def test_linha_de_corte_marca_os_seus_pontos(doc, lev):
    from freecad.topografia.objetos.ponto import pontos_do_levantamento

    poli = criar_polilinha(doc, [_v(lev, "1"), _v(lev, "2"), _v(lev, "3")])
    doc.recompute()
    poli.LinhaDeCorte = True                      # editor de propriedades
    for k in ("1", "2", "3"):                     # imediato (onChanged)
        assert lev.Model[k].get("Corte") is True
    assert lev.PontosAlterados is True            # alerta de reconstrução
    doc.recompute()                               # sync dos objectos Ponto
    filhos = {o.Chave: o for o in pontos_do_levantamento(lev)}
    assert all(filhos[k].Corte for k in ("1", "2", "3"))
    assert poli.Estatisticas.endswith("corte")


def test_desligar_desmarca_preservando_partilhados(doc, lev):
    a = criar_polilinha(doc, [_v(lev, "1"), _v(lev, "2"), _v(lev, "3")],
                        linha_de_corte=True)
    criar_polilinha(doc, [_v(lev, "3"), _v(lev, "4")], linha_de_corte=True)
    doc.recompute()
    a.LinhaDeCorte = False
    assert lev.Model["1"].get("Corte") is None    # desmarcados
    assert lev.Model["2"].get("Corte") is None
    assert lev.Model["3"].get("Corte") is True    # partilhado: mantém
    assert lev.Model["4"].get("Corte") is True


def test_apagar_linha_de_corte_desmarca(doc, lev):
    a = criar_polilinha(doc, [_v(lev, "1"), _v(lev, "2")], linha_de_corte=True)
    criar_polilinha(doc, [_v(lev, "2"), _v(lev, "3")], linha_de_corte=True)
    doc.recompute()
    assert ao_apagar(a) == 1                      # só o 1 (o 2 é partilhado)
    assert lev.Model["1"].get("Corte") is None
    assert lev.Model["2"].get("Corte") is True


def test_execute_reconcilia_corte_do_ponto_definidor(doc, lev):
    criar_polilinha(doc, [_v(lev, "1"), _v(lev, "2")], linha_de_corte=True)
    doc.recompute()
    modelo = dict(lev.Model)                      # desmarca manualmente
    modelo["1"] = {k: v for k, v in modelo["1"].items() if k != "Corte"}
    lev.Model = modelo
    doc.recompute()                               # execute da linha repõe
    assert lev.Model["1"].get("Corte") is True


def test_corte_manual_fora_da_linha_intocado(doc, lev):
    from freecad.topografia.objetos.ponto import pontos_do_levantamento

    next(o for o in pontos_do_levantamento(lev)
         if o.Chave == "10").Corte = True         # marcação manual
    poli = criar_polilinha(doc, [_v(lev, "1"), _v(lev, "2")],
                           linha_de_corte=True)
    doc.recompute()
    poli.LinhaDeCorte = False
    doc.recompute()
    assert lev.Model["10"].get("Corte") is True   # intocada pela linha


def test_tin_ignora_corte_com_linha_de_corte(doc, lev):
    from freecad.topografia.objetos.tin import TIN

    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev]
    tin.IgnorarCorte = True
    doc.recompute()
    assert tin.Mesh.CountPoints == 20
    criar_polilinha(doc, [_v(lev, "1"), _v(lev, "2"), _v(lev, "3")],
                    linha_de_corte=True)
    doc.recompute()
    assert tin.Mesh.CountPoints == 17             # 3 pontos de corte fora


def test_migracao_linha_de_corte_e_neutra(doc, lev):
    poli = criar_polilinha(doc, [_v(lev, "1"), _v(lev, "2")],
                           linha_de_corte=True)
    doc.recompute()
    poli.removeProperty("LinhaDeCorte")
    poli.Proxy.onDocumentRestored(poli)
    assert "LinhaDeCorte" in poli.PropertiesList
    assert poli.LinhaDeCorte is False             # migração não reclassifica
    assert lev.Model["1"].get("Corte") is True    # marcas intactas


def test_linha_de_corte_sobrevive_a_save_e_reopen(dados, tmp_path):
    """Documento próprio: saveAs → fecho → reabertura (sem partilhar fixture)."""
    import FreeCAD

    doc = FreeCAD.newDocument("CorteReopen")
    try:
        lev, _ = importar(str(dados / AMOSTRA), doc)
        criar_polilinha(doc, [_v(lev, "1"), _v(lev, "2")],
                        linha_de_corte=True)
        doc.recompute()
        ficheiro = str(tmp_path / "corte.FCStd")
        doc.saveAs(ficheiro)
        FreeCAD.closeDocument(doc.Name)
        doc2 = FreeCAD.openDocument(ficheiro)
        try:
            poli = [o for o in doc2.Objects
                    if getattr(getattr(o, "Proxy", None), "Type", "") ==
                    "Topografia::Polilinha"][0]
            lev2 = [o for o in doc2.Objects
                    if getattr(getattr(o, "Proxy", None), "Type", "") ==
                    "Topografia::Levantamento"][0]
            assert poli.LinhaDeCorte is True
            assert lev2.Model["1"].get("Corte") is True
            assert lev2.Model["2"].get("Corte") is True
        finally:
            FreeCAD.closeDocument(doc2.Name)
    except Exception:
        if "CorteReopen" in FreeCAD.listDocuments():
            FreeCAD.closeDocument("CorteReopen")
        raise


# ------------------------------------------------------------------ painel
def test_painel_polilinhas_headless(qapp, doc, lev):
    """Fluxo do painel sem vista: a captação chega à máquina e grava."""
    from freecad.topografia.gui.painel_polilinhas import PainelPolilinhas

    painel = PainelPolilinhas(doc)
    painel.ao_capturar("1", False)                    # início
    assert painel.maquina.cadeia == [(lev.Name, "1", "v")]
    assert painel.lista.count() == 1

    painel.ao_capturar("2", False)
    painel.atalho("A")                                # arma o arco
    assert painel.botao_arco.isChecked()
    painel.ao_capturar("10", False)                   # passagem
    painel.ao_capturar("11", False)                   # fecha o arco
    assert not painel.botao_arco.isChecked()
    assert painel.maquina.cadeia == [
        (lev.Name, "1", "v"), (lev.Name, "2", "v"),
        (lev.Name, "10", "m"), (lev.Name, "11", "v")]
    assert painel.lista.count() == 4

    painel.concluir(False)
    assert len(polilinhas_do_levantamento(lev)) == 1
    assert painel.maquina.cadeia == []                # reiniciada
    poli = polilinhas_do_levantamento(lev)[0]
    assert "arcos=1" in poli.Estatisticas


def test_painel_polilinhas_backspace_e_fecho(qapp, doc, lev):
    from freecad.topografia.gui.painel_polilinhas import PainelPolilinhas

    painel = PainelPolilinhas(doc)
    for chave in ("1", "2", "3"):
        painel.ao_capturar(chave, False)
    painel.atalho("A")
    painel.ao_capturar("10", False)                   # passagem
    painel.desfazer()                                 # cancela o arco
    assert painel.maquina.cadeia == [(lev.Name, k, "v") for k in ("1", "2", "3")]

    painel.ao_capturar("1", False)                    # clicar no 1º fecha
    assert len(polilinhas_do_levantamento(lev)) == 1
    assert polilinhas_do_levantamento(lev)[0].Fechada is True


def test_sobrevivem_a_save_e_reopen(dados, tmp_path):
    """Documento próprio: saveAs → fecho → reabertura (sem partilhar fixture)."""
    import FreeCAD

    doc = FreeCAD.newDocument("PolReopen")
    try:
        lev, _ = importar(str(dados / AMOSTRA), doc)
        pl = criar_polilinha(
            doc, [_v(lev, "1"), _v(lev, "16", "m"), _v(lev, "2")],
            descricao="teste")
        doc.recompute()
        ficheiro = str(tmp_path / "pol.FCStd")
        doc.saveAs(ficheiro)
        FreeCAD.closeDocument(doc.Name)
        doc2 = FreeCAD.openDocument(ficheiro)
        try:
            pl2 = [o for o in doc2.Objects
                   if getattr(getattr(o, "Proxy", None), "Type", "") ==
                   "Topografia::Polilinha"][0]
            assert len(pl2.Shape.Edges) == 1                    # o arco
            assert hasattr(pl2.Shape.Edges[0].Curve, "Radius")
            assert pl2.Descricao == "teste" and pl2.Vertices[1][2] == "m"
            lev2 = [o for o in doc2.Objects
                    if getattr(getattr(o, "Proxy", None), "Type", "") ==
                    "Topografia::Levantamento"][0]
            pasta = grupo_polilinhas_do_levantamento(lev2)
            assert pasta is not None
            assert pl2.Name in [o.Name for o in pasta.Group]
        finally:
            FreeCAD.closeDocument(doc2.Name)
    except Exception:
        if "PolReopen" in FreeCAD.listDocuments():
            FreeCAD.closeDocument("PolReopen")
        raise
