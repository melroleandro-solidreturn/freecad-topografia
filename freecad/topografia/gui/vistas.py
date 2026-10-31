# SPDX-License-Identifier: LGPL-2.1-or-later
"""ViewProviders dos objectos da Topografia (só GUI; em consola não existem)."""
from __future__ import annotations


class ViewProviderCurvas:
    """Estilo base das curvas de nível: linha fina e escura.

    As principais/intercalares não têm estilos distintos: um
    ``Part::FeaturePython`` tem uma única cor de linha — a diferenciação
    visual fica a cargo das etiquetas de cota e da folha TechDraw.
    """

    def __init__(self, vobj):
        vobj.Proxy = self
        self.Object = vobj.Object

    def attach(self, vobj):
        self.Object = vobj.Object

    def getDisplayModes(self, vobj):
        return ["Default"]

    def getDefaultDisplayMode(self):
        return "Default"

    def setDisplayMode(self, mode):
        return mode

    def getIcon(self):
        return ""

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None


def aplica_estilo_curvas(vobj):
    """Defaults sóbrios para as curvas (chamado na criação, apenas em GUI)."""
    try:
        vobj.LineWidth = 1
        vobj.LineColor = (0.15, 0.15, 0.15)
    except Exception:
        pass  # fora da GUI ou propriedade indisponível
