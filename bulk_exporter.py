"""
Bulk Model Exporter - Maya Plug-in
===================================

Exports each selected top-level object/group as its own individual file
(FBX and/or GLB) instead of exporting one at a time by hand.

Author:    Tkclef Theonel
GitHub:    https://github.com/tkclef
Email:     tkclefofficial@gmail.com
Copyright: (c) 2026 Tkclef Theonel. All rights reserved.

INSTALL
-------
1. Copy BOTH this file and "bulkExporter_32.png" into your Maya plug-ins
   folder, e.g.:
     Windows: Documents\\maya\\<version>\\plug-ins\\
     macOS:   ~/Library/Preferences/Autodesk/maya/<version>/plug-ins/
     Linux:   ~/maya/<version>/plug-ins/
   (Create the "plug-ins" folder if it doesn't already exist. The icon
   must sit in the same folder as this .py file - it's loaded by full
   path, so no extra icon-path setup is required.)
2. In Maya: Windows > Settings/Preferences > Plug-in Manager
3. Find "bulk_exporter.py" in the list, check "Loaded"
   (and "Auto Load" if you want it available every time you open Maya).
4. Two things appear automatically:
     - A "Pipeline Tools > Bulk Model Exporter..." menu in the main menu bar
     - A clickable icon on your CURRENT shelf tab
   Click either one to open the tool. If the shelf icon doesn't appear
   (rare, depends on Maya's UI state when the plugin loads), just switch
   to the shelf tab you want it on and reload the plugin once from the
   Plug-in Manager (uncheck then recheck "Loaded").

GLB EXPORT - READ THIS FIRST
----------------------------
Maya does not ship with a native GLB/glTF exporter. This tool exports
FBX using Maya's built-in FBX plugin, then converts that FBX to GLB
using the free, open-source FBX2glTF command-line converter:

    https://github.com/facebookincubator/FBX2glTF/releases

Download the executable for your OS, then point the tool at it once
using the "FBX2glTF path" field in the UI (only visible when GLB is
checked) - it's remembered between sessions. If you only ever export
FBX, you don't need this at all.
"""

import os
import subprocess

import maya.cmds as cmds
import maya.mel as mel

try:
    import maya.OpenMayaMPx as OpenMayaMPx
except ImportError:  # pragma: no cover - not available outside Maya
    OpenMayaMPx = None


__author__ = "Tkclef Theonel"
__github__ = "https://github.com/tkclef"
__email__ = "tkclefofficial@gmail.com"
__copyright__ = "Copyright (c) 2026 Tkclef Theonel. All rights reserved."
__version__ = "1.0.0"

MENU_NAME = "bulkExporterPipelineMenu"
WINDOW_NAME = "bulkExporterWin"
OPTVAR_OUTDIR = "bulkExporter_outDir"
OPTVAR_CONVERTER = "bulkExporter_fbx2gltfPath"
SHELF_BUTTON_LABEL = "BulkExport"
ICON_FILENAME = "bulkExporter_32.png"


def _icon_path():
    """Full path to the shelf icon, which must sit next to this .py file."""
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, ICON_FILENAME)
    return path if os.path.isfile(path) else ""


# ══════════════════════════════════════════════════════════════════════
# Core export logic (kept separate from the UI so it can be reused/tested
# from the Script Editor without opening the window)
# ══════════════════════════════════════════════════════════════════════

def _ensure_fbx_plugin_loaded():
    if not cmds.pluginInfo("fbxmaya", query=True, loaded=True):
        try:
            cmds.loadPlugin("fbxmaya")
        except Exception as exc:
            raise RuntimeError("Could not load Maya's built-in FBX plugin (fbxmaya): %s" % exc)


def sanitize_filename(node_name):
    """Turns a Maya long/short name into a safe file name."""
    short = node_name.split("|")[-1]
    return short.replace(":", "_")


def export_node_to_fbx(node, filepath):
    """Selects `node` plus its full hierarchy and exports it to `filepath` as FBX."""
    _ensure_fbx_plugin_loaded()
    cmds.select(node, replace=True, hierarchy=True)

    # Reset export options each time so settings don't leak between exports
    mel.eval("FBXResetExport")
    mel.eval("FBXExportInAscii -v false")
    mel.eval("FBXExportSmoothingGroups -v true")
    mel.eval("FBXExportInputConnections -v false")

    safe_path = filepath.replace("\\", "/")
    mel.eval('FBXExport -f "%s" -s' % safe_path)


