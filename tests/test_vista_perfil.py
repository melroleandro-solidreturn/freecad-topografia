# SPDX-License-Identifier: LGPL-2.1-or-later
"""Testes da VistaPerfil (R8): geometria pura da folha, etiquetas
idempotentes e limpeza quando o Perfil desaparece."""
from __future__ import annotations

import pytest

from freecad.topografia.objetos.levantamento import importar
from freecad.topografia.objetos.perfil import criar_perfil
from freecad.topografia.objetos.polilinha import criar_polilinha
from freecad.topografia.objetos.tin import TIN
from freecad.topografia.objetos.vista_perfil import (
    criar_vista,
    formato_estacao,
    geometria_folha,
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
    folha = geometria_folha(_amostra_plana(), escala_h=1000.0, exagero=10,
                            i_est=50.0, i_cota=5.0)
    assert folha is not None
    assert folha["largura"] == pytest.approx(100.0)      # 100 m a 1:1000
    assert folha["altura"] == pytest.approx(50.0)        # 5 m ×10 a 1:1000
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


def test_vista_gera_folha_com_moldura_e_etiquetas(doc, cena):
    perfil = cena
    vista = criar_vista(doc, perfil)
    doc.recompute()
    assert not vista.Shape.isNull()
    bb = vista.Shape.BoundBox
    comprimento = perfil.Pontos[-1]["estacao"]
    assert bb.XLength == pytest.approx(comprimento, abs=1e-6)  # 1:1000 mm
    grupo = doc.getObject(f"Etiquetas_{vista.Name}")
    assert grupo is not None and len(grupo.Group) >= 2
    textos = {t.Label for t in grupo.Group}
    assert "estacao_PK 0+000" in textos
    assert any(label.startswith("cota_") for label in textos)

    # idempotente: recomputar não duplica (o nº pode mudar — declives
    # dependem do intervalo de amostragem face ao mínimo de rótulo)
    perfil.Intervalo = 20.0
    doc.recompute()
    grupo = doc.getObject(f"Etiquetas_{vista.Name}")
    etiquetas = [t.Label for t in grupo.Group]
    assert len(etiquetas) == len(set(etiquetas))


def test_vista_escala_muda_a_largura(doc, cena):
    perfil = cena
    vista = criar_vista(doc, perfil, escala=2000.0)
    doc.recompute()
    comprimento_mm_1por2000 = perfil.Pontos[-1]["estacao"] / 2.0
    assert vista.Shape.BoundBox.XLength == pytest.approx(
        comprimento_mm_1por2000, abs=1e-6)


def test_vista_sem_perfil_limpa_etiquetas(doc, cena):
    perfil = cena
    vista = criar_vista(doc, perfil)
    doc.recompute()
    grupo = doc.getObject(f"Etiquetas_{vista.Name}")
    assert len(grupo.Group) >= 2

    doc.removeObject(perfil.Name)          # o perfil desaparece
    doc.recompute()
    assert vista.Shape.isNull()
    assert vista.Resumo == "sem perfil"
    grupo = doc.getObject(f"Etiquetas_{vista.Name}")
    assert grupo is None or len(grupo.Group) == 0


def test_bandas_e_celulas_rotuladas(doc, cena):
    perfil = cena
    vista = criar_vista(doc, perfil)
    doc.recompute()
    grupo = doc.getObject(f"Etiquetas_{vista.Name}")
    textos = {t.Label: t.Text[0] for t in grupo.Group}
    for chave in ("banda_cab_cota", "banda_cab_dist", "banda_cab_declive"):
        assert chave in textos                       # cabeçalhos de fila
    assert "banda_cota_PK 0+000" in textos           # cota na 1.ª estação
    assert textos["banda_cota_PK 0+000"] == f"{perfil.Pontos[0]['z']:.2f}"
    assert "banda_dist_PK 0+000" in textos           # distâncias por célula
    assert textos["banda_dist_PK 0+000"] == "50 m"
    declive = textos.get("banda_declive_PK 0+000", "")
    assert "%" in declive                            # célula válida com i%
    assert "bandas 3" in vista.Resumo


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


def test_escala_grafica_e_tira_de_titulo(doc, cena):
    perfil = cena
    vista = criar_vista(doc, perfil)
    doc.recompute()
    grupo = doc.getObject(f"Etiquetas_{vista.Name}")
    textos = {t.Label: t.Text[0] for t in grupo.Group}
    assert "escala_0" in textos and "escala_fim" in textos
    assert textos["escala_0"] == "0"
    for chave in ("titulo_projecto", "titulo_alinhamento", "titulo_data",
                  "titulo_escala", "titulo_legenda"):
        assert chave in textos
    assert textos["titulo_escala"] == "1:1000 (×10)"
    assert "escala_hv" in textos


def test_posicao_aplicada_na_criacao(doc, cena):
    vista = criar_vista(doc, cena, posicao=(10.0, -20.0, 5.0))
    doc.recompute()
    assert (vista.Posicao.x, vista.Posicao.y, vista.Posicao.z) == (
        10.0, -20.0, 5.0)
    bb = vista.Shape.BoundBox
    assert bb.XMin == pytest.approx(10.0)            # folha ancorada lá
    assert bb.YMin == pytest.approx(-20.0)


def test_migracao_reacrescenta_propriedade_faltante(doc, cena):
    vista = criar_vista(doc, cena)
    doc.recompute()
    vista.removeProperty("ComprimentoMinimoRotulo")
    assert "ComprimentoMinimoRotulo" not in vista.PropertiesList
    vista.Proxy.onDocumentRestored(vista)            # caminho da migração
    assert vista.ComprimentoMinimoRotulo == pytest.approx(20.0)


def test_rotulos_notaveis_com_lider(doc, cena):
    perfil = cena                                     # amostragem a 10 m
    vista = criar_vista(doc, perfil)
    doc.recompute()
    grupo = doc.getObject(f"Etiquetas_{vista.Name}")
    textos = {t.Label: t.Text[0] for t in grupo.Group}
    notaveis = {k: v for k, v in textos.items() if k.startswith("notavel_")}
    assert len(notaveis) >= 2                         # início e fim sempre
    assert next(iter(notaveis.values())) == f"{perfil.Pontos[0]['z']:.2f}"


def test_rotulos_declive_respeitam_o_minimo(doc, cena):
    perfil = cena                                     # segmentos de 10 m
    vista = criar_vista(doc, perfil)
    doc.recompute()
    grupo = doc.getObject(f"Etiquetas_{vista.Name}")
    nenhum = not any(t.Label.startswith("declive_") for t in grupo.Group)
    assert nenhum                                     # 10 m < mínimo 20 m

    vista.ComprimentoMinimoRotulo = 10.0
    doc.recompute()
    grupo = doc.getObject(f"Etiquetas_{vista.Name}")
    declives = {t.Label: t for t in grupo.Group
                if t.Label.startswith("declive_")}
    assert declives
    assert all("%" in t.Text[0] for t in declives.values())
