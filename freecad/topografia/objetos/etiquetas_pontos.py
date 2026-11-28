# SPDX-License-Identifier: LGPL-2.1-or-later
"""Objecto EtiquetasPontos: número, cota e descrição de cada ponto.

Materializa os pontos elegíveis do ``Levantamento`` como objectos Draft
em **três layers independentes** (cada um com toggle próprio):

- ``Pontos · nº``      — número do ponto centrado abaixo + marcador;
- ``Pontos · cota``    — cota à ESQUERDA do ponto, justificada à direita;
- ``Pontos · descrição`` — código à DIREITA, justificado à esquerda.

A justificação é propriedade de vista (``ViewObject.Justification``) e é
aplicada com guarda — headless os textos gravam sem ela e a GUI aplica-a.
O execute é **idempotente** (mesmo padrão das EtiquetasCurvas): mantém
actualiza in place, remove stalados, cria faltantes. A gravação parte
sempre do levantamento inteiro: nada fora do âmbito é tocado.
"""
from __future__ import annotations

import FreeCAD as App


def _codigos_predefinidos():
    return ["EIXO", "BERMA_ESQ", "BERMA_DIR", "LANCIL_ESQ", "LANCIL_DIR"]


class EtiquetasPontos:
    """Proxy do objecto App::FeaturePython que gere os 3 layers."""

    def __init__(self, obj):
        self.Type = "Topografia::EtiquetasPontos"

        obj.addProperty(
            "App::PropertyLink", "Levantamento", "Etiquetas",
            "Levantamento a etiquetar").Levantamento = None

        obj.addProperty(
            "App::PropertyBool", "Activar", "Etiquetas",
            "Criar/ manter as etiquetas").Activar = True

        obj.addProperty(
            "App::PropertyStringList", "Codigos", "Etiquetas",
            "Códigos a etiquetar (vazio = todos)"
        ).Codigos = _codigos_predefinidos()

        obj.addProperty(
            "App::PropertyFloat", "Deslocamento", "Etiquetas",
            "Distância do ponto às etiquetas lateral (em m)").Deslocamento = 0.5

        obj.addProperty(
            "App::PropertyFloat", "AlturaTexto", "Etiquetas",
            "Altura dos textos (em m)").AlturaTexto = 0.25

        obj.addProperty(
            "App::PropertyIntegerConstraint", "DecimaisCota", "Etiquetas",
            "Casas decimais da cota").DecimaisCota = (2, 0, 3, 1)

        obj.addProperty(
            "App::PropertyBool", "MostrarMarcadores", "Etiquetas",
            "Criar marcadores no layer Pontos").MostrarMarcadores = True

        obj.addProperty(
            "App::PropertyPythonObject", "LayerNomes", "Etiquetas",
            "Nomes dos layers geridos {n, c, d}").LayerNomes = {}

        obj.Proxy = self

    # ------------------------------------------------------------ layers
    def _layer(self, obj, chave, rotulo):
        """Devolve o layer *chave*, criando-o (e registando-o) se falte."""
        nomes = dict(getattr(obj, "LayerNomes", {}) or {})
        layer = obj.Document.getObject(nomes.get(chave, "")) if nomes.get(chave) else None
        if layer is None:
            import Draft
            layer = Draft.make_layer(name=rotulo)
            nomes[chave] = layer.Name
            obj.LayerNomes = nomes
        return layer

    def _layers(self, obj):
        return {
            "n": self._layer(obj, "n", f"Pontos · nº ({obj.Label})"),
            "c": self._layer(obj, "c", f"Pontos · cota ({obj.Label})"),
            "d": self._layer(obj, "d", f"Pontos · descrição ({obj.Label})"),
        }

    def _esvazia(self, layer):
        if layer is None:
            return
        for filho in list(layer.Group):
            layer.Proxy.removeObject(layer, filho)
            layer.Document.removeObject(filho.Name)

    # --------------------------------------------------------- sincronização
    def _sincroniza_textos(self, obj, layer, desejados, altura, justificacao):
        """desejados: {label: (texto, Vector)}; mantém/actualiza/remove."""
        import Draft

        existentes = {t.Label: t for t in layer.Group}
        for etiqueta in [e for e in existentes if e not in desejados]:
            velho = existentes[etiqueta]
            layer.Proxy.removeObject(layer, velho)
            obj.Document.removeObject(velho.Name)
        for etiqueta, (texto, posicao) in desejados.items():
            if etiqueta in existentes:
                t = existentes[etiqueta]
                t.Text = [texto]
                t.Placement.Base = posicao
            else:
                t = Draft.make_text(texto, posicao, height=altura)
                t.Label = etiqueta
                layer.Proxy.addObject(layer, t)
            vo = getattr(t, "ViewObject", None)
            if vo is not None and "Justification" in vo.PropertiesList:
                vo.Justification = justificacao

    def _sincroniza_marcadores(self, obj, layer, desejados):
        import Draft

        existentes = {p.Label: p for p in layer.Group
                      if getattr(p, "Label", "").startswith("ptm_")}
        for etiqueta in [e for e in existentes if e not in desejados]:
            velho = existentes[etiqueta]
            layer.Proxy.removeObject(layer, velho)
            obj.Document.removeObject(velho.Name)
        for etiqueta, posicao in desejados.items():
            if etiqueta in existentes:
                existentes[etiqueta].Points = [posicao]
            else:
                import Draft
                p = Draft.make_point(posicao.x, posicao.y, posicao.z)
                p.Label = etiqueta
                layer.Proxy.addObject(layer, p)

    # -------------------------------------------------------------- execute
    def execute(self, obj):
        if obj.Document.RecomputesFrozen:
            return
        lev = obj.Levantamento
        if not obj.Activar or lev is None or not getattr(lev, "Model", None):
            for layer in self._layers(obj).values():
                self._esvazia(layer)
            return

        codigos = {c.strip().upper() for c in obj.Codigos if c.strip()}
        elegiveis = [(k, p) for k, p in lev.Model.items()
                     if not codigos or p.get("Codigo", "").upper() in codigos]

        total = len(elegiveis) * 3
        if total > 1500:
            App.Console.PrintWarning(
                f"[Topografia] {total} objectos de etiqueta (>1500): "
                "considere filtrar Codigos\n")

        d = float(obj.Deslocamento)
        h = float(obj.AlturaTexto)
        dec = int(obj.DecimaisCota)
        layers = self._layers(obj)

        num, cota, desc, marcas = {}, {}, {}, {}
        for k, p in elegiveis:
            x, y, z = p["E"], p["N"], p["Z"]
            num[f"ptn_{k}"] = (str(p["Numero"]), App.Vector(x, y - h, z))
            cota[f"ptc_{k}"] = (f"{z:.{dec}f}", App.Vector(x - d, y, z))
            desc[f"ptd_{k}"] = (str(p.get("Codigo", "")),
                                App.Vector(x + d, y, z))
            if obj.MostrarMarcadores:
                marcas[f"ptm_{k}"] = App.Vector(x, y, z)

        self._sincroniza_textos(obj, layers["n"], num, h, "Center")
        self._sincroniza_textos(obj, layers["c"], cota, h, "Right")
        self._sincroniza_textos(obj, layers["d"], desc, h, "Left")
        self._sincroniza_marcadores(obj, layers["n"], marcas)
