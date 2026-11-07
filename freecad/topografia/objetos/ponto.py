# SPDX-License-Identifier: LGPL-2.1-or-later
"""Objecto Ponto: o ponto de levantamento como objecto documento próprio.

Cada entrada do ``Model`` do ``Levantamento`` (a fonte da verdade — ver
``levantamento``) é espelhada num ``Part::FeaturePython`` com as
propriedades editáveis no editor de propriedades (``Numero``, ``Codigo``,
``E``/``N``, ``Z``/cota, ``Prioridade``). O objecto existe para a árvore
(item individual, aninhado sob o Levantamento), para a selecção
bidirecional desenho↔árvore e para a edição directa no Model.

A sincronização é dupla com guarda anti-eco por comparação de valores:
editar uma propriedade do filho escreve na entrada correspondente do
``Model`` (atribuição que dispara a regeneração do kernel e da TIN a
jusante); editar o ``Model`` (import CSV, painel de edição, apagar,
prioridade) regenera os filhos no ``execute`` do Levantamento — o padrão
idempotente das ``EtiquetasPontos``.
"""
from __future__ import annotations

import FreeCAD
import Part

LIMITE_AVISO_DOCUMENTO = 5000  # acima disto o documento pesa (1 objecto/ponto)

_PROPS_ESCRITA = ("Numero", "Codigo", "E", "N", "Z", "Prioridade", "Corte")


class Ponto:
    """Proxy do objecto Part::FeaturePython que espelha uma entrada do Model."""

    def __init__(self, obj):
        self.Type = "Topografia::Ponto"

        obj.addProperty(
            "App::PropertyString", "Numero", "Ponto",
            "Número do ponto no levantamento").Numero = ""

        obj.addProperty(
            "App::PropertyString", "Codigo", "Ponto",
            "Código de descrição (breaklines por código, chaves de descrição)"
        ).Codigo = ""

        obj.addProperty(
            "App::PropertyDistance", "E", "Ponto",
            "Coordenada absoluta Este (E)").E = 0.0

        obj.addProperty(
            "App::PropertyDistance", "N", "Ponto",
            "Coordenada absoluta Norte (N)").N = 0.0

        obj.addProperty(
            "App::PropertyDistance", "Z", "Ponto",
            "Cota absoluta (Z)").Z = 0.0

        obj.addProperty(
            "App::PropertyInteger", "Prioridade", "Ponto",
            "Prioridade 0-9 (>= 5 isenta os triângulos incidentes do "
            "filtro de aresta máxima)"
        ).Prioridade = 0

        obj.addProperty(
            "App::PropertyBool", "Corte", "Ponto",
            "True se o ponto é de corte (terraplenagem: corte/aterro)"
        ).Corte = False

        obj.addProperty(
            "App::PropertyString", "Chave", "Ponto",
            "Chave estável da entrada correspondente do Model"
        ).Chave = ""
        obj.setPropertyStatus("Chave", "ReadOnly")

        obj.addProperty(
            "App::PropertyLink", "Levantamento", "Ponto",
            "Levantamento a que o ponto pertence").Levantamento = None

        obj.Proxy = self

    def onDocumentRestored(self, obj):
        self.Type = "Topografia::Ponto"
        # migração: Corte é posterior aos primeiros filhos; o valor do
        # Model é aplicado de seguida pelo sync do Levantamento
        if "Corte" not in obj.PropertiesList:
            obj.addProperty(
                "App::PropertyBool", "Corte", "Ponto",
                "True se o ponto é de corte (terraplenagem: corte/aterro)"
            ).Corte = False

    def execute(self, obj):
        obj.Shape = _vertice_do_ponto(obj)

    def onChanged(self, obj, prop):
        if prop not in _PROPS_ESCRITA:
            return
        lev = getattr(obj, "Levantamento", None)
        chave = getattr(obj, "Chave", "")
        if lev is None or not chave:
            return  # ainda em criação (dados atribuídos depois da Chave)
        modelo = lev.Model or {}
        p = modelo.get(chave)
        if p is None:
            return  # entrada já removida; a sincronização tratará do filho
        if prop == "Prioridade":
            valor = int(obj.Prioridade)
            novos = dict(p)
            if valor:
                novos["Prioridade"] = valor
            else:
                novos.pop("Prioridade", None)
        elif prop == "Corte":
            novos = dict(p)
            if obj.Corte:
                novos["Corte"] = True
            else:
                novos.pop("Corte", None)
        else:
            # Codigo em maiúsculas, como no importador e no painel de edição
            if prop == "Numero":
                valor = str(obj.Numero)
            elif prop == "Codigo":
                valor = str(obj.Codigo).upper()
            else:
                valor = float(getattr(obj, prop))
            novos = dict(p)
            novos[prop] = valor
        if novos == p:
            return  # eco da sincronização Model→filho: nada mudou
        if prop in ("Numero", "Codigo"):
            # o Label segue a edição (o Internal Name é imutável por
            # natureza — só é definível na criação do objecto)
            _actualiza_label(obj, str(obj.Codigo).upper(), str(obj.Numero))
        modelo_novo = dict(modelo)
        modelo_novo[chave] = novos
        lev.Model = modelo_novo  # dispara a regeneração do kernel/TIN


