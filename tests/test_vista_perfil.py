# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes da VistaPerfil (R8): a folha deitada no plano XY cuja grelha
é filhos Draft (Lines/Texts) sincronizados de forma idempotente."""
from __future__ import annotations

import FreeCAD as App
import pytest

from freecad.topografia.objetos.levantamento import importar
from freecad.topografia.objetos.perfil import criar_perfil
from freecad.topografia.objetos.polilinha import criar_polilinha
from freecad.topografia.objetos.tin import TIN
from freecad.topografia.objetos.vista_perfil import (
    criar_vista,
    formato_estacao,
    geometria_folha,
    limpar,
)

# chaves do Model = ordem de importação (pontos EIX do ptpt_v2)
EIXO = ["1", "8", "15", "22", "29", "36", "43", "50", "57", "64", "71"]


# ------------------------------------------------------------ funções puras
def _amostra_plana(z_inicial=100.0, comprimento=100.0, passo=10.0):
    """Estações 0..comprimento com cota a subir 1 m por 100 m."""
    pontos, s = [], 0.0
    while s < comprimento:
        pontos.append({"estacao": round(s, 6), "x": 0.0, "y": 0.0,
                       "z": z_inicial + s / 100.0})
        s += passo
    pontos.append({"estacao": comprimento, "x": 0.0, "y": 0.0,
                   "z": z_inicial + 1.0})
    return pontos


def test_formato_estacao_quilometrica():
    assert formato_estacao(0.0) == "PK 0+000"
    assert formato_estacao(50.0) == "PK 0+050"
    assert formato_estacao(1234.0) == "PK 1+234"
    assert formato_estacao(50.0, prefixo="") == "0+050"


def test_geometria_folha_metricas_da_folha():
    folha = geometria_folha(_amostra_plana(), escala_h=1.0, exagero=10,
                            i_est=50.0, i_cota=5.0)
    assert folha is not None
    assert folha["k_h"] == pytest.approx(1.0)
    assert folha["largura"] == pytest.approx(100.0)      # 100 m a 1:1
    assert folha["altura"] == pytest.approx(50.0)        # 5 m ×10
    # a 1:10 a folha encolhe 10×
    fina = geometria_folha(_amostra_plana(), escala_h=10.0, exagero=10,
                           i_est=50.0, i_cota=5.0)
    assert fina["largura"] == pytest.approx(10.0)
    assert folha["estacoes"] == [0.0, 50.0, 100.0]
    assert folha["cotas"] == [100.0, 105.0]
    assert folha["dilatado"] is False
    assert len(folha["trajos"]) == 1
    assert folha["trajos"][0][0] == (0.0, 0.0)
    assert folha["trajos"][0][-1] == pytest.approx((100.0, 10.0))


def test_geometria_folha_parte_os_trechos_nas_falhas():
    pontos = _amostra_plana()
    for p in pontos[3:5]:        # falha no meio
        p["z"] = None
    folha = geometria_folha(pontos, i_est=50.0, i_cota=5.0)
    assert len(folha["trajos"]) == 2


def test_geometria_folha_dilata_a_grelha_dense():
    """Acima do limite de linhas os intervalos dobram (assinado)."""
    folha = geometria_folha(_amostra_plana(), i_est=1.0, i_cota=0.1,
                            maximo_linhas=6)
    assert folha["dilatado"] is True
    assert len(folha["estacoes"]) + len(folha["cotas"]) <= 6


def test_geometria_folha_sem_cotas_e_none():
    pontos = [{"estacao": 0.0, "x": 0.0, "y": 0.0, "z": None}]
    assert geometria_folha(pontos) is None


def test_geometria_ultima_celula_parcial():
    """O troço da última estação-mestre ao fim do perfil também é célula."""
    pontos = _amostra_plana(comprimento=70.0)
    folha = geometria_folha(pontos, i_est=50.0, i_cota=5.0)
    assert [c["estacao0"] for c in folha["celulas"]] == [0.0, 50.0]
    assert folha["celulas"][-1]["comprimento"] == pytest.approx(20.0)


def test_geometria_celula_com_falha_mostra_travessao():
    """O intervalo SEM dados válidos fica declive=None → «—» na banda;
    um intervalo parcialmente válido mostra a média do que há."""
    pontos = _amostra_plana()
    for p in pontos[0:6]:                            # falha total em 0-50
        p["z"] = None
    folha = geometria_folha(pontos, i_est=50.0, i_cota=5.0)
    with_falha = [c for c in folha["celulas"] if c["declive"] is None]
    assert with_falha and with_falha[0]["estacao0"] == 0.0
    assert with_falha[0]["razao"] is None
    assert all(c["declive"] is not None              # 50-100 tem dados
               for c in folha["celulas"] if c["estacao0"] == 50.0)


# --------------------------------------------------------------- objecto
@pytest.fixture()
def cena(doc, dados):
    lev, _ = importar(str(dados / "levantamento_ptpt_v2.csv"), doc)
    tin = doc.addObject("Mesh::FeaturePython", "TIN")
    TIN(tin)
    tin.Levantamentos = [lev]
    polilinha = criar_polilinha(
        doc, [(lev.Name, c, "v") for c in EIXO], descricao="eixo")
    perfil = criar_perfil(doc, polilinha, tin, intervalo=10.0)
    doc.recompute()
    return perfil


def _filhos(vista):
    return list(vista.Group or [])


def _por_chave(vista):
    return {f.Label: f for f in _filhos(vista)}


def test_vista_gera_filhos_lines_e_texts(doc, cena):
    vista = criar_vista(doc, cena)
    doc.recompute()
    por_chave = _por_chave(vista)
    assert len(por_chave) >= 60                       # grelha completa
    # moldura e grelha como Draft Lines (Wire de 2 pontos)
    for chave in ("moldura_baixo", "moldura_topo", "banda_h0"):
        assert chave in por_chave
        assert len(por_chave[chave].Points) == 2
    assert any(k.startswith("grelha_v_") for k in por_chave)
    assert any(k.startswith("terreno_") for k in por_chave)
    # rótulos como Draft Texts
    assert por_chave["estacao_PK 0+000"].Text == ["PK 0+000"]
    assert any(k.startswith("banda_declive_") for k in por_chave)
    assert "titulo_projecto" in por_chave
    assert "folha" in vista.Resumo and "filhos" in vista.Resumo


def test_vista_filhos_ancorados_na_posicao(doc, cena):
    vista = criar_vista(doc, cena, posicao=(10.0, -20.0, 0.0))
    doc.recompute()
    moldura = _por_chave(vista)["moldura_baixo"]
    inicio = moldura.Points[0]
    assert (inicio.x, inicio.y, inicio.z) == (10.0, -20.0, 0.0)
    # largura = comprimento do perfil a 1:1000 (mm por metro)
    assert moldura.Points[1].x == pytest.approx(
        10.0 + cena.Pontos[-1]["estacao"])
    # texto da 1.ª estação ancorado no plano (z = Posicao.z)
    estacao = _por_chave(vista)["estacao_PK 0+000"]
    assert estacao.Placement.Base.z == pytest.approx(0.0)


def test_vista_idempotente_sem_duplicados(doc, cena):
    vista = criar_vista(doc, cena)
    doc.recompute()
    n_antes = len(_filhos(vista))
    doc.recompute()                                   # mesmo resultado
    assert len(_filhos(vista)) == n_antes
    perfil = cena
    perfil.Intervalo = 20.0                           # outra amostragem
    doc.recompute()
    chaves = [f.Label for f in _filhos(vista)]
    assert len(chaves) == len(set(chaves))            # nunca duplica


def test_vista_parametrica_reamostra_os_filhos(doc, cena):
    vista = criar_vista(doc, cena)
    doc.recompute()
    finos = len(_filhos(vista))
    cena.Intervalo = 40.0
    doc.recompute()
    assert len(_filhos(vista)) < finos                # menos traços de terreno


def test_rotulos_declive_respeitam_o_minimo(doc, cena):
    vista = criar_vista(doc, cena)                    # segmentos de 10 m
    doc.recompute()
    assert not any(f.Label.startswith("declive_")     # 10 m < mínimo 20 m
                   for f in _filhos(vista))
    vista.ComprimentoMinimoRotulo = 10.0
    doc.recompute()
    declives = [f for f in _filhos(vista) if f.Label.startswith("declive_")]
    assert declives and all("%" in t.Text[0] for t in declives)


def test_notaveis_com_lider(doc, cena):
    vista = criar_vista(doc, cena)
    doc.recompute()
    por_chave = _por_chave(vista)
    lideres = [k for k in por_chave if k.startswith("lider_")]
    notaveis = [k for k in por_chave if k.startswith("notavel_")]
    assert len(lideres) >= 2 and len(lideres) == len(notaveis)
    primeiro = notaveis[0]
    assert por_chave[primeiro].Text == [f"{cena.Pontos[0]['z']:.2f}"]


def test_sem_perfil_remove_filhos(doc, cena):
    vista = criar_vista(doc, cena)
    doc.recompute()
    assert _filhos(vista)
    doc.removeObject(cena.Name)
    doc.recompute()
    assert _filhos(vista) == []
    assert vista.Resumo == "sem perfil"


def test_limpar_apaga_os_filhos_do_documento(doc, cena):
    vista = criar_vista(doc, cena)
    doc.recompute()
    nomes = [f.Name for f in _filhos(vista)]
    limpar(vista)
    assert _filhos(vista) == []
    assert all(doc.getObject(n) is None for n in nomes)


def test_migracao_grupo_antigo_sai(doc, cena):
    """Documentos ≤ v0.3.0 tinham as etiquetas num grupo à parte."""
    vista = criar_vista(doc, cena)
    doc.recompute()
    import Draft

    grupo = doc.addObject("App::DocumentObjectGroup",
                          f"Etiquetas_{vista.Name}")
    texto = Draft.make_text("velho", App.Vector(0, 0, 0))
    nome_texto = texto.Name                       # antes de ser apagado
    grupo.addObject(texto)
    doc.recompute()
    assert doc.getObject(f"Etiquetas_{vista.Name}") is None
    assert doc.getObject(nome_texto) is None


def test_migracao_reacrescenta_propriedade_faltante(doc, cena):
    vista = criar_vista(doc, cena)
    doc.recompute()
    filhos = list(vista.Group)
    vista.removeProperty("Group")
    assert "Group" not in vista.PropertiesList
    vista.Proxy.onDocumentRestored(vista)
    assert vista.Group == []          # reposta vazia (o recompute repovoa)
    doc.recompute()
    assert len(vista.Group) == len(filhos)
