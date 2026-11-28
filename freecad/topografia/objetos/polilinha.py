# SPDX-License-Identifier: LGPL-2.1-or-later
"""Objecto Polilinha: traço sobre pontos do levantamento, linhas e arcos.

Uma polilinha é um ``Part::FeaturePython`` próprio (item individual na
árvore, dentro da pasta "Polylines" do Levantamento) definido por
referências estáveis aos pontos do ``Model`` — cada vértice é
``(Name do levantamento, chave, tipo)`` com ``"v"`` = vértice de quebra e
``"m"`` = ponto de passagem: o arco liga o "v" anterior ao seguinte
passando pelo "m" (arco de 3 pontos). As referências por chave (em vez de
links aos objectos Ponto) sobrevivem à regeneração dos filhos — o padrão
das breaklines; a dependência de recompute vem do ``Levantamentos``
LinkList.

A :class:`MaquinaPolilinha` implementa o protocolo de captação (puro,
testável em consola): estados ``normal`` · ``arco armado`` · ``arco
pendente``, alternados com a tecla ``A`` (ou o botão do painel).
"""
from __future__ import annotations

import FreeCAD
import Part


# ------------------------------------------------------------------ máquina
class MaquinaPolilinha:
    """Protocolo de captação sequencial de pontos (puro).

    Estados: ``normal`` (conector seguinte é recto), ``armado`` (o próximo
    ponto é a PASSAGEM do arco) e ``pendente`` (passagem escolhida, à
    espera do ponto final). ``alternar_arco`` (tecla A/botão) alterna
    ``normal`` ⇄ ``armado`` — one-shot: um arco por arm, depois volta a
    ``normal``. Clicar de novo no primeiro ponto (≥3 vértices, sem
    pendências) devolve ``"fechada"`` (o painel chama ``concluir(True)``).
    """

    NORMAL, ARMADO, PENDENTE = "normal", "armado", "pendente"

    def __init__(self):
        self.cadeia = []   # [(lev_name, chave, "v"|"m"), ...]
        self.estado = self.NORMAL
        self.aviso = ""

    # ---------------------------------------------------------- introspecção
    def pendente(self) -> bool:
        return self.estado == self.PENDENTE

    def armado(self) -> bool:
        return self.estado == self.ARMADO

    def _ref(self, i):
        lev, chave, _ = self.cadeia[i]
        return (lev, chave)

    # ---------------------------------------------------------- transições
    def alternar_arco(self) -> bool:
        """Tecla A / botão: arma (ou desarma) o próximo conector como arco."""
        if self.estado == self.PENDENTE:
            self.aviso = "arco em curso: clique o ponto final (ou Backspace)"
            return False
        self.estado = self.NORMAL if self.armado() else self.ARMADO
        self.aviso = ""
        return True

    def clique(self, ref):
        """Clique no ponto ``ref = (lev_name, chave)``; devolve o evento."""
        if self.estado == self.PENDENTE:
            self.cadeia.append((ref[0], ref[1], "v"))
            self.estado = self.NORMAL
            return "arco"                      # arco completo
        if self.estado == self.ARMADO:
            if not self.cadeia:
                # armado antes do início: este clique é o início do arco
                # (continua armado — o próximo é a passagem)
                self.cadeia.append((ref[0], ref[1], "v"))
                self.aviso = ""
                return "inicio"
            self.cadeia.append((ref[0], ref[1], "m"))
            self.estado = self.PENDENTE
            self.aviso = ""
            return "passagem"
        if (len(self.cadeia) >= 3
                and ref == self._ref(0)):
            return "fechada"                   # o painel chama concluir(True)
        self.cadeia.append((ref[0], ref[1], "v"))
        self.aviso = ""
        return "inicio" if len(self.cadeia) == 1 else "vertice"

    def desfazer(self):
        """Backspace: cancela o arco em curso, desarma ou remove o último."""
        if self.estado == self.PENDENTE:
            self.cadeia.pop()                  # a passagem sai
            self.estado = self.NORMAL
            return "cancela_arco"
        if self.estado == self.ARMADO:
            self.estado = self.NORMAL
            return "desarma"
        if self.cadeia:
            self.cadeia.pop()
            return "desfaz"
        return None

    def concluir(self, fechada: bool = False):
        """Devolve os vértices se a cadeia for válida; senão None (+aviso)."""
        if self.estado == self.PENDENTE:
            self.aviso = "arco incompleto: clique o ponto final (ou Backspace)"
            return None
        minimo = 3 if fechada else 2
        if len(self.cadeia) < minimo:
            self.aviso = f"pontos insuficientes ({len(self.cadeia)} < {minimo})"
            return None
        vertices = list(self.cadeia)
        self.cadeia = []
        self.estado = self.NORMAL
        self.aviso = ""
        return vertices


