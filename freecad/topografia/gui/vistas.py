# SPDX-License-Identifier: LGPL-2.1-or-later
"""ViewProviders e auxiliares de vista dos objectos da Topografia (só GUI)."""
from __future__ import annotations


class ProxyVP:
    """Proxy Python mínimo do ViewObject (padrão do Draft).

    **Obrigatório** para objectos FeaturePython nesta build: o attach real
    do wrapper ``ViewProviderFeaturePythonT`` — que constrói os nós Coin e
    regista os modos de visualização — só corre quando
    ``ViewObject.Proxy`` recebe um valor não-None. Sem isto o objecto
    existe, está visível e com DisplayMode, mas nada renderiza. Os métodos
    em falta no proxy caem no ViewProvider C++ interior (_FC_PY_CALL_CHECK).
    """

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None

    def attach(self, vobj):
        self.Object = vobj.Object

    def updateData(self, obj, prop):
        pass

    def onChanged(self, vobj, prop):
        pass

    def delete(self, vobj):
        return True


def activa_renderizacao(obj):
    """Atribui o ProxyVP e o modo de visualização nativo (só GUI; headless
    não faz nada — ViewObject é None). Chamar no __init__ de cada proxy."""
    vo = getattr(obj, "ViewObject", None)
    if vo is None:
        return
    try:
        if getattr(vo, "Proxy", None) is None or vo.Proxy is None:
            vo.Proxy = ProxyVP()
    except Exception:
        vo.Proxy = ProxyVP()
    if vo.DisplayMode in ("", "None", None):
        vo.DisplayMode = vo.listDisplayModes()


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
