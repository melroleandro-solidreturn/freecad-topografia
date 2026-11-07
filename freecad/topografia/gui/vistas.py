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


def activa_renderizacao(obj, vp=None):
    """Atribui o proxy de ViewObject e o modo de visualização nativo (só
    GUI; headless não faz nada — ViewObject é None). Chamar no __init__ de
    cada proxy; ``vp`` substitui o ProxyVP genérico — instância (sem
    argumentos, p.ex. ProxyVPLevantamento) ou classe (recebe o ViewObject,
    p.ex. ViewProviderPolilinha)."""
    vo = getattr(obj, "ViewObject", None)
    if vo is None:
        return
    if vp is None:
        vp = ProxyVP()
    elif isinstance(vp, type):  # classe estilo Draft: instanciar com vobj
        vp = vp(vo)
    try:
        if getattr(vo, "Proxy", None) is None or vo.Proxy is None:
            vo.Proxy = vp
    except Exception:
        vo.Proxy = vp
    try:
        # claimChildren chega SEM o ViewObject: o Object tem de cá estar
        # mesmo antes do attach
        if getattr(vp, "Object", None) is None:
            vp.Object = obj
    except Exception:
        pass
    if vo.DisplayMode in ("", "None", None):
        vo.DisplayMode = vo.listDisplayModes()


class ProxyVPGrupo(ProxyVP):
    """VP base das pastas de organização (Points, Polylines): aninha os
    membros na árvore e aplica Show/Hide ao conjunto (o grupo nativo não
    propaga a visibilidade).

    Nota de convenção: o ``claimChildren`` do proxy Python é o único
    método chamado SEM o argumento do ViewObject (ver
    ViewProviderFeaturePython.cpp) — usa ``self.Object``, carimbado na
    atribuição e no attach.
    """

    ICONE = "pontos.svg"  # as subclasses sobrepõem

    def claimChildren(self):
        obj = getattr(self, "Object", None)
        return list(getattr(obj, "Group", None) or [])

    def onChanged(self, vobj, prop):
        if prop != "Visibility":
            return
        visivel = bool(vobj.Visibility)
        obj = getattr(self, "Object", None) or vobj.Object
        for filho in getattr(obj, "Group", None) or []:
            vo = getattr(filho, "ViewObject", None)
            if vo is None:  # headless
                continue
            try:
                vo.Visibility = visivel
            except Exception:
                pass

    def getIcon(self):
        import os

        return os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "resources", "icons", self.ICONE)

    def onDelete(self, vobj, subElements):
        # não-destrutivo: apagar a pasta não apaga membros nem dados; o
        # sync/críação repõe a pasta no próximo recompute
        return True


class ProxyVPGrupoPontos(ProxyVPGrupo):
    """VP da pasta "Points" dos pontos do levantamento."""

    ICONE = "pontos.svg"


class ProxyVPGrupoPolilinhas(ProxyVPGrupo):
    """VP da pasta "Polylines" das polilinhas do levantamento."""

    ICONE = "polilinhas.svg"


class ProxyVPLevantamento(ProxyVP):
    """VP do Levantamento: aninha as pastas "Points" e "Polylines" na
    árvore e arrasta os filhos no delete."""

    def claimChildren(self):
        obj = getattr(self, "Object", None)
        if obj is None:
            return []
        try:
            from ..objetos.ponto import (
                grupo_do_levantamento,
                pontos_do_levantamento,
            )
            from ..objetos.polilinha import grupo_polilinhas_do_levantamento

            pastas = [p for p in (grupo_do_levantamento(obj),
                                  grupo_polilinhas_do_levantamento(obj))
                      if p is not None]
            if pastas:
                return pastas
            return pontos_do_levantamento(obj)  # sem pastas ainda
        except Exception:
            return []

    def onDelete(self, vobj, subElements):
        # Del sobre o Levantamento arrasta pastas e filhos (sem órfãos)
        try:
            from ..objetos.ponto import (
                grupo_do_levantamento,
                pontos_do_levantamento,
            )
            from ..objetos.polilinha import (
                grupo_polilinhas_do_levantamento,
                polilinhas_do_levantamento,
            )

            doc = vobj.Object.Document
            alvos = (polilinhas_do_levantamento(vobj.Object)
                     + pontos_do_levantamento(vobj.Object))
            for pasta in (grupo_polilinhas_do_levantamento(vobj.Object),
                          grupo_do_levantamento(vobj.Object)):
                if pasta is not None:
                    alvos.append(pasta)
            for o in alvos:
                try:
                    doc.removeObject(o.Name)
                except Exception:
                    pass
        except Exception:
            pass
        return True


class ProxyVPTIN(ProxyVP):
    """VP da TIN: acção de recálculo no menu de contexto do item da árvore.

    A árvore do FreeCAD não admite botões embutidos por item; o menu de
    contexto (clique-direito) é a via suportada — ``setupContextMenu`` é
    delegado ao proxy pelo ViewProviderFeaturePython.
    """

    def setupContextMenu(self, vobj, menu):
        from PySide import QtGui

        from ..i18n import tr

        obj = vobj.Object
        accao = QtGui.QAction(
            tr("Ignore cut points (recalculate)"), menu)
        accao.setCheckable(True)
        accao.setChecked(bool(getattr(obj, "IgnorarCorte", False)))
        accao.triggered.connect(lambda: self._recalcula(obj))
        menu.addAction(accao)

    def _recalcula(self, obj):
        from ..objetos.tin import recalcula_ignorando_corte

        try:
            recalcula_ignorando_corte(
                obj, not bool(getattr(obj, "IgnorarCorte", False)))
        except Exception:
            pass