# ------------------------------------------------------------------ objecto
class Polilinha:
    """Proxy do objecto Part::FeaturePython com linhas e arcos."""

    def __init__(self, obj):
        self.Type = "Topografia::Polilinha"

        obj.addProperty(
            "App::PropertyPythonObject", "Vertices", "Polilinha",
            "[(levantamento, chave, 'v'|'m'), …] — 'v' vértice de quebra, "
            "'m' ponto de passagem do arco (3 pontos)"
        ).Vertices = []

        obj.addProperty(
            "App::PropertyBool", "Fechada", "Polilinha",
            "Anel fechado (o fecho é recto)").Fechada = False

        obj.addProperty(
            "App::PropertyString", "Descricao", "Polilinha",
            "Identificação livre (opcional)").Descricao = ""

        obj.addProperty(
            "App::PropertyBool", "LinhaDeCorte", "Polilinha",
            "Linha de corte: os pontos que a definem são classificados como "
            "pontos de corte (Corte=True); desligar ou apagar desmarca "
            "(excepto pontos partilhados com outras linhas de corte)"
        ).LinhaDeCorte = False

        obj.addProperty(
            "App::PropertyLinkList", "Levantamentos", "Polilinha",
            "Levantamentos referenciados (dependência de recompute)"
        ).Levantamentos = []

        obj.addProperty(
            "App::PropertyPlacement", "Geolocalizacao", "Georreferência",
            "Origem absoluta (E, N, cota) do sistema local"
        ).Geolocalizacao = FreeCAD.Placement()

        obj.addProperty(
            "App::PropertyString", "Estatisticas", "Polilinha",
            "Resumo da última reconstrução").Estatisticas = ""
        obj.setPropertyStatus("Estatisticas", "ReadOnly")

        obj.Proxy = self

        from ..gui.vistas import ViewProviderPolilinha, activa_renderizacao

        activa_renderizacao(obj, ViewProviderPolilinha)  # classe (vobj)
        vo = getattr(obj, "ViewObject", None)
        if vo is not None:
            try:
                vo.LineColor = (0.1, 0.5, 0.8)
                vo.LineWidth = 2
            except Exception:
                pass

    def onDocumentRestored(self, obj):
        self.Type = "Topografia::Polilinha"
        # migração: LinhaDeCorte é posterior às primeiras polilinhas; a
        # reposição é NEUTRA (não classifica/desclassifica nada)
        self._a_restaurar = True
        try:
            if "LinhaDeCorte" not in obj.PropertiesList:
                obj.addProperty(
                    "App::PropertyBool", "LinhaDeCorte", "Polilinha",
                    "Linha de corte: os pontos que a definem são classificados "
                    "como pontos de corte (Corte=True); desligar ou apagar "
                    "desmarca (excepto pontos partilhados com outras linhas)"
                ).LinhaDeCorte = False
        finally:
            self._a_restaurar = False

    def onChanged(self, obj, prop):
        if prop != "LinhaDeCorte":
            return
        if getattr(self, "_a_restaurar", False):
            return  # migração neutra
        if not (obj.Vertices or []):
            return  # ainda em criação (Vertices atribuídos depois)
        n = classifica_pontos_da_linha(obj, bool(obj.LinhaDeCorte))
        if n:
            FreeCAD.Console.PrintMessage(
                f"[Topografia] {obj.Label}: {n} pontos "
                + ("marcados" if obj.LinhaDeCorte else "desmarcados")
                + " de corte\n")

    def execute(self, obj):
        if obj.Document.RecomputesFrozen:
            return
        modelos = {lev.Name: lev.Model for lev in obj.Levantamentos}
        if obj.Levantamentos:
            obj.Geolocalizacao.Base = obj.Levantamentos[0].Geolocalizacao.Base
        origem = obj.Geolocalizacao.Base

        resultado = resolve_vertices(obj.Vertices, modelos)
        edges = _edges_locais(resultado["pontos"], resultado["conectores"],
                              origem, fechada=obj.Fechada)
        obj.Shape = (Part.makeCompound(edges) if edges
                     else Part.makeCompound([]))
        obj.Estatisticas = (
            f"vertices={len(resultado['pontos'])} "
            f"linhas={resultado['linhas']} arcos={resultado['arcos']} "
            f"comprimento={sum(e.Length for e in edges):.2f}m "
            f"perdidos={resultado['perdidos']} "
            f"degradados={resultado['degradados']}"
            + (" corte" if getattr(obj, "LinhaDeCorte", False) else "")
        )
        if getattr(obj, "LinhaDeCorte", False):
            # reconcile idempotente: ponto definidor sem Corte volta a ser
            # marcado (a classificação deriva da linha)
            classifica_pontos_da_linha(obj, True)


