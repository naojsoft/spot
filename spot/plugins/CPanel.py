"""
CPanel.py -- Control Panel for SPOT tools

Plugin Type: Global
===================

``CPanel`` is a global plugin. Only one instance can be opened.

Usage
=====
``CPanel`` is the control panel for activating other SPOT plugins.

Requirements
============
python packages
---------------
matplotlib

naojsoft packages
-----------------
- ginga
- qplan
"""
import os

import json

# ginga
from ginga import GingaPlugin
from ginga.misc import Bunch

from spot.util.config import list_workspaces, get_workspace_layout_path
from spot.locale import _tr, get_plugin_doc


class CPanel(GingaPlugin.GlobalPlugin):
    """
    CPanel
    ======
    CPanel is the Control Panel for the SPOT application.

    Use CPanel to launch a new workspace, or to open SPOT planning plugins
    in a specific workspace.

    Creating a workspace
    --------------------
    To open a workspace, choose one from the editable drop-down box (it is
    populated with the workspaces found in ``$HOME/.spot/workspaces``) -- or
    type a new name into it -- and press the "Open Workspace" button to its
    right.  Workspace names must be unique.  If you leave the box empty, a
    workspace is created with a generic name.

    Select the opened workspace by selecting its tab in order to see and work
    with the plugins that will be opened there.

    Selecting a workspace to start a plugin
    ---------------------------------------
    Using the "Select Workspace" drop-down menu, choose an opened workspace
    in which you want to launch one of the SPOT planning plugins (note that
    the workspace must have been opened first using "Open Workspace").
    Then use the checkboxes below to start (check) or stop (uncheck) a plugin.

    You will almost always want to start the "SiteSelector" plugin, because it
    controls many of the aspects of the other plugins visible on the workspace.

    Hint: Minimizing plugins
    ------------------------
    Sometimes you want to start a plugin to use some of its features, but
    you may not be interested in looking at the plugin UI (good examples
    are the "SiteSelector", "PolarSky", and "SkyCam" plugins). In such cases
    you can start the plugin and then click on the UI minimization button
    in the plugin UI title bar to minimize the plugin and create space for
    other plugins.

    .. important:: Closing some plugins can cause other plugins to not work
                   as expected. For example, the SiteSelector plugin is
                   important as the source of time updates for almost all
                   the other plugins, and if you close it completely the time
                   tracker there may no longer trigger updates in those other
                   plugins. If in doubt, minimize a plugin instead of closing.

    Saving the workspace layout
    ---------------------------
    By pressing the "Save <wsname> layout" button, you will save the current
    size and position of the plugin windows you have opened in the given
    workspace, along with which plugins are currently running.  Each
    workspace's layout is saved separately, in
    ``$HOME/.spot/workspaces/<wsname>/workspace.json``.

    When you start up SPOT the next time and open a workspace with the same
    name, it will recreate the windows in their saved sizes and positions
    and restart the plugins that were running when you saved.
    """
    def __init__(self, fv):
        super().__init__(fv)

        # get preferences
        prefs = self.fv.get_preferences()
        self.settings = prefs.create_category('plugin_CPanel')
        #self.settings.add_defaults(targets_update_interval=60.0)
        self.settings.load(onError='silent')

        t_ = prefs.create_category('general')
        t_.set(scrollbars='auto')

        self.ws_dct = dict()
        self.count = 1
        self.fv.add_callback('delete-workspace', self.delete_workspace_cb)
        self.gui_up = False

    def build_gui(self, container):

        Widgets = self.fv.get_widget_classes()
        top = Widgets.VBox()
        top.set_border_width(4)

        captions = (("wsname", 'comboboxedit', "Open Workspace", 'button'),
                    ("Select Workspace:", 'label', 'sel_ws', 'combobox')
                    )

        w, b = Widgets.build_info(captions)
        self.w = b
        # populate the editable combo box with the existing workspaces; the
        # user can pick one or type a new name into it
        ws_names = list_workspaces()
        for name in ws_names:
            b.wsname.append_text(name)
        self._ws_choices = set(ws_names)
        b.wsname.set_tooltip(_tr("Select an existing workspace, or type a new name"))
        b.open_workspace.add_callback('activated', self.open_workspace_cb)
        b.open_workspace.set_tooltip(_tr("Open the selected or named workspace"))
        top.add_widget(w, stretch=0)

        b.sel_ws.set_tooltip(_tr("Select an opened workspace"))
        b.sel_ws.add_callback('activated', self.select_workspace_cb)

        scr = Widgets.ScrollArea()
        self.w.stk = Widgets.StackWidget()
        scr.set_widget(self.w.stk)
        top.add_widget(scr, stretch=1)

        #top.add_widget(Widgets.Label(''), stretch=1)

        btns = Widgets.HBox()
        btns.set_border_width(4)
        btns.set_spacing(3)

        #btn = Widgets.Button("Close")
        #btn.add_callback('activated', lambda w: self.close())
        #btns.add_widget(btn, stretch=0)
        btn = Widgets.Button(_tr("Help"))
        btn.add_callback('activated', lambda w: self.help())
        btns.add_widget(btn, stretch=0)
        btns.add_widget(Widgets.Label(''), stretch=1)

        top.add_widget(btns, stretch=0)

        container.add_widget(top, stretch=1)
        self.gui_up = True

    def close(self):
        self.fv.stop_global_plugin(str(self))
        return True

    def help(self):
        name, doc = get_plugin_doc(self)
        self.fv.help_text(name, doc, text_kind='rst', trim_pfx=4)

    def _plugin_sort_method(self, spec):
        index = spec.get('index', 9999)
        return index

    def start(self):
        self.fv.plugins.sort(key=self._plugin_sort_method)

    def stop(self):
        self.gui_up = False

    def recreate_channel(self, info, chname):
        channel = self.fv.add_channel(chname, workspace=info.workspace,
                                      num_images=1)
        channel.viewer.set_enter_focus(False)
        self._set_fit_on_resize(channel.viewer)
        channel.opmon.add_callback('activate-plugin', self.activate_cb,
                                   info.cb_dct)
        channel.opmon.add_callback('deactivate-plugin', self.deactivate_cb,
                                   info.cb_dct)
        if chname.endswith('_FIND'):
            channel.viewer.show_pan_mark(True, color='red')

    def open_workspace_cb(self, w):
        wsname = self.w.wsname.get_text().strip()
        wsname = wsname.replace("\n", '').replace(" ", "_")[:15]
        if len(wsname) == 0:
            wsname = "WS{}".format(self.count)
            self.count += 1
        if self.fv.ds.has_ws(wsname):
            self.fv.show_error(_tr("'{}' already exists; pick a new name").format(wsname))
            return
        ws = self.fv.add_workspace(wsname, 'mdi', inSpace='channels',
                                   use_toolbar=False)
        self.fv.init_workspace(ws)

        # make this (possibly new) workspace selectable in the combo box
        if wsname not in self._ws_choices:
            self._ws_choices.add(wsname)
            self.w.wsname.append_text(wsname)

        # plugins that were running when this workspace's layout was saved
        running_plugins = []

        path = get_workspace_layout_path(wsname)
        if os.path.exists(path):
            # if a saved configuration for this workspace exists, load it
            # so that windows will be created in the appropriate places
            with open(path, 'r') as in_f:
                try:
                    cfg_d = json.loads(in_f.read())
                    # set overall desktop size
                    self.fv.ds.set_ds_size(cfg_d['ds_wd'], cfg_d['ds_ht'])
                    # populate information to size and position titled children
                    ws.child_catalog = cfg_d['tabs']
                    # remember which plugins were running, to restart below
                    running_plugins = cfg_d.get('plugins', [])
                except Exception as e:
                    self.logger.error(f"Error reading workspace '{path}': {e}",
                                      exc_info=True)

        cb_dct = dict()

        # create targets channel
        chname_tgts = f"{wsname}_TGTS"
        ch_tgts = self.fv.add_channel(chname_tgts, workspace=wsname,
                                      num_images=1)
        ch_tgts.viewer.set_enter_focus(False)
        self._set_fit_on_resize(ch_tgts.viewer)
        ch_tgts.opmon.add_callback('activate-plugin', self.activate_cb, cb_dct)
        ch_tgts.opmon.add_callback('deactivate-plugin', self.deactivate_cb, cb_dct)

        # create finder channel
        chname_find = f"{wsname}_FIND"
        ch_find = self.fv.add_channel(chname_find, workspace=wsname,
                                      num_images=1)
        ch_find.viewer.set_enter_focus(False)
        self._set_fit_on_resize(ch_find.viewer)
        ch_find.opmon.add_callback('activate-plugin', self.activate_cb, cb_dct)
        ch_find.opmon.add_callback('deactivate-plugin', self.deactivate_cb, cb_dct)
        ch_find.viewer.show_pan_mark(True, color='red')

        Widgets = self.fv.get_widget_classes()
        vbox = Widgets.VBox()
        vbox.set_spacing(2)
        # plugins to (re)start once the workspace is fully set up
        to_start = []
        plugins = self.fv.get_plugins()
        for spec in plugins:
            if 'ch_sfx' in spec and spec.get('enabled', True):
                name = spec.menu
                chname = "{}{}".format(wsname, spec.ch_sfx)
                plname = spec.module
                cb = Widgets.CheckBox(name)
                cb_dct[plname] = cb
                vbox.add_widget(cb, stretch=0)
                cb.add_callback('activated', self.activate_plugin_cb,
                                wsname, plname, chname)
                if plname in running_plugins:
                    to_start.append((cb, plname, chname))

        hbox = Widgets.HBox()
        hbox.set_border_width(4)
        hbox.set_spacing(4)
        btn = Widgets.Button(_tr("Save {} layout").format(wsname))
        btn.add_callback('activated', self.save_ws_layout_cb, wsname)
        btn.set_tooltip(_tr("Save the size and position of workspace windows"))
        hbox.add_widget(btn, stretch=1)
        btn = Widgets.Button(_tr("Close workspace {}").format(wsname))
        btn.add_callback('activated', self.close_ws_cb, wsname)
        btn.set_tooltip(_tr("Close this workspace"))
        hbox.add_widget(btn, stretch=1)
        vbox.add_widget(hbox, stretch=0)

        self.w.stk.add_widget(vbox)
        self.ws_dct[wsname] = Bunch.Bunch(ws=ws, workspace=wsname,
                                          child=vbox, cb_dct=cb_dct)

        self.w.sel_ws.append_text(wsname)
        self.w.sel_ws.set_text(wsname)
        index = self.w.stk.index_of(vbox)
        self.w.stk.set_index(index)
        self.fv.ds.raise_tab(wsname)

        # restart the plugins that were running when the layout was saved.
        # to_start preserves plugin spec order, so dependencies (e.g.
        # SiteSelector, the time source) come up before the others.
        for cb, plname, chname in to_start:
            self.activate_plugin_cb(cb, True, wsname, plname, chname)

    def _set_fit_on_resize(self, viewer):
        # make the graphic resize to fit the window if we resize the viewer.
        # NOTE: don't call zoom_fit() from a 'configure' callback instead:
        # 'auto' scrollbars that appear or disappear also cause that
        # callback, and it would undo the user's zoom
        viewer.get_settings().set(zoom_fit_on_resize=True)

    def select_workspace_cb(self, w, idx):
        wsname = w.get_text()
        info = self.ws_dct[wsname]
        index = self.w.stk.index_of(info.child)
        self.w.stk.set_index(index)
        self.fv.ds.raise_tab(wsname)

    def delete_workspace_cb(self, fv, ws):
        wsname = ws.name
        if wsname in self.ws_dct:
            info = self.ws_dct[wsname]
            del self.ws_dct[wsname]
            if self.gui_up:
                self.w.stk.remove(info.child)
                self.w.sel_ws.clear()
                wsnames = list(self.ws_dct.keys())
                for name in wsnames:
                    self.w.sel_ws.append_text(name)
                if len(wsnames) > 0:
                    self.select_workspace_cb(self.w.sel_ws, 0)

    def activate_plugin_cb(self, w, tf, wsname, plname, chname):
        info = self.ws_dct[wsname]
        if not self.fv.has_channel(chname):
            self.recreate_channel(info, chname)
        channel = self.fv.get_channel(chname)
        opmon = channel.opmon
        if tf:
            self.logger.info(f"activate {plname} in workspace {wsname}")
            # start plugin
            if not opmon.is_active(plname):
                opmon.start_plugin_future(chname, plname, None,
                                          wsname=info.workspace)
        else:
            self.logger.info(f"deactivate {plname} in workspace {wsname}")
            if opmon.is_active(plname):
                opmon.deactivate(plname)

    def activate_cb(self, pl_mgr, bnch, cb_dct):
        p_info = bnch['pInfo']
        if p_info.name in cb_dct:
            cb_dct[p_info.name].set_state(True)

    def deactivate_cb(self, pl_mgr, bnch, cb_dct):
        p_info = bnch['pInfo']
        if p_info.name in cb_dct:
            cb_dct[p_info.name].set_state(False)

    def save_ws_layout_cb(self, w, wsname):
        self.logger.info(f"save_ws_layout_cb called for wsname={wsname}")
        try:
            ws = self.fv.ds.get_ws(wsname)
            cfg_d = ws.get_configuration()
            wd, ht = self.fv.ds.get_ds_size()
            cfg_d.update(dict(ds_wd=wd, ds_ht=ht))
            # record which plugins are currently running so they can be
            # restarted when this workspace is reopened
            info = self.ws_dct.get(wsname)
            if info is not None:
                cfg_d['plugins'] = [plname for plname, cb
                                    in info.cb_dct.items() if cb.get_state()]
            path = get_workspace_layout_path(wsname)
            self.logger.info(f"saving workspace layout to: {path}")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w') as out_f:
                out_f.write(json.dumps(cfg_d, indent=4))
            self.fv.show_status(_tr("Workspace positions saved for {}").format(wsname))
            # in-situ (browser) the home dir is backed by IndexedDB; ask the
            # shell to flush it so the layout survives a reload.  No-op on
            # backends that don't provide the hook.
            persist = getattr(self.fv, 'persist_config', None)
            if persist is not None:
                persist()

        except Exception as e:
            errmsg = _tr("Error saving workspace {}: {}").format(wsname, e)
            self.logger.error(errmsg, exc_info=True)
            self.fv.show_error(errmsg)

    def close_ws_cb(self, w, wsname):
        ws = self.fv.ds.get_ws(wsname)
        self.fv.workspace_closed_cb(ws)

    def __str__(self):
        return 'cpanel'