def _identificador(codigo, numero) -> str:
    """Identificador visível do ponto: ``Codigo_Numero`` (só o número
    quando não há código) — é o Label na árvore (o tipo do ponto identifica-
    se directamente) e a base do Internal Name à criação."""
    codigo = str(codigo or "").strip()
    numero = str(numero or "").strip()
    if codigo and numero:
        return f"{codigo}_{numero}"
    return numero or codigo


def _nome_interno(dados, chave) -> str:
    """Internal Name à criação: o identificador com fallbacks.

    Sem código, o número começa por dígito e leva o prefixo ``Ponto`` (o
    sanitizador do FreeCAD produziria ``_3``); tudo vazio → ``Ponto{chave}``.
    Caracteres inválidos dentro do código são sanitizados pelo próprio
    ``addObject``; colisões são uniquificadas com sufixo numérico (o Label
    e a ``Chave`` preservam a identidade real)."""
    nome = _identificador(dados.get("Codigo"), dados.get("Numero"))
    if not nome:
        nome = f"Ponto{chave}"
    elif nome[0].isdigit():
        nome = f"Ponto{nome}"
    return nome


def _actualiza_label(obj, codigo: str, numero: str):
    desejado = _identificador(codigo, numero)
    if obj.Label != desejado:
        obj.Label = desejado


def _vertice_do_ponto(obj):
    """Vértice LOCAL (absoluto − origem do Levantamento); composto vazio
    sem link (levantamento perdido via consola)."""
    lev = getattr(obj, "Levantamento", None)
    if lev is None:
        return Part.makeCompound([])
    origem = lev.Geolocalizacao.Base
    return Part.Vertex(FreeCAD.Vector(
        float(obj.E) - origem.x,
        float(obj.N) - origem.y,
        float(obj.Z) - origem.z,
    ))


def criar_ponto(doc, levantamento, chave, dados) -> FreeCAD.DocumentObject:
    """Cria o objecto Ponto de uma entrada do Model.

    A ``Chave`` e o link são atribuídos ANTES dos dados: o write-back do
    ``onChanged`` compara com a entrada (já existente) do Model e não ecoa.
    """
    obj = doc.addObject("Part::FeaturePython", _nome_interno(dados, chave))
    Ponto(obj)
    obj.Chave = str(chave)
    obj.Levantamento = levantamento
    obj.Numero = str(dados.get("Numero", chave))
    obj.Codigo = str(dados.get("Codigo", ""))
    obj.E = float(dados.get("E", 0.0))
    obj.N = float(dados.get("N", 0.0))
    obj.Z = float(dados.get("Z", 0.0))
    obj.Prioridade = int(dados.get("Prioridade", 0) or 0)
    obj.Corte = bool(dados.get("Corte", False))
    obj.Label = _identificador(dados.get("Codigo"),
                               dados.get("Numero")) or obj.Name
    # os objectos criados DURANTE o execute do Levantamento não correm o
    # próprio execute nessa passada — o Shape inicial é atribuído aqui
    obj.Shape = _vertice_do_ponto(obj)

    vo = getattr(obj, "ViewObject", None)
    if vo is not None:  # só em GUI
        from ..gui.vistas import ViewProviderPonto

        ViewProviderPonto(vo)
    return obj


