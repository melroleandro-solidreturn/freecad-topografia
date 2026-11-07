# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes dos objectos Ponto: um item de árvore por ponto do levantamento.

Cobre a sincronização dupla Model↔filhos (import CSV, edição no editor de
propriedades, painel Editar pontos, apagar/prioridade, delete na árvore) e
a retrocompatibilidade de ficheiros anteriores aos filhos.
"""
from __future__ import annotations

import pytest

from freecad.topografia.gui.painel_editar_pontos import PainelEditarPontos
from freecad.topografia.objetos.levantamento import (
    apagar_chaves,
    definir_prioridade,
    importar,
)
from freecad.topografia.objetos.ponto import (
    grupo_do_levantamento,
    pontos_do_levantamento,
    remove_do_modelo,
)
from freecad.topografia.objetos.tin import TIN

AMOSTRA = "levantamento_pnezd.csv"


@pytest.fixture()
def lev(doc, dados):
    lev, _ = importar(str(dados / AMOSTRA), doc)
    return lev


def _filho(lev, chave):
    for o in pontos_do_levantamento(lev):
        if o.Chave == chave:
            return o
    return None


# ------------------------------------------------------------------ import
def test_import_cria_um_objecto_por_ponto(doc, lev):
    filhos = pontos_do_levantamento(lev)
    assert len(filhos) == len(lev.Model) == 20
    assert lev.Points.CountPoints == 20  # kernel intacto (dados, não display)
    for chave, p in lev.Model.items():
        filho = _filho(lev, chave)
        assert filho is not None, f"sem filho para a chave {chave}"
        assert filho.Numero == p["Numero"]
        assert filho.Codigo == p["Codigo"]
        assert float(filho.E) == pytest.approx(p["E"], abs=1e-6)
        assert float(filho.N) == pytest.approx(p["N"], abs=1e-6)
        assert float(filho.Z) == pytest.approx(p["Z"], abs=1e-6)
        esperado = (f"{p['Codigo']}_{p['Numero']}"
                    if p["Codigo"] else p["Numero"])
        assert filho.Label == esperado             # tipo visível na árvore
        assert filho.Levantamento.Name == lev.Name


def test_filhos_renderizam_em_coordenadas_locais(lev):
    filho = _filho(lev, "1")
    origem = lev.Geolocalizacao.Base
    p = lev.Model["1"]
    vertice = filho.Shape.Vertexes[0].Point
    assert vertice.x == pytest.approx(p["E"] - origem.x, abs=1e-4)
    assert vertice.y == pytest.approx(p["N"] - origem.y, abs=1e-4)
    assert vertice.z == pytest.approx(p["Z"] - origem.z, abs=1e-4)


def test_recompute_repetido_e_idempotente(doc, lev):
    for _ in range(3):
        doc.recompute()
    assert len(pontos_do_levantamento(lev)) == len(lev.Model)


# ------------------------------------------- edição no editor de propriedades
def test_editar_filho_actualiza_model_kernel_e_tin(doc, lev):
    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev]
    doc.recompute()
    zmax_antes = max(v[2] for v in tin.ModeloTIN["vertices"])

    filho = _filho(lev, "20")                 # ponto de cota máxima (ARVORE)
    filho.Z = float(filho.Z) + 10.0          # edição no editor de propriedades
    assert lev.Model["20"]["Z"] == pytest.approx(112.864, abs=1e-6)  # write-back
    assert lev.Points.CountPoints == 20      # kernel regenerado

    doc.recompute()
    zmax_depois = max(v[2] for v in tin.ModeloTIN["vertices"])
    assert zmax_depois == pytest.approx(zmax_antes + 10.0, abs=1e-3)


def test_editar_numero_e_codigo_do_filho(doc, lev):
    filho = _filho(lev, "1")
    filho.Numero = "101"
    assert lev.Model["1"]["Numero"] == "101"
    assert filho.Label == "EIXO_101"          # o item da árvore segue o número

    filho.Codigo = "berma_nova"              # maiúsculas, como no painel/CSV
    assert lev.Model["1"]["Codigo"] == "BERMA_NOVA"
    assert filho.Label == "BERMA_NOVA_101"


# ------------------------------------------------------------ nome interno
def test_nome_interno_codigo_underscore_numero(doc, lev):
    assert doc.getObject("EIXO_1") is not None
    assert doc.getObject("BERMA_ESQ_10") is not None
    assert doc.getObject("ARVORE_001_20") is not None
    filho = _filho(lev, "1")
    assert filho.Name == "EIXO_1" and filho.Label == "EIXO_1"


def test_editar_codigo_actualiza_label_nunca_o_name(lev):
    filho = _filho(lev, "1")
    filho.Codigo = "xpto"
    assert lev.Model["1"]["Codigo"] == "XPTO"
    assert filho.Label == "XPTO_1"
    assert filho.Name == "EIXO_1"             # Internal Name é imutável


def test_nome_duplicado_uniquificado(doc, lev):
    modelo = dict(lev.Model)
    modelo["99"] = {"Numero": "1", "Codigo": "EIXO",
                    "E": 2.0, "N": 2.0, "Z": 102.0}
    lev.Model = modelo
    doc.recompute()
    original, novo = _filho(lev, "1"), _filho(lev, "99")
    assert original.Name == "EIXO_1"
    # colisão: o FreeCAD uniquifica renumerando o sufixo (EIXO_001) — no
    # Name e também no Label (labels duplicados são desligados por omissão)
    assert novo.Name != "EIXO_1" and novo.Name.startswith("EIXO")
    assert novo.Label.startswith("EIXO")


def test_sem_codigo_nome_com_prefixo_ponto(doc, lev):
    modelo = dict(lev.Model)
    modelo["98"] = {"Numero": "900", "Codigo": "",
                    "E": 3.0, "N": 3.0, "Z": 103.0}
    lev.Model = modelo
    doc.recompute()
    filho = _filho(lev, "98")
    assert filho.Name == "Ponto900"           # número começa por dígito
    assert filho.Label == "900"


def test_prioridade_do_filho_entra_e_sai_do_model(lev):
    filho = _filho(lev, "2")
    assert "Prioridade" not in lev.Model["2"]   # forma do dict preservada
    filho.Prioridade = 7
    assert lev.Model["2"]["Prioridade"] == 7
    filho.Prioridade = 0
    assert "Prioridade" not in lev.Model["2"]


# ------------------------------------------------- painel Editar pontos (G3)
def test_painel_adicionar_cria_filho(qapp, doc, lev):
    painel = PainelEditarPontos(lev)
    painel.adicionar_linha()
    i = painel.tabela.rowCount() - 1
    valores = ["900", "EIXO", "5.0", "6.0", "101.0"]
    for coluna, texto in enumerate(valores):
        from PySide import QtWidgets

        painel.tabela.setItem(i, coluna, QtWidgets.QTableWidgetItem(texto))
    assert painel.gravar() is True

    assert len(lev.Model) == 21
    filho = _filho(lev, "21")                # chave nova = max + 1
    assert filho is not None and filho.Numero == "900"
    assert float(filho.Z) == pytest.approx(101.0, abs=1e-6)


def test_painel_editar_e_apagar_sincroniza_filhos(qapp, doc, lev):
    painel = PainelEditarPontos(lev)
    painel.campo_filtro.setText("12")
    painel.tabela.item(0, 1).setText("EIXO")
    assert painel.gravar() is True
    filho = _filho(lev, "12")
    assert filho is not None and filho.Codigo == "EIXO"

    painel2 = PainelEditarPontos(lev)
    painel2.tabela.selectRow(0)              # ponto 1
    painel2.apagar_seleccionados()
    assert painel2.gravar() is True
    assert "1" not in lev.Model
    assert _filho(lev, "1") is None          # filho removido com a entrada


# ------------------------------------------------------ apagar/prioridade R7
def test_apagar_chaves_remove_filhos(doc, lev):
    assert apagar_chaves(lev, ["1", "2"]) == 2
    doc.recompute()
    assert len(lev.Model) == 18
    assert len(pontos_do_levantamento(lev)) == 18
    assert _filho(lev, "1") is None and _filho(lev, "2") is None


def test_definir_prioridade_actualiza_filho(doc, lev):
    assert definir_prioridade(lev, ["3"], 5) == 1
    doc.recompute()
    filho = _filho(lev, "3")
    assert filho is not None and filho.Prioridade == 5
    assert lev.Model["3"]["Prioridade"] == 5


# ----------------------------------------------------- delete na árvore (Del)
def test_delete_do_ponto_remove_entrada_do_model(doc, lev):
    assert remove_do_modelo(_filho(lev, "1")) is True
    assert "1" not in lev.Model
    assert lev.Points.CountPoints == 19
    doc.recompute()                          # o objecto órfão sai no sync
    assert _filho(lev, "1") is None


# --------------------------------------------------------- pasta "Points"
def test_pasta_points_agrupa_os_pontos(doc, lev):
    pasta = grupo_do_levantamento(lev)
    assert pasta is not None
    assert pasta.Label == "Points"
    assert getattr(getattr(pasta, "Proxy", None), "Type", "") == "Topografia::GrupoPontos"
    assert lev.GrupoPontos == pasta.Name            # nome guardado no lev
    filhos = pontos_do_levantamento(lev)
    assert [o.Name for o in pasta.Group] == [o.Name for o in filhos]
    assert len(pasta.Group) == 20

    # regressão GUI: o FreeCAD chama claimChildren SEM argumentos
    from freecad.topografia.gui.vistas import ProxyVPGrupoPontos

    vp = ProxyVPGrupoPontos()
    vp.Object = pasta
    assert [o.Name for o in vp.claimChildren()] == [o.Name for o in filhos]


def test_pasta_actualiza_membresia(doc, lev):
    pasta = grupo_do_levantamento(lev)
    apagar_chaves(lev, ["1"])                       # 20 → 19
    doc.recompute()
    assert len(pasta.Group) == 19

    modelo = dict(lev.Model)                        # 19 → 20 (manual)
    modelo["99"] = {"Numero": "999", "Codigo": "EIXO",
                    "E": 1.0, "N": 1.0, "Z": 101.0}
    lev.Model = modelo
    doc.recompute()
    assert len(pasta.Group) == 20
    assert any(o.Chave == "99" for o in pasta.Group)


def test_duas_pastas_independentes(doc, dados, lev):
    lev2, _ = importar(str(dados / "levantamento_ptpt.csv"), doc)
    doc.recompute()
    p1, p2 = grupo_do_levantamento(lev), grupo_do_levantamento(lev2)
    assert p1 is not None and p2 is not None and p1.Name != p2.Name
    nomes1 = {o.Name for o in p1.Group}
    nomes2 = {o.Name for o in p2.Group}
    assert not (nomes1 & nomes2)                    # membros disjuntos
    assert lev2.GrupoPontos == p2.Name


def test_sem_pasta_o_claim_cai_nos_pontos(doc, lev):
    """Apagar a pasta não é destrutivo: os pontos ficam e passam a ser
    reclamados directamente pelo Levantamento até o sync recriar a pasta."""
    from freecad.topografia.gui.vistas import ProxyVPLevantamento

    vp = ProxyVPLevantamento()
    vp.Object = lev  # na GUI é carimbado na atribuição/no attach
    pasta = grupo_do_levantamento(lev)
    assert [o.Name for o in vp.claimChildren()] == [pasta.Name]

    doc.removeObject(pasta.Name)
    assert [o.Name for o in vp.claimChildren()] == [
        o.Name for o in pontos_do_levantamento(lev)]
    assert len(lev.Model) == 20                     # dados intactos

    lev.touch()                                     # sync recria a pasta
    doc.recompute()
    pasta = grupo_do_levantamento(lev)
    assert pasta is not None and len(pasta.Group) == 20


# ------------------------------------------------------------------ corte
def test_corte_bool_por_ponto(lev):
    filho = _filho(lev, "1")
    assert filho.Corte is False
    assert "Corte" not in lev.Model["1"]            # forma do dict preservada
    filho.Corte = True
    assert lev.Model["1"]["Corte"] is True
    filho.Corte = False
    assert "Corte" not in lev.Model["1"]


def test_corte_propaga_do_model(doc, lev):
    modelo = dict(lev.Model)
    modelo["2"] = dict(modelo["2"])
    modelo["2"]["Corte"] = True
    lev.Model = modelo
    doc.recompute()
    assert _filho(lev, "2").Corte is True


# ------------------------------------------------- alerta de reconstrução
def test_pontos_alterados_marca_edicoes(doc, lev):
    assert lev.PontosAlterados is False             # importação não conta

    _filho(lev, "1").Codigo = "XPTO"                # edição de propriedade
    assert lev.PontosAlterados is True
    _filho(lev, "2").Corte = True
    assert lev.PontosAlterados is True

    definir_prioridade(lev, ["3"], 5)               # painel/R7
    apagar_chaves(lev, ["4"])
    assert lev.PontosAlterados is True

    doc.recompute()
    assert lev.PontosAlterados is True              # sem TIN ninguém limpa


def test_tin_limpa_pontos_alterados_ao_reconstruir(doc, lev):
    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev]
    doc.recompute()
    assert lev.PontosAlterados is False

    _filho(lev, "1").Z = 105.0                      # superfície existe → alerta
    assert lev.Model["1"]["Z"] == pytest.approx(105.0, abs=1e-6)
    assert lev.PontosAlterados is True

    doc.recompute()                                 # TIN reconstrói e limpa
    assert lev.PontosAlterados is False


def test_superficies_do_levantamento_encontra_tin(doc, lev):
    from freecad.topografia.objetos.levantamento import (
        superficies_do_levantamento,
    )

    assert superficies_do_levantamento(lev) == []
    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev]
    assert [o.Name for o in superficies_do_levantamento(lev)] == [tin.Name]


# ------------------------------------- superfície sem pontos de corte
def _cria_tin(doc, lev):
    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev]
    doc.recompute()
    return tin


def test_tin_ignora_pontos_de_corte(doc, lev):
    _filho(lev, "1").Corte = True
    _filho(lev, "2").Corte = True
    tin = _cria_tin(doc, lev)
    assert tin.Mesh.CountPoints == 20           # por defeito, com todos
    assert "corte_ignorados" not in tin.Estatisticas

    tin.IgnorarCorte = True                     # paramétrico
    doc.recompute()
    assert tin.Mesh.CountPoints == 18
    assert len(tin.ModeloTIN["vertices"]) == 18
    assert "corte_ignorados=2" in tin.Estatisticas

    tin.IgnorarCorte = False
    doc.recompute()
    assert tin.Mesh.CountPoints == 20


def test_recalcula_ignorando_corte_acao(doc, lev):
    from freecad.topografia.objetos.tin import recalcula_ignorando_corte

    _filho(lev, "10").Corte = True
    tin = _cria_tin(doc, lev)
    _filho(lev, "11").Corte = True              # definidos antes e depois
    assert recalcula_ignorando_corte(tin) == 2  # a "acção" do menu/toolbar
    assert tin.IgnorarCorte is True
    assert tin.Mesh.CountPoints == 18
    assert lev.PontosAlterados is False         # reconstruiu → alerta limpo
    assert recalcula_ignorando_corte(tin, ignorar=False) == 2
    assert tin.Mesh.CountPoints == 20


def test_todos_de_corte_gera_malha_vazia(doc, lev):
    for o in pontos_do_levantamento(lev):
        o.Corte = True
    tin = _cria_tin(doc, lev)
    tin.IgnorarCorte = True
    doc.recompute()
    assert tin.Mesh.CountPoints == 0
    assert "sem pontos" in tin.Estatisticas
    assert "20 de corte ignorados" in tin.Estatisticas


def test_polilinha_de_codigo_sem_corte(lev):
    from freecad.topografia.objetos.levantamento import polilinha_de_codigo

    _filho(lev, "1").Corte = True               # ponto 1 é EIXO
    assert len(polilinha_de_codigo(lev, "EIXO")) == 9
    assert len(polilinha_de_codigo(lev, "EIXO", sem_corte=True)) == 8


def test_prioridades_alinhadas_com_filtro_de_corte(doc, lev):
    """Pontos e prioridades são filtrados no mesmo ciclo — um desalinhamento
    aqui faria o motor de triangulação rebentar com listas de tamanhos
    diferentes."""
    _filho(lev, "1").Prioridade = 7
    _filho(lev, "2").Prioridade = 3
    _filho(lev, "1").Corte = True               # prioridade fora com o ponto
    tin = _cria_tin(doc, lev)
    tin.IgnorarCorte = True
    doc.recompute()
    assert tin.Mesh.CountPoints == 19
    assert "triangulos=" in tin.Estatisticas


def test_migracao_ignorar_corte(doc, lev):
    tin = _cria_tin(doc, lev)
    tin.removeProperty("IgnorarCorte")
    tin.Proxy.onDocumentRestored(tin)
    assert "IgnorarCorte" in tin.PropertiesList


# ------------------------------------------------------ retrocompatibilidade
def test_filhos_recriados_apos_perda(doc, lev):
    for o in pontos_do_levantamento(lev):
        doc.removeObject(o.Name)
    assert pontos_do_levantamento(lev) == []
    lev.touch()  # o levantamento só reexecuta quando algo o toca (p.ex. uma
    doc.recompute()  # escrita no Model); ficheiro antigo sem filhos repõe-nos
    filhos = pontos_do_levantamento(lev)
    assert len(filhos) == len(lev.Model)
    assert filhos[0].Numero == lev.Model[filhos[0].Chave]["Numero"]


def test_on_document_restored_recria_filhos(lev):
    for o in pontos_do_levantamento(lev):
        lev.Document.removeObject(o.Name)
    lev.Proxy.onDocumentRestored(lev)
    assert len(pontos_do_levantamento(lev)) == len(lev.Model)


def test_migracao_propriedades_antigas(doc, lev):
    filho = _filho(lev, "1")
    filho.removeProperty("Corte")
    lev.removeProperty("GrupoPontos")
    lev.removeProperty("PontosAlterados")

    filho.Proxy.onDocumentRestored(filho)
    lev.Proxy.onDocumentRestored(lev)

    assert "Corte" in filho.PropertiesList
    assert "GrupoPontos" in lev.PropertiesList
    assert "PontosAlterados" in lev.PropertiesList
    pasta = grupo_do_levantamento(lev)
    assert pasta is not None and lev.GrupoPontos == pasta.Name


# ------------------------------------------------------- persistência FCStd
def test_sobrevivem_a_save_e_reopen(dados, tmp_path):
    """Documento próprio: saveAs → fecho → reabertura (sem partilhar fixture)."""
    import FreeCAD

    doc = FreeCAD.newDocument("PntReopen")
    try:
        lev, _ = importar(str(dados / AMOSTRA), doc)
        ficheiro = str(tmp_path / "pnt.FCStd")
        doc.saveAs(ficheiro)
        FreeCAD.closeDocument(doc.Name)
        doc2 = FreeCAD.openDocument(ficheiro)
        try:
            lev2 = [o for o in doc2.Objects
                    if getattr(getattr(o, "Proxy", None), "Type", "") ==
                    "Topografia::Levantamento"][0]
            filhos = pontos_do_levantamento(lev2)
            assert len(filhos) == len(lev2.Model) == 20
            filho = next(o for o in filhos if o.Chave == "1")
            assert filho.Numero == "1" and filho.Codigo == "EIXO"
            assert float(filho.Z) == pytest.approx(100.0, abs=1e-6)
            assert len(filho.Shape.Vertexes) == 1

            # a edição do filho reaberto continua a escrever no Model
            filho.Codigo = "REABERTO"
            assert lev2.Model["1"]["Codigo"] == "REABERTO"

            # pasta, membresia e Corte sobrevivem ao ciclo
            pasta2 = grupo_do_levantamento(lev2)
            assert pasta2 is not None and len(pasta2.Group) == 20
            assert lev2.GrupoPontos == pasta2.Name
            filho.Corte = True
            assert lev2.Model["1"]["Corte"] is True
        finally:
            FreeCAD.closeDocument(doc2.Name)
    except Exception:
        if "PntReopen" in FreeCAD.listDocuments():
            FreeCAD.closeDocument("PntReopen")
        raise