def convert_fbx_to_glb(fbx_path, glb_path, converter_exe):
    """Runs the external FBX2glTF tool to convert an exported FBX into a GLB."""
    if not converter_exe or not os.path.isfile(converter_exe):
        raise RuntimeError(
            "FBX2glTF executable not found or not set. Set its path in the "
            "UI first. Download it from:\n"
            "https://github.com/facebookincubator/FBX2glTF/releases"
        )
    out_no_ext = os.path.splitext(glb_path)[0]
    cmd = [converter_exe, "--binary", "-i", fbx_path, "-o", out_no_ext]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError("FBX2glTF failed:\n%s" % (result.stderr or result.stdout))


def run_bulk_export(nodes, out_dir, do_fbx, do_glb, converter_exe, log_fn):
    """Exports every node in `nodes` as its own FBX and/or GLB file into `out_dir`."""
    if not nodes:
        log_fn("Nothing to export - the list is empty.")
        return
    if not out_dir or not os.path.isdir(out_dir):
        log_fn("Please choose a valid output folder first.")
        return
    if not do_fbx and not do_glb:
        log_fn("Select at least one export format (FBX and/or GLB).")
        return

    original_selection = cmds.ls(selection=True, long=True) or []
    total = len(nodes)
    cmds.progressWindow(
        title="Bulk Export",
        progress=0,
        status="Starting...",
        isInterruptable=True,
        maxValue=total,
    )

    exported, failed = 0, []
    try:
        for i, node in enumerate(nodes):
            if cmds.progressWindow(query=True, isCancelled=True):
                log_fn("Cancelled by user.")
                break
            if not cmds.objExists(node):
                failed.append((node, "no longer exists in the scene"))
                continue

            name = sanitize_filename(node)
            cmds.progressWindow(
                edit=True,
                progress=i,
                status="Exporting %s (%d/%d)" % (name, i + 1, total),
            )

            fbx_path = os.path.join(out_dir, name + ".fbx").replace("\\", "/")
            try:
                export_node_to_fbx(node, fbx_path)

                if do_glb:
                    glb_path = os.path.join(out_dir, name + ".glb").replace("\\", "/")
                    convert_fbx_to_glb(fbx_path, glb_path, converter_exe)
                    if not do_fbx:
                        # Only GLB was requested - remove the intermediate FBX
                        try:
                            os.remove(fbx_path)
                        except OSError:
                            pass

                exported += 1
                log_fn("Exported: %s" % name)
            except Exception as exc:
                failed.append((node, str(exc)))
                log_fn("FAILED: %s -> %s" % (name, exc))
    finally:
        cmds.progressWindow(endProgress=True)
        if original_selection:
            cmds.select(original_selection, replace=True)
        else:
            cmds.select(clear=True)

    log_fn("---")
    log_fn("Done. %d exported, %d failed." % (exported, len(failed)))
    if failed:
        for n, reason in failed:
            log_fn("  - %s : %s" % (n, reason))


# ══════════════════════════════════════════════════════════════════════
# UI
# ══════════════════════════════════════════════════════════════════════