class ViewProviderPonto:
    """VP do Ponto: vértice picking-friendly e delete que sai do Model.

    ``onDelete`` (Del na árvore) remove a entrada correspondente do
    ``Model`` — a atribuição dispara a regeneração do kernel e da TIN a
    jusante; o objecto em si é removido pelo FreeCAD a seguir.
    """

    def __init__(self, vobj):
        vobj.Proxy = self
        self.Object = vobj.Object
        try:
            vobj.PointSize = 5.0
            vobj.PointColor = (0.85, 0.45, 0.1)
        except Exception:
            pass  # headless ou propriedade indisponível

    def attach(self, vobj):
        self.Object = vobj.Object

    def updateData(self, obj, prop):
        pass

    def onChanged(self, vobj, prop):
        pass

    def getIcon(self):
        import os

        return os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "resources", "icons", "ponto.svg")

    def onDelete(self, vobj, subElements):
        from ..objetos.ponto import remove_do_modelo

        try:
            remove_do_modelo(vobj.Object)
        except Exception:
            pass
        return True

    def delete(self, vobj):
        return True

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None


class ViewProviderPolilinha:
    """VP da Polilinha: traço com linhas e arcos sobre pontos do
    levantamento (o estilo é aplicado na criação do objecto)."""

    def __init__(self, vobj):
        vobj.Proxy = self
        self.Object = vobj.Object

    def attach(self, vobj):
        self.Object = vobj.Object

    def updateData(self, obj, prop):
        pass

    def onChanged(self, vobj, prop):
        pass

    def getIcon(self):
        import os

        return os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "resources", "icons", "polilinha.svg")

    def setupContextMenu(self, vobj, menu):
        from PySide import QtGui

        from ..i18n import tr

        obj = vobj.Object
        accao = QtGui.QAction(tr("Cut line"), menu)
        accao.setCheckable(True)
        accao.setChecked(bool(getattr(obj, "LinhaDeCorte", False)))
        accao.setToolTip(
            tr("Its points become cut points (Corte=True)"))
        accao.triggered.connect(lambda: self._alterna(obj))
        menu.addAction(accao)

    def _alterna(self, obj):
        try:
            obj.LinhaDeCorte = not bool(getattr(obj, "LinhaDeCorte", False))
            obj.Document.recompute()
        except Exception:
            pass

    def onDelete(self, vobj, subElements):
        # linha de corte: os seus pontos deixam de o ser (partilhados com
        # outras linhas mantêm-se); o FreeCAD limpa a ligação da pasta
        from ..objetos.polilinha import ao_apagar

        try:
            ao_apagar(vobj.Object)
        except Exception:
            pass
        return True

    def delete(self, vobj):
        return True

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None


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


class ViewProviderPerfil:
    """VP do Perfil: aninha as vistas 2D ligadas na árvore e arrasta-as
    no delete (com as suas etiquetas — sem órfãos)."""

    def __init__(self, vobj):
        vobj.Proxy = self
        self.Object = vobj.Object

    def attach(self, vobj):
        self.Object = vobj.Object

    def updateData(self, obj, prop):
        pass

    def onChanged(self, vobj, prop):
        pass

    def getIcon(self):
        import os

        return os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "resources", "icons", "perfil.svg")

    def claimChildren(self):
        obj = getattr(self, "Object", None)
        if obj is None:
            return []
        return [o for o in obj.Document.Objects
                if getattr(getattr(o, "Proxy", None), "Type", "")
                == "Topografia::VistaPerfil"
                and getattr(o, "Perfil", None) is not None
                and o.Perfil.Name == obj.Name]

    def onDelete(self, vobj, subElements):
        # Del sobre o Perfil arrasta as vistas ligadas (e as etiquetas
        # destas); o FreeCAD limpa o link das pastas a seguir
        from ..objetos.vista_perfil import limpar

        doc = vobj.Object.Document
        for vista in self.claimChildren():
            try:
                limpar(vista)
                doc.removeObject(vista.Name)
            except Exception:
                pass
        return True

    def delete(self, vobj):
        return True

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None


class ViewProviderVistaPerfil:
    """VP da VistaPerfil: folha deitada no plano XY cujos traços e
    rótulos são FILHOS Draft (aninhados na árvore; o delete arrasta-os)."""

    def __init__(self, vobj):
        vobj.Proxy = self
        self.Object = vobj.Object

    def attach(self, vobj):
        self.Object = vobj.Object

    def updateData(self, obj, prop):
        pass

    def onChanged(self, vobj, prop):
        pass

    def getIcon(self):
        import os

        return os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "resources", "icons", "perfil.svg")

    def claimChildren(self):
        obj = getattr(self, "Object", None)
        if obj is None:
            return []
        return list(getattr(obj, "Filhos", None) or [])

    def onDelete(self, vobj, subElements):
        # os filhos Draft são filhos de dados: saem com a folha
        from ..objetos.vista_perfil import limpar

        try:
            limpar(vobj.Object)
        except Exception:
            pass
        return True

    def delete(self, vobj):
        return True

    def __getstate__(self):
        return None

    def __setstate__(self, state):
        return None