# ----------------------------------------------------------- funções puras
def _colineares(a, b, c) -> bool:
    """True se b está (praticamente) sobre o segmento a-c."""
    ax, ay = a[0] - c[0], a[1] - c[1]
    bx, by = b[0] - c[0], b[1] - c[1]
    area = abs(ax * by - ay * bx)
    base = (ax * ax + ay * ay) ** 0.5
    return base <= 1e-12 or area / base <= 1e-6  # distância ≤ 1 µm


def resolve_vertices(vertices, modelos):
    """Resolve as referências em ABSOLUTAS e tipifica os conectores.

    Devolve ``{"pontos": [(E,N,Z), …], "conectores": [...], "linhas": n,
    "arcos": n, "perdidos": n, "degradados": n}`` onde cada conector é
    ``("linha", i, j)`` ou ``("arco", i, m, j)`` (índices em ``pontos``).
    Degradações: vértice de chave inexistente é omitido (contado em
    ``perdidos``); "m" órfão (sem anterior E seguinte válidos) e arco com
    pontos colineares caem para linha (contados em ``degradados``).
    """
    pontos, perdidos = [], 0
    tipos = []  # "v"|"m" paralelo a pontos (após omissões)
    for lev_nome, chave, tipo in vertices:
        model = modelos.get(lev_nome)
        p = model.get(chave) if model is not None else None
        if p is None:
            perdidos += 1
            continue
        pontos.append((float(p["E"]), float(p["N"]), float(p["Z"])))
        tipos.append(tipo)

    conectores, linhas, arcos, degradados = [], 0, 0, 0
    i = 0
    while i < len(pontos):
        if (tipos[i] == "m" and 0 < i < len(pontos) - 1
                and tipos[i - 1] == "v" and tipos[i + 1] == "v"
                and not _colineares(pontos[i - 1], pontos[i], pontos[i + 1])):
            conectores.append(("arco", i - 1, i, i + 1))
            arcos += 1
            i += 2   # o "v" seguinte é consumido pelo arco
            continue
        if tipos[i] == "m":
            degradados += 1   # órfão (sem anterior/seguinte válidos)
        if i > 0:
            conectores.append(("linha", i - 1, i))
            linhas += 1
        i += 1
    return {"pontos": pontos, "conectores": conectores, "linhas": linhas,
            "arcos": arcos, "perdidos": perdidos, "degradados": degradados}