def pontos_do_levantamento(lev):
    """Os objectos Ponto filhos de ``lev`` (varredura por tipo e link —
    sem LinkList no Levantamento, que criaria ciclo de dependências)."""
    nome = lev.Name
    saida = []
    for o in lev.Document.Objects:
        if getattr(getattr(o, "Proxy", None), "Type", "") != "Topografia::Ponto":
            continue
        pai = getattr(o, "Levantamento", None)
        if pai is not None and pai.Name == nome:
            saida.append(o)
    return saida


def remove_do_modelo(ponto) -> bool:
    """Remove do ``Model`` a entrada associada ao objecto Ponto.

    É o caminho do delete na árvore (Del sobre o ponto): o
    ``ViewProviderPonto.onDelete`` chama-o antes de o FreeCAD remover o
    objecto — a atribuição do ``Model`` dispara a regeneração do kernel e
    da TIN a jusante.
    """
    lev = getattr(ponto, "Levantamento", None)
    chave = getattr(ponto, "Chave", "")
    if lev is None or not chave or chave not in (lev.Model or {}):
        return False
    from .levantamento import apagar_chaves

    return apagar_chaves(lev, [chave]) > 0


class GrupoPontos:
    """Proxy da pasta "Points" do Levantamento (organização da árvore).

    Um ``App::FeaturePython`` com ``Group`` (LinkList) dos objectos Ponto —
    o aninhamento ``Levantamento ▸ Points ▸ Ponto N`` num único sítio — e
    propagação de Show/Hide ao conjunto (no ViewProvider; o grupo nativo
    ``App::DocumentObjectGroup`` não a faz). Apagar a pasta não apaga
    dados: o sync recria-a e o Levantamento volta a reclamá-la.
    """

    def __init__(self, obj):
        self.Type = "Topografia::GrupoPontos"

        obj.addProperty(
            "App::PropertyLinkList", "Group", "Pontos",
            "Pontos do levantamento (Show/Hide aplica-se ao conjunto)"
        ).Group = []

        obj.addProperty(
            "App::PropertyLink", "Levantamento", "Pontos",
            "Levantamento a que a pasta pertence").Levantamento = None

        obj.Proxy = self

    def onDocumentRestored(self, obj):
        self.Type = "Topografia::GrupoPontos"

    def execute(self, obj):
        pass  # pasta de organização: nada a calcular


def grupo_do_levantamento(lev):
    """A pasta "Points" de ``lev``, ou None (lookup por nome guardado,
    com reposição por varredura do marcador ``Levantamento``)."""
    nome = getattr(lev, "GrupoPontos", "") or ""
    pasta = lev.Document.getObject(nome) if nome else None
    if (pasta is not None
            and getattr(getattr(pasta, "Proxy", None), "Type", "")
            == "Topografia::GrupoPontos"):
        return pasta
    for o in lev.Document.Objects:
        if getattr(getattr(o, "Proxy", None), "Type", "") != "Topografia::GrupoPontos":
            continue
        pai = getattr(o, "Levantamento", None)
        if pai is not None and pai.Name == lev.Name:
            return o
    return None


def garante_grupo_pontos(lev):
    """Devolve a pasta "Points" de ``lev``, criando-a se falte (e
    refrescando o nome guardado quando reencontrada por varredura)."""
    pasta = grupo_do_levantamento(lev)
    if pasta is None:
        pasta = lev.Document.addObject("App::FeaturePython", "Points")
        GrupoPontos(pasta)
        pasta.Levantamento = lev
        pasta.Label = "Points"
        vo = getattr(pasta, "ViewObject", None)
        if vo is not None:  # só em GUI
            from ..gui.vistas import ProxyVPGrupoPontos

            vp = ProxyVPGrupoPontos()
            vo.Proxy = vp
            try:
                vp.Object = pasta  # claimChildren chega sem ViewObject
            except Exception:
                pass
    if "GrupoPontos" in lev.PropertiesList and lev.GrupoPontos != pasta.Name:
        lev.GrupoPontos = pasta.Name
    return pasta