class BulkExporterUI(object):
    _instance = None

    def __init__(self):
        self.nodes = []  # long names of objects/groups queued for export

    @classmethod
    def show(cls):
        if cls._instance is None:
            cls._instance = BulkExporterUI()
        cls._instance._build()

    # ── window construction ─────────────────────────────────────────────
    def _build(self):
        if cmds.window(WINDOW_NAME, exists=True):
            cmds.deleteUI(WINDOW_NAME)

        cmds.window(WINDOW_NAME, title="Bulk Model Exporter", widthHeight=(430, 560), sizeable=True)
        main = cmds.columnLayout(adjustableColumn=True, rowSpacing=6)
        cmds.paneLayout(width=410)
        cmds.setParent(main)

        cmds.text(label="Selected objects/groups queued for export (one file each):", align="left")
        self.list_ctrl = cmds.textScrollList(numberOfRows=10, allowMultiSelection=True, height=170)

        cmds.rowLayout(numberOfColumns=3, columnWidth3=(135, 135, 135), columnAlign3=("center", "center", "center"))
        cmds.button(label="Add Selected", command=lambda *_: self._add_selected())
        cmds.button(label="Remove Selected", command=lambda *_: self._remove_selected())
        cmds.button(label="Clear List", command=lambda *_: self._clear_list())
        cmds.setParent(main)

        cmds.separator(height=10, style="in")

        cmds.text(label="Export format(s):", align="left")
        cmds.rowLayout(numberOfColumns=2, columnWidth2=(120, 120))
        self.fbx_cb = cmds.checkBox(label="FBX", value=True)
        self.glb_cb = cmds.checkBox(label="GLB", value=False, changeCommand=lambda *_: self._toggle_converter_field())
        cmds.setParent(main)

        cmds.separator(height=10, style="in")

        cmds.text(label="Output folder:", align="left")
        cmds.rowLayout(numberOfColumns=2, columnWidth2=(330, 80), adjustableColumn=1)
        saved_out = cmds.optionVar(query=OPTVAR_OUTDIR) if cmds.optionVar(exists=OPTVAR_OUTDIR) else ""
        self.out_field = cmds.textField(text=saved_out)
        cmds.button(label="Browse...", command=lambda *_: self._browse_outdir())
        cmds.setParent(main)

        self.converter_label = cmds.text(label="FBX2glTF.exe path (only needed for GLB):", align="left", visible=False)
        self.converter_row = cmds.rowLayout(numberOfColumns=2, columnWidth2=(330, 80), adjustableColumn=1)
        saved_conv = cmds.optionVar(query=OPTVAR_CONVERTER) if cmds.optionVar(exists=OPTVAR_CONVERTER) else ""
        self.converter_field = cmds.textField(text=saved_conv)
        cmds.button(label="Browse...", command=lambda *_: self._browse_converter())
        cmds.setParent(main)
        cmds.control(self.converter_row, edit=True, visible=False)

        cmds.separator(height=14, style="in")

        cmds.button(label="Export All", height=38, backgroundColor=(0.30, 0.60, 0.30),
                    command=lambda *_: self._do_export())

        cmds.text(label="Log:", align="left")
        self.log_field = cmds.scrollField(editable=False, wordWrap=True, height=150)

        cmds.showWindow(WINDOW_NAME)
        self._toggle_converter_field()

    # ── list management ─────────────────────────────────────────────────
    def _add_selected(self):
        sel = cmds.ls(selection=True, long=True) or []
        if not sel:
            self._log("Nothing selected in the scene.")
            return
        added = 0
        for node in sel:
            if node not in self.nodes:
                self.nodes.append(node)
                added += 1
        self._refresh_list()
        self._log("Added %d object(s). %d total queued." % (added, len(self.nodes)))

    def _refresh_list(self):
        cmds.textScrollList(self.list_ctrl, edit=True, removeAll=True)
        for node in self.nodes:
            cmds.textScrollList(self.list_ctrl, edit=True, append=node.split("|")[-1])

    def _remove_selected(self):
        picked = cmds.textScrollList(self.list_ctrl, query=True, selectItem=True) or []
        if not picked:
            return
        to_remove = set()
        for item in picked:
            for idx, node in enumerate(self.nodes):
                if idx in to_remove:
                    continue
                if node.split("|")[-1] == item:
                    to_remove.add(idx)
                    break
        self.nodes = [n for idx, n in enumerate(self.nodes) if idx not in to_remove]
        self._refresh_list()

    def _clear_list(self):
        self.nodes = []
        self._refresh_list()

    # ── file/folder pickers ──────────────────────────────────────────────
    def _browse_outdir(self):
        result = cmds.fileDialog2(fileMode=3, caption="Choose Output Folder")
        if result:
            path = result[0]
            cmds.textField(self.out_field, edit=True, text=path)
            cmds.optionVar(stringValue=(OPTVAR_OUTDIR, path))

    def _browse_converter(self):
        result = cmds.fileDialog2(fileMode=1, caption="Locate FBX2glTF executable")
        if result:
            path = result[0]
            cmds.textField(self.converter_field, edit=True, text=path)
            cmds.optionVar(stringValue=(OPTVAR_CONVERTER, path))

    def _toggle_converter_field(self):
        show = cmds.checkBox(self.glb_cb, query=True, value=True)
        cmds.control(self.converter_label, edit=True, visible=show)
        cmds.control(self.converter_row, edit=True, visible=show)

    # ── export ────────────────────────────────────────────────────────────
    def _do_export(self):
        out_dir = cmds.textField(self.out_field, query=True, text=True).strip()
        converter = cmds.textField(self.converter_field, query=True, text=True).strip()
        do_fbx = cmds.checkBox(self.fbx_cb, query=True, value=True)
        do_glb = cmds.checkBox(self.glb_cb, query=True, value=True)

        if out_dir:
            cmds.optionVar(stringValue=(OPTVAR_OUTDIR, out_dir))
        if converter:
            cmds.optionVar(stringValue=(OPTVAR_CONVERTER, converter))

        cmds.scrollField(self.log_field, edit=True, clear=True)
        run_bulk_export(list(self.nodes), out_dir, do_fbx, do_glb, converter, self._log)

    def _log(self, msg):
        cmds.scrollField(self.log_field, edit=True, insertText=msg + "\n")
        cmds.scrollField(self.log_field, edit=True, insertionPosition=1)