def _edges_locais(pontos, conectores, origem, fechada):
    """Edges do traço em LOCAIS (absoluto − origem); fecho recto no fim."""
    import FreeCAD as App

    def local(p):
        return App.Vector(p[0] - origem.x, p[1] - origem.y, p[2] - origem.z)

    edges = []
    for c in conectores:
        if c[0] == "linha":
            edges.append(Part.LineSegment(local(pontos[c[1]]),
                                          local(pontos[c[2]])).toShape())
        else:
            _, a, m, b = c
            edges.append(Part.Arc(local(pontos[a]), local(pontos[m]),
                                  local(pontos[b])).toShape())
    if (fechada and len(pontos) >= 2
            and pontos[0] != pontos[-1]):
        edges.append(Part.LineSegment(local(pontos[-1]),
                                      local(pontos[0])).toShape())
    return edges


# ------------------------------------------------------------------- pasta
class GrupoPolilinhas:
    """Proxy da pasta "Polylines" do Levantamento (o par do GrupoPontos)."""

    def __init__(self, obj):
        self.Type = "Topografia::GrupoPolilinhas"

        obj.addProperty(
            "App::PropertyLinkList", "Group", "Polilinhas",
            "Polilinhas do levantamento (Show/Hide aplica-se ao conjunto)"
        ).Group = []

        obj.addProperty(
            "App::PropertyLink", "Levantamento", "Polilinhas",
            "Levantamento a que a pasta pertence").Levantamento = None

        obj.Proxy = self

    def onDocumentRestored(self, obj):
        self.Type = "Topografia::GrupoPolilinhas"

    def execute(self, obj):
        pass  # pasta de organização: nada a calcular


def polilinhas_do_levantamento(lev):
    """As Polilinhas que referenciam ``lev`` (pela LinkList)."""
    nome = lev.Name
    saida = []
    for o in lev.Document.Objects:
        if getattr(getattr(o, "Proxy", None), "Type", "") != "Topografia::Polilinha":
            continue
        if any(l.Name == nome for l in (getattr(o, "Levantamentos", None) or [])):
            saida.append(o)
    return saida


def grupo_polilinhas_do_levantamento(lev):
    """A pasta "Polylines" de ``lev``, ou None (nome guardado + varredura)."""
    nome = getattr(lev, "GrupoPolilinhas", "") or ""
    pasta = lev.Document.getObject(nome) if nome else None
    if (pasta is not None
            and getattr(getattr(pasta, "Proxy", None), "Type", "")
            == "Topografia::GrupoPolilinhas"):
        return pasta
    for o in lev.Document.Objects:
        if getattr(getattr(o, "Proxy", None), "Type", "") != "Topografia::GrupoPolilinhas":
            continue
        pai = getattr(o, "Levantamento", None)
        if pai is not None and pai.Name == lev.Name:
            return o
    return None


def garante_grupo_polilinhas(lev):
    """Devolve a pasta "Polylines" de ``lev``, criando-a se falte."""
    from ..gui.vistas import ProxyVPGrupoPolilinhas

    pasta = grupo_polilinhas_do_levantamento(lev)
    if pasta is None:
        pasta = lev.Document.addObject("App::FeaturePython", "Polylines")
        GrupoPolilinhas(pasta)
        pasta.Levantamento = lev
        pasta.Label = "Polylines"
        vo = getattr(pasta, "ViewObject", None)
        if vo is not None:  # só em GUI
            vp = ProxyVPGrupoPolilinhas()
            vo.Proxy = vp
            try:
                vp.Object = pasta  # claimChildren chega sem ViewObject
            except Exception:
                pass
    if "GrupoPolilinhas" in lev.PropertiesList and lev.GrupoPolilinhas != pasta.Name:
        lev.GrupoPolilinhas = pasta.Name
    return pasta


# ------------------------------------------------- linha de corte (classificação)
def chaves_de_linhas_de_corte(doc, excepto: str = "") -> set:
    """``(lev_name, chave)`` referenciados pelas polilinhas com
    ``LinhaDeCorte=True`` (todas excepto a indicada por Name)."""
    saida = set()
    for o in doc.Objects:
        if getattr(getattr(o, "Proxy", None), "Type", "") != "Topografia::Polilinha":
            continue
        if o.Name == excepto or not getattr(o, "LinhaDeCorte", False):
            continue
        for lev_nome, chave, _ in (o.Vertices or []):
            saida.add((lev_nome, chave))
    return saida