def _actualiza_ponto(obj, dados):
    """Atribui só o que de facto mudou (cada atribuição dispara o
    ``onChanged``, que compara e não escreve de volta valores iguais)."""
    desejados = {
        "Numero": str(dados.get("Numero", getattr(obj, "Chave", ""))),
        "Codigo": str(dados.get("Codigo", "")),
        "E": float(dados.get("E", 0.0)),
        "N": float(dados.get("N", 0.0)),
        "Z": float(dados.get("Z", 0.0)),
        "Prioridade": int(dados.get("Prioridade", 0) or 0),
        "Corte": bool(dados.get("Corte", False)),
    }
    geometria_mudou = False
    for prop, valor in desejados.items():
        if getattr(obj, prop) != valor:
            setattr(obj, prop, valor)
            if prop in ("E", "N", "Z"):
                geometria_mudou = True
    if geometria_mudou:
        obj.Shape = _vertice_do_ponto(obj)  # imediato: o execute vem depois
    _actualiza_label(obj, desejados["Codigo"], desejados["Numero"])


def sincronizar_filhos(lev) -> None:
    """Espelha o ``Model`` em objectos Ponto (idempotente).

    Cria os faltantes, actualiza os diferentes e remove os filhos cuja
    chave já não existe — nunca toca fora do âmbito do Levantamento. A
    primeira geração de filhos oculta a nuvem ``Points`` do pai (os
    vértices dos filhos passam a ser o display e o alvo de picking) e a
    pasta "Points" mantém a membresia igual ao conjunto (Show/Hide do
    conjunto aplica-se no toggle da pasta).
    """
    modelo = lev.Model or {}
    existentes = {o.Chave: o for o in pontos_do_levantamento(lev)
                  if getattr(o, "Chave", "")}

    for chave, o in list(existentes.items()):
        if chave not in modelo:
            try:
                lev.Document.removeObject(o.Name)
            except Exception:
                pass  # já removido (p.ex. delete em série da GUI)

    novos = []
    for chave, p in modelo.items():
        obj = existentes.get(chave)
        if obj is None:
            novos.append(criar_ponto(lev.Document, lev, chave, p))
        else:
            _actualiza_ponto(obj, p)

    if len(novos) > LIMITE_AVISO_DOCUMENTO:
        FreeCAD.Console.PrintWarning(
            f"[Topografia] {len(novos)} pontos: {len(novos) + 1}+ objectos no "
            "documento tornam o ficheiro e a árvore pesados\n")

    if novos and not existentes:  # transição 0→N: a nuvem dá lugar aos filhos
        vo = getattr(lev, "ViewObject", None)
        if vo is not None:
            try:
                vo.Visibility = False
            except Exception:
                pass  # headless ou propriedade indisponível

    _sincroniza_grupo(lev, novos)


def _sincroniza_grupo(lev, novos):
    """Pasta "Points": garantir existência, membresia == pontos actuais e
    que os pontos novos herdam a visibilidade corrente da pasta."""
    pasta = garante_grupo_pontos(lev) if lev.Model else grupo_do_levantamento(lev)
    if pasta is None:
        return
    filhos = pontos_do_levantamento(lev)
    if [o.Name for o in pasta.Group] != [o.Name for o in filhos]:
        pasta.Group = filhos
    if novos:
        vo_pasta = getattr(pasta, "ViewObject", None)
        visivel = getattr(vo_pasta, "Visibility", True)
        if not visivel:
            for obj in novos:
                vo = getattr(obj, "ViewObject", None)
                if vo is not None:
                    try:
                        vo.Visibility = False
                    except Exception:
                        pass
