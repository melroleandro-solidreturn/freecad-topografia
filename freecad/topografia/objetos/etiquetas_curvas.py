# SPDX-License-Identifier: LGPL-2.1-or-later
"""Objecto EtiquetasCurvas: etiquetas de cota nas curvas principais.

Materializa os ``Niveis`` do objecto CurvasDeNivel como textos Draft num
grupo próprio. É paramétrico e **idempotente**: cada recompute faz o
bookkeeping (mantém os textos cujo nível existe, remove os stalados,
cria os faltantes) — nunca duplica. Viver num objecto separado isola o
risco de criar filhos durante o execute; se algo correr mal, apaga-se o
objecto e as curvas ficam intactas.
"""
from __future__ import annotations

import FreeCAD as App


def _nome_grupo(obj):
    return f"Etiquetas_{obj.Name}"


class EtiquetasCurvas:
    """Proxy do objecto App::FeaturePython que cria os textos de cota."""

    def __init__(self, obj):
        self.Type = "Topografia::EtiquetasCurvas"

        obj.addProperty(
            "App::PropertyLink", "Curvas", "Etiquetas",
            "Objecto de curvas de nível").Curvas = None

        obj.addProperty(
            "App::PropertyBool", "Activar", "Etiquetas",
            "Criar/ manter as etiquetas").Activar = True

        obj.addProperty(
            "App::PropertyIntegerConstraint", "Decimais", "Etiquetas",
            "Casas decimais da cota").Decimais = (0, 0, 3, 1)

        obj.Proxy = self

    # ------------------------------------------------------------ helpers
    def _grupo(self, obj, criar=True):
        grupo = obj.Document.getObject(_nome_grupo(obj))
        if grupo is None and criar:
            grupo = obj.Document.addObject(
                "App::DocumentObjectGroup", _nome_grupo(obj))
            grupo.Label = "Etiquetas de curvas"
        return grupo

    def _limpa_grupo(self, obj):
        grupo = self._grupo(obj, criar=False)
        if grupo is None:
            return
        for texto in list(grupo.Group):
            grupo.removeObject(texto)
            obj.Document.removeObject(texto.Name)

    # -------------------------------------------------------------- execute
    def execute(self, obj):
        if obj.Document.RecomputesFrozen:
            return
        curvas = obj.Curvas
        niveis = getattr(curvas, "Niveis", None) if curvas else None
        if not obj.Activar or not niveis:
            self._limpa_grupo(obj)
            return

        grupo = self._grupo(obj)
        decimais = int(getattr(obj, "Decimais", 0) or 0)
        desejados = {  # Label único por nível -> (texto, posição)
            f"cota_{n['nivel']:.{max(decimais, 0)}f}": (
                f"{n['nivel']:.{max(decimais, 0)}f} m",
                App.Vector(n["x"], n["y"], n["z"]),
            )
            for n in niveis
        }
        existentes = {t.Label: t for t in grupo.Group}

        for etiqueta in list(existentes):            # stalados fora
            if etiqueta not in desejados:
                texto = existentes[etiqueta]
                grupo.removeObject(texto)
                obj.Document.removeObject(texto.Name)

        for etiqueta, (texto_str, posicao) in desejados.items():
            if etiqueta in existentes:               # actualiza in place
                texto = existentes[etiqueta]
                texto.Text = [texto_str]
                texto.Placement.Base = posicao
            else:                                    # cria o que falta
                import Draft
                texto = Draft.make_text(texto_str, posicao)
                texto.Label = etiqueta
                grupo.addObject(texto)