# ══════════════════════════════════════════════════════════════════════
# Plug-in registration
# ══════════════════════════════════════════════════════════════════════

def _create_menu():
    if cmds.menu(MENU_NAME, exists=True):
        cmds.deleteUI(MENU_NAME)
    main_window = mel.eval("$temp1 = $gMainWindow;")
    cmds.menu(MENU_NAME, parent=main_window, label="Pipeline Tools", tearOff=True)
    cmds.menuItem(label="Bulk Model Exporter...", parent=MENU_NAME, command=lambda *_: BulkExporterUI.show())
    cmds.menuItem(divider=True, parent=MENU_NAME)
    cmds.menuItem(label="About Bulk Model Exporter...", parent=MENU_NAME, command=lambda *_: _show_about())


def _show_about():
    cmds.confirmDialog(
        title="About Bulk Model Exporter",
        message=(
            "Bulk Model Exporter  v%s\n\n"
            "Developer: %s\n"
            "GitHub:    %s\n"
            "Email:     %s\n\n"
            "%s"
        ) % (__version__, __author__, __github__, __email__, __copyright__),
        button=["OK"],
        defaultButton="OK",
    )


def _remove_menu():
    if cmds.window(WINDOW_NAME, exists=True):
        cmds.deleteUI(WINDOW_NAME)
    if cmds.menu(MENU_NAME, exists=True):
        cmds.deleteUI(MENU_NAME)


def _create_shelf_button():
    """Adds a clickable icon to the current shelf tab. Safe to call more than
    once - it won't add a duplicate if one is already there."""
    try:
        top_shelf = mel.eval("$tmpVar = $gShelfTopLevel;")
        current_shelf = cmds.tabLayout(top_shelf, query=True, selectTab=True)
    except Exception as exc:
        cmds.warning("Bulk Exporter: could not find the active shelf (%s). "
                     "Use the Pipeline Tools menu instead, or add the button "
                     "manually - see the header comment in this file." % exc)
        return

    existing = cmds.shelfLayout(current_shelf, query=True, childArray=True) or []
    for btn in existing:
        if cmds.shelfButton(btn, exists=True):
            if cmds.shelfButton(btn, query=True, label=True) == SHELF_BUTTON_LABEL:
                return  # already there

    icon = _icon_path()
    cmds.shelfButton(
        parent=current_shelf,
        label=SHELF_BUTTON_LABEL,
        annotation="Open Bulk Model Exporter  |  by %s (%s)" % (__author__, __github__),
        image=icon or "commandButton.png",
        image1=icon or "commandButton.png",
        imageOverlayLabel="EXP",
        command=(
            "import maya.cmds as cmds\n"
            "import sys\n"
            "try:\n"
            "    import bulk_exporter\n"
            "    if 'bulk_exporter' in sys.modules:\n"
            "        import importlib\n"
            "        importlib.reload(bulk_exporter)\n"
            "    bulk_exporter.BulkExporterUI.show()\n"
            "except ImportError:\n"
            "    cmds.warning('Bulk Exporter plugin is not loaded - check the Plug-in Manager.')"
        ),
        sourceType="python",
    )


def _remove_shelf_button():
    try:
        top_shelf = mel.eval("$tmpVar = $gShelfTopLevel;")
        current_shelf = cmds.tabLayout(top_shelf, query=True, selectTab=True)
    except Exception:
        return
    for btn in cmds.shelfLayout(current_shelf, query=True, childArray=True) or []:
        if cmds.shelfButton(btn, exists=True) and \
                cmds.shelfButton(btn, query=True, label=True) == SHELF_BUTTON_LABEL:
            cmds.deleteUI(btn)


def initializePlugin(mobject):
    if OpenMayaMPx is not None:
        plugin_fn = OpenMayaMPx.MFnPlugin(mobject, __author__, __version__, "Any")
    _create_menu()
    _create_shelf_button()


def uninitializePlugin(mobject):
    _remove_menu()
    _remove_shelf_button()
    if OpenMayaMPx is not None:
        plugin_fn = OpenMayaMPx.MFnPlugin(mobject)