def classifica_pontos_da_linha(obj, corte: bool) -> int:
    """Marca/desmarca de corte os pontos que a polilinha define.

    Escreve no ``Model`` (a fonte da verdade; uma atribuição por
    levantamento dispara o kernel, ``PontosAlterados`` e o sync dos
    objectos Ponto). Ao desmarcar preservam-se os pontos ainda
    referenciados por OUTRAS linhas de corte. Devolve o nº alterados.
    """
    doc = obj.Document
    preservados = (chaves_de_linhas_de_corte(doc, excepto=obj.Name)
                   if not corte else set())
    por_lev = {}
    for lev_nome, chave, _ in (obj.Vertices or []):
        por_lev.setdefault(lev_nome, set()).add(chave)
    alterados = 0
    for lev_nome, chaves in por_lev.items():
        lev = doc.getObject(lev_nome)
        if lev is None:
            continue
        modelo = lev.Model or {}
        novo = None
        for chave in chaves:
            p = modelo.get(chave)
            if p is None:
                continue
            tem = bool(p.get("Corte", False))
            if corte and not tem:
                if novo is None:
                    novo = dict(modelo)
                q = dict(p)
                q["Corte"] = True
                novo[chave] = q
                alterados += 1
            elif (not corte and tem
                  and (lev_nome, chave) not in preservados):
                if novo is None:
                    novo = dict(modelo)
                q = dict(p)
                q.pop("Corte", None)
                novo[chave] = q
                alterados += 1
        if novo is not None:
            lev.Model = novo
    return alterados


def ao_apagar(obj) -> int:
    """Delete na GUI: uma linha de corte desmarca os seus pontos ao ser
    apagada (preservando os partilhados com outras linhas de corte)."""
    if getattr(obj, "LinhaDeCorte", False):
        return classifica_pontos_da_linha(obj, False)
    return 0


# --------------------------------------------------------------- API objecto
def _nome_unico(doc) -> str:
    existentes = {o.Label for o in doc.Objects
                  if getattr(getattr(o, "Proxy", None), "Type", "")
                  == "Topografia::Polilinha"}
    i = 1
    while f"PL{i}" in existentes:
        i += 1
    return f"PL{i}"


def _sincroniza_levantamentos(obj) -> None:
    """Repõe a LinkList com os levantamentos efectivamente referenciados
    (dependência de recompute; as refs por nome são a fonte da verdade)."""
    nomes = []
    for lev_nome, _, _ in obj.Vertices:
        if lev_nome not in nomes:
            nomes.append(lev_nome)
    doc = obj.Document
    obj.Levantamentos = [doc.getObject(n) for n in nomes
                         if doc.getObject(n) is not None]


def criar_polilinha(doc, vertices, fechada=False, descricao="", levantamento=None,
                    linha_de_corte=False):
    """Cria o objecto Polilinha e mete-o na pasta do levantamento.

    ``vertices``: ``[(lev_name, chave, "v"|"m"), …]`` com >= 2 entradas.
    """
    if len(vertices) < 2:
        raise ValueError("polilinha com menos de 2 vértices")
    nome = _nome_unico(doc)
    obj = doc.addObject("Part::FeaturePython", nome)
    Polilinha(obj)
    obj.Label = nome
    obj.Vertices = [tuple(v) for v in vertices]
    obj.Fechada = bool(fechada)
    obj.Descricao = descricao
    if linha_de_corte:
        obj.LinhaDeCorte = True  # depois dos Vertices: classifica já
    _sincroniza_levantamentos(obj)

    lev = levantamento
    if lev is None:
        primeiro = doc.getObject(vertices[0][0]) if vertices else None
        lev = primeiro
    if lev is not None:
        pasta = garante_grupo_polilinhas(lev)
        if obj not in pasta.Group:
            pasta.Group = list(pasta.Group) + [obj]
    return obj
