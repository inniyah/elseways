#!/usr/bin/env python3
"""A panel for Harmos, outside the game, for another monitor: the game's
console, its variables, and its maps, built from Tiled and loaded.

    ./harmos.sh --control
    python3 tools/control/panel.py [--port PORT] [--host HOST] [--root DIR]

  Console    what the game says, and a line to type CubeScript into
             (history with up and down, names completed)
  Variables  every variable, by name, with its value, range and whether it
             is saved; edit a value in the table or with the slider below,
             and it changes in the game; what the game changes shows here
  Maps       the maps there are (load one), and the levels drawn in Tiled
             (tools/tiled/*.tmx): build one with its tool, and load it
  Debug      the game's debug actions (config/dev.cfg and the game's own),
             by group, each with its key: load the map again, screenshots,
             pause, the hour of the day...
  Meter      how long each phase of a frame takes, as a tree: input, the
             world (entities, actors: events, thinking by type, applying),
             render... average and worst frame of the last half second.
             The game times them only while this tab is shown

It waits for the game, and connects again if the game goes and comes back.
ROOT is the repository (where the maps are written), by default the one
this panel is in. Needs PySide6 (pip install PySide6-Essentials).
"""

import argparse
import concurrent.futures
import html
import os
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harmos_control as hc

from PySide6.QtCore import QObject, QProcess, QSortFilterProxyModel, QStringListModel, Qt, Signal
from PySide6.QtGui import QColor, QFont, QStandardItem, QStandardItemModel, QTextCursor
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QCompleter, QDoubleSpinBox,
                               QTreeWidget, QTreeWidgetItem,
                               QGridLayout, QGroupBox, QHBoxLayout, QScrollArea, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMainWindow, QPlainTextEdit, QPushButton, QSlider, QSplitter,
                               QTableView, QTabWidget, QTextEdit, QVBoxLayout, QWidget)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
KIND_COLOURS = {"error": "#e05050", "warn": "#d0a030", "debug": "#808080", "echo": "#50b0c0"}


class Game(QObject):
    """The connection to the game, for Qt: it connects (and again, when the
    game comes back), runs requests one after another in a thread of its
    own, and gives the answers and the game's events as signals, on the
    window's thread."""

    connected = Signal(dict)        # the game's hello
    disconnected = Signal()
    event = Signal(dict)
    answered = Signal(object, object)   # callback, result (or a ControlError)

    def __init__(self, host, port):
        super().__init__()
        self.host, self.port = host, port
        self.client = None
        self.pool = concurrent.futures.ThreadPoolExecutor(1)
        self.answered.connect(lambda cb, r: cb(r) if cb else None)
        self.wake = threading.Event()
        threading.Thread(target=self._keep, daemon=True).start()

    def _keep(self):
        while True:
            if not (self.client and self.client.connected):
                try:
                    c = hc.Client(self.host, self.port).connect()
                except (OSError, hc.ControlError):
                    time.sleep(1)
                    continue
                c.on_close = self._closed
                c.subscribe(["console", "var", "map"], self.event.emit)
                self.client = c
                self.connected.emit(c.hello)
            self.wake.wait(1)
            self.wake.clear()

    def _closed(self):
        self.disconnected.emit()
        self.wake.set()

    @property
    def up(self):
        return bool(self.client and self.client.connected)

    def call(self, fn, callback=None):
        """fn(client) in the requests' thread; callback(result) back here.
        A ControlError (or the game being away) comes as the result."""
        def run():
            try:
                if not self.up:
                    raise hc.ControlError("the game isn't connected")
                r = fn(self.client)
            except hc.ControlError as e:
                r = e
            self.answered.emit(callback, r)
        self.pool.submit(run)

    def exec(self, code, callback=None):
        self.call(lambda c: c.exec(code), callback)


class ConsoleTab(QWidget):
    def __init__(self, game):
        super().__init__()
        self.game = game
        self.log = QTextEdit(readOnly=True)
        self.log.setFont(QFont("monospace"))
        self.log.document().setMaximumBlockCount(5000)
        self.line = QLineEdit(placeholderText="CubeScript: map county, camsmooth 250, luacall ...")
        self.line.setFont(QFont("monospace"))
        self.line.returnPressed.connect(self.run)
        self.line.installEventFilter(self)
        self.names = QStringListModel()
        comp = QCompleter(self.names, self)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        self.line.setCompleter(comp)
        self.history, self.pos = [], 0
        lay = QVBoxLayout(self)
        lay.addWidget(self.log)
        lay.addWidget(self.line)
        game.event.connect(self.on_event)

    def add(self, text, kind=None):
        colour = KIND_COLOURS.get(kind)
        t = html.escape(text)
        self.log.append('<span style="color:%s">%s</span>' % (colour, t) if colour else t)
        self.log.moveCursor(QTextCursor.End)

    def on_event(self, ev):
        if ev.get("event") == "console":
            self.add(ev.get("text", ""), ev.get("kind"))

    def run(self):
        code = self.line.text().strip()
        if not code:
            return
        self.history.append(code)
        self.pos = len(self.history)
        self.line.clear()
        self.add("> " + code, "debug")

        def done(r):
            if isinstance(r, Exception):
                self.add("-- %s" % r, "error")
            elif r.result:
                self.add("= " + r.result)
        self.game.exec(code, done)

    def eventFilter(self, obj, ev):
        if obj is self.line and ev.type() == ev.Type.KeyPress and ev.key() in (Qt.Key_Up, Qt.Key_Down):
            if self.line.completer().popup().isVisible():
                return False
            self.pos = max(0, min(len(self.history), self.pos + (-1 if ev.key() == Qt.Key_Up else 1)))
            self.line.setText(self.history[self.pos] if self.pos < len(self.history) else "")
            return True
        return super().eventFilter(obj, ev)


NAME, VALUE, RANGE, FLAGS = range(4)


class VarFilter(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.text = ""
        self.only_saved = False
        self.hide_readonly = True

    def filterAcceptsRow(self, row, parent):
        m = self.sourceModel()
        info = m.item(row, NAME).data(Qt.UserRole)
        if self.text and self.text not in info["name"].lower():
            return False
        if self.only_saved and not info.get("persist"):
            return False
        if self.hide_readonly and info.get("readonly"):
            return False
        return True


class VariablesTab(QWidget):
    def __init__(self, game):
        super().__init__()
        self.game = game
        self.rows = {}
        self.setting = False
        self.model = QStandardItemModel(0, 4)
        self.model.setHorizontalHeaderLabels(["Name", "Value", "Range", ""])
        self.model.itemChanged.connect(self.edited)
        self.proxy = VarFilter()
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortCaseSensitivity(Qt.CaseInsensitive)

        self.search = QLineEdit(placeholderText="Search")
        self.search.textChanged.connect(self.refilter)
        self.saved = QCheckBox("Only saved")
        self.saved.toggled.connect(self.refilter)
        self.readonly = QCheckBox("Read-only too")
        self.readonly.toggled.connect(self.refilter)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(NAME, Qt.AscendingOrder)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(NAME, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(VALUE, QHeaderView.Stretch)
        self.table.selectionModel().currentRowChanged.connect(self.selected)

        # the selected variable, with a slider
        self.label = QLabel("")
        self.slider = QSlider(Qt.Horizontal)
        self.slider.valueChanged.connect(self.slid)
        self.spin = QDoubleSpinBox()
        self.spin.setDecimals(3)
        self.spin.setKeyboardTracking(False)
        self.spin.valueChanged.connect(self.spun)
        self.current = None

        top = QHBoxLayout()
        top.addWidget(self.search)
        top.addWidget(self.saved)
        top.addWidget(self.readonly)
        bottom = QHBoxLayout()
        bottom.addWidget(self.label)
        bottom.addWidget(self.slider, 1)
        bottom.addWidget(self.spin)
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.table)
        lay.addLayout(bottom)
        self.show_editor(None)
        game.connected.connect(lambda hello: self.load())
        game.event.connect(self.on_event)

    def refilter(self):
        self.proxy.text = self.search.text().strip().lower()
        self.proxy.only_saved = self.saved.isChecked()
        self.proxy.hide_readonly = not self.readonly.isChecked()
        self.proxy.invalidateFilter()

    def load(self):
        self.game.call(lambda c: c.list("vars", values=True), self.loaded)

    def loaded(self, items):
        if isinstance(items, Exception):
            return
        self.setting = True
        self.model.removeRows(0, self.model.rowCount())
        self.rows = {}
        for info in items:
            name = QStandardItem(info["name"])
            name.setEditable(False)
            name.setData(info, Qt.UserRole)
            value = QStandardItem(self.text(info))
            value.setEditable(not info.get("readonly"))
            rng = QStandardItem("%s .. %s" % (self.num(info, info["min"]), self.num(info, info["max"]))
                                if "min" in info else "")
            rng.setEditable(False)
            flags = QStandardItem(" ".join(f for f in ("saved", "map", "read-only")
                                           if info.get({"saved": "persist", "map": "mapvar", "read-only": "readonly"}[f])))
            flags.setEditable(False)
            if info.get("readonly"):
                for it in (name, value, rng, flags):
                    it.setForeground(QColor("#888888"))
            self.model.appendRow([name, value, rng, flags])
            self.rows[info["name"]] = name
        self.setting = False
        self.refilter()

    @staticmethod
    def num(info, v):
        if info["type"] == "int" and info.get("hex"):
            return "0x%06X" % int(v)
        if info["type"] == "float":
            return "%g" % v
        return str(int(v)) if isinstance(v, (int, float)) else str(v)

    def text(self, info):
        v = info.get("value")
        return v if info["type"] == "string" else self.num(info, v)

    def update(self, name, value):
        item = self.rows.get(name)
        if not item:
            return
        info = dict(item.data(Qt.UserRole), value=value)
        self.setting = True
        item.setData(info, Qt.UserRole)
        self.model.item(item.row(), VALUE).setText(self.text(info))
        self.setting = False
        if self.current and self.current["name"] == name and not self.slider.isSliderDown():
            self.show_editor(info)

    def on_event(self, ev):
        if ev.get("event") == "var":
            self.update(ev["name"], ev.get("value"))

    def edited(self, item):
        if self.setting or item.column() != VALUE:
            return
        info = self.model.item(item.row(), NAME).data(Qt.UserRole)
        text = item.text().strip()
        value = text
        if info["type"] in ("int", "float"):
            try:
                value = int(text, 0) if info["type"] == "int" else float(text)
            except ValueError:
                self.update(info["name"], info.get("value"))
                return
        self.set(info["name"], value)

    def set(self, name, value):
        def done(r):
            if isinstance(r, Exception):
                return
            self.update(r["name"], r.get("value"))
        self.game.call(lambda c: c.set(name, value), done)

    def selected(self, cur, prev):
        if not cur.isValid():
            self.show_editor(None)
            return
        src = self.proxy.mapToSource(cur)
        self.show_editor(self.model.item(src.row(), NAME).data(Qt.UserRole))

    def show_editor(self, info):
        """The slider for a number with a range of its own (not a colour)."""
        self.current = info
        numeric = bool(info and info["type"] in ("int", "float") and not info.get("readonly")
                       and not info.get("hex") and "min" in info)
        self.label.setText(info["name"] if info else "")
        for w in (self.slider, self.spin):
            w.setVisible(numeric)
            w.blockSignals(True)
        if numeric:
            lo, hi, v = info["min"], info["max"], info["value"]
            self.steps = 1000 if info["type"] == "float" or hi - lo > 1000 else int(hi - lo)
            self.slider.setRange(0, max(1, self.steps))
            self.slider.setValue(round((v - lo) / (hi - lo) * self.steps) if hi > lo else 0)
            self.spin.setDecimals(3 if info["type"] == "float" else 0)
            self.spin.setRange(lo, hi)
            self.spin.setValue(v)
        for w in (self.slider, self.spin):
            w.blockSignals(False)

    def slid(self, pos):
        info = self.current
        if not info:
            return
        v = info["min"] + (info["max"] - info["min"]) * pos / max(1, self.steps)
        self.set(info["name"], int(round(v)) if info["type"] == "int" else v)

    def spun(self, v):
        info = self.current
        if info:
            self.set(info["name"], int(round(v)) if info["type"] == "int" else v)


def tmx_tool(path):
    """The tool that builds a level drawn in Tiled, and the map's name: a
    building has storey_N layers, a world map a terrain layer; the rest are
    levels seen from the side."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return None, None
    layers = [l.get("name", "") for l in root if l.tag in ("layer", "objectgroup")]
    if any(re.match(r"storey_\d+$", n) for n in layers):
        tool = "tiled_building.py"
    elif "terrain" in layers:
        tool = "tiled_world.py"
    else:
        tool = "tiled_side.py"
    name = os.path.splitext(os.path.basename(path))[0]
    props = root.find("properties")
    if props is not None:
        for p in props:
            if p.get("name") == "name" and p.get("value"):
                name = p.get("value")
    return tool, name


class MapsTab(QWidget):
    def __init__(self, game, root):
        super().__init__()
        self.game, self.root = game, root
        self.mapname = None
        self.maps = QListWidget()
        self.maps.itemDoubleClicked.connect(lambda it: self.load(it.text()))
        self.levels = QListWidget()
        self.levels.itemDoubleClicked.connect(lambda it: self.build(it, True))
        load = QPushButton("Load")
        load.clicked.connect(lambda: self.maps.currentItem() and self.load(self.maps.currentItem().text()))
        reload = QPushButton("Load again")
        reload.clicked.connect(lambda: self.mapname and self.load(self.mapname))
        refresh = QPushButton("Look again")
        refresh.clicked.connect(self.scan)
        build = QPushButton("Build")
        build.clicked.connect(lambda: self.levels.currentItem() and self.build(self.levels.currentItem(), False))
        buildload = QPushButton("Build and load")
        buildload.clicked.connect(lambda: self.levels.currentItem() and self.build(self.levels.currentItem(), True))
        self.out = QPlainTextEdit(readOnly=True)
        self.out.setFont(QFont("monospace"))
        self.out.setMaximumBlockCount(2000)
        self.current = QLabel("Map: -")

        left = QVBoxLayout()
        left.addWidget(QLabel("Maps (games/platformer/maps)"))
        left.addWidget(self.maps)
        row = QHBoxLayout()
        row.addWidget(load)
        row.addWidget(reload)
        row.addWidget(refresh)
        left.addLayout(row)
        right = QVBoxLayout()
        right.addWidget(QLabel("Levels drawn in Tiled (tools/tiled)"))
        right.addWidget(self.levels)
        row = QHBoxLayout()
        row.addWidget(build)
        row.addWidget(buildload)
        right.addLayout(row)
        lists = QWidget()
        h = QHBoxLayout(lists)
        h.setContentsMargins(0, 0, 0, 0)
        h.addLayout(left)
        h.addLayout(right)
        split = QSplitter(Qt.Vertical)
        split.addWidget(lists)
        split.addWidget(self.out)
        lay = QVBoxLayout(self)
        lay.addWidget(self.current)
        lay.addWidget(split)
        self.proc = None
        game.event.connect(self.on_event)
        game.connected.connect(lambda hello: self.game.exec("mapname", self.got_name))
        self.scan()

    def got_name(self, r):
        if not isinstance(r, Exception) and r.result:
            self.set_map(os.path.basename(r.result))

    def set_map(self, name):
        self.mapname = name
        self.current.setText("Map: " + name)

    def on_event(self, ev):
        if ev.get("event") == "map":
            self.set_map(ev["name"])

    def scan(self):
        names = set()
        for base in (self.root, os.path.expanduser("~/.harmos")):
            d = os.path.join(base, "games", "platformer", "maps")
            if os.path.isdir(d):
                names.update(os.path.splitext(f)[0] for f in os.listdir(d) if f.endswith(".ogz"))
        self.maps.clear()
        self.maps.addItems(sorted(names))
        self.levels.clear()
        d = os.path.join(self.root, "tools", "tiled")
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.endswith(".tmx"):
                    tool, name = tmx_tool(os.path.join(d, f))
                    it = QListWidgetItem("%s   (%s, %s)" % (f, name, tool.replace("tiled_", "").replace(".py", "")))
                    it.setData(Qt.UserRole, (os.path.join(d, f), tool, name))
                    self.levels.addItem(it)

    def load(self, name):
        self.out.appendPlainText("> map %s" % name)
        self.game.exec("map %s" % name, lambda r: isinstance(r, Exception) and self.out.appendPlainText("-- %s" % r))

    def build(self, item, then_load):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            self.out.appendPlainText("-- still building")
            return
        path, tool, name = item.data(Qt.UserRole)
        self.out.appendPlainText("> %s %s" % (tool, os.path.basename(path)))
        p = QProcess(self)
        p.setWorkingDirectory(self.root)
        p.setProcessChannelMode(QProcess.MergedChannels)
        p.readyReadStandardOutput.connect(lambda: self.out.appendPlainText(
            bytes(p.readAllStandardOutput()).decode("utf-8", "replace").rstrip()))

        def finished(code, status):
            if code == 0:
                self.out.appendPlainText("-- built %s" % name)
                self.scan()
                if then_load:
                    self.load(name)
            else:
                self.out.appendPlainText("-- %s failed (%d)" % (tool, code))
        p.finished.connect(finished)
        self.proc = p
        p.start(sys.executable, [os.path.join(self.root, "tools", tool), path, self.root])


class DebugTab(QWidget):
    """A button for each debug action, by group; the game's keys beside it.
    What an action writes to the console shows below."""

    GROUPS = ["map", "view", "time", "day"]

    def __init__(self, game):
        super().__init__()
        self.game = game
        self.inner = QWidget()
        self.grid = QVBoxLayout(self.inner)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.inner)
        self.out = QPlainTextEdit(readOnly=True)
        self.out.setFont(QFont("monospace"))
        self.out.setMaximumBlockCount(500)
        self.out.setMaximumHeight(140)
        again = QPushButton("Look again")
        again.clicked.connect(self.load)
        lay = QVBoxLayout(self)
        lay.addWidget(scroll)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(again)
        lay.addLayout(row)
        lay.addWidget(self.out)
        game.connected.connect(lambda hello: self.load())

    def load(self):
        self.game.call(lambda c: c.dev_list(), self.loaded)

    def loaded(self, items):
        if isinstance(items, Exception):
            return
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        groups = {}
        for a in items:
            groups.setdefault(a["group"], []).append(a)
        order = [g for g in self.GROUPS if g in groups] + sorted(g for g in groups if g not in self.GROUPS)
        for g in order:
            box = QGroupBox(g.capitalize())
            grid = QGridLayout(box)
            for i, a in enumerate(groups[g]):
                b = QPushButton(a["label"])
                b.setToolTip(a["name"])
                b.clicked.connect(lambda checked=False, n=a["name"]: self.run(n))
                keys = QLabel(", ".join(a["keys"]))
                keys.setStyleSheet("color: #888")
                grid.addWidget(b, i // 2, (i % 2) * 2)
                grid.addWidget(keys, i // 2, (i % 2) * 2 + 1)
            grid.setColumnStretch(1, 1)
            grid.setColumnStretch(3, 1)
            self.grid.addWidget(box)
        self.grid.addStretch(1)

    def run(self, name):
        def done(r):
            self.out.appendPlainText("> " + name)
            if isinstance(r, Exception):
                self.out.appendPlainText("-- %s" % r)
                return
            for line in r.output:
                self.out.appendPlainText(line)
            if not r.ok:
                self.out.appendPlainText("-- %s failed" % name)
        self.game.call(lambda c: c.dev_run(name), done)


class MeterTab(QWidget):
    """The meter (src/engine/meter.cpp): each phase of a frame, as a tree,
    with its average and worst time per frame in ms and how often it ran.
    Subscribed to only while shown: timing costs the game a little."""

    def __init__(self, game):
        super().__init__()
        self.game = game
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["phase", "avg ms", "max ms", "per frame", "% of frame"])
        self.tree.setRootIsDecorated(True)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.items = {}
        self.note = QLabel("")
        self.note.setStyleSheet("color: #888")
        lay = QVBoxLayout(self)
        lay.addWidget(self.tree)
        lay.addWidget(self.note)
        self.listening = False
        game.event.connect(self.on_event)
        game.connected.connect(lambda hello: self.listen(self.isVisible()))

    def listen(self, on):
        if not self.game.up:
            self.listening = False
            return
        op = (lambda c: c.subscribe(["meter"])) if on else (lambda c: c.unsubscribe(["meter"]))
        self.game.call(op)
        self.listening = on

    def showEvent(self, ev):
        self.listen(True)
        super().showEvent(ev)

    def hideEvent(self, ev):
        self.listen(False)
        super().hideEvent(ev)

    def on_event(self, ev):
        if ev.get("event") != "meter":
            return
        phases = ev.get("phases", [])
        frame = next((p["avg"] for p in phases if p["path"] == "frame"), 0) or 0
        seen = set()
        for p in phases:
            path = p["path"]
            seen.add(path)
            item = self.items.get(path)
            if item is None:
                parent = self.items.get(path.rsplit("/", 1)[0]) if "/" in path else None
                item = QTreeWidgetItem([path.rsplit("/", 1)[-1]])
                for col in range(1, 5):
                    item.setTextAlignment(col, Qt.AlignRight | Qt.AlignVCenter)
                (parent.addChild(item) if parent else self.tree.addTopLevelItem(item))
                item.setExpanded(True)
                self.items[path] = item
            item.setText(1, "%.2f" % p["avg"])
            item.setText(2, "%.2f" % p["max"])
            item.setText(3, ("%.1f" % p["calls"]) if path != "frame" else "")
            item.setText(4, ("%.0f%%" % (100 * p["avg"] / frame)) if frame and path != "frame" else "")
        if frame:
            self.note.setText("frame %.2f ms (%.0f fps); wait is the time spent waiting for the next frame" % (frame, 1000 / frame))


class Panel(QMainWindow):
    def __init__(self, game, root):
        super().__init__()
        self.game = game
        self.setWindowTitle("Harmos panel")
        self.console = ConsoleTab(game)
        self.vars = VariablesTab(game)
        self.maps = MapsTab(game, root)
        self.debug = DebugTab(game)
        self.meter = MeterTab(game)
        tabs = QTabWidget()
        tabs.addTab(self.console, "Console")
        tabs.addTab(self.vars, "Variables")
        tabs.addTab(self.maps, "Maps")
        tabs.addTab(self.debug, "Debug")
        tabs.addTab(self.meter, "Meter")
        self.setCentralWidget(tabs)
        self.resize(900, 700)
        # the view's mode, and the place in the map that says so
        # (viewmode, viewsite: see src/rpggame/rpgview.cpp)
        self.view = {"viewmode": "", "viewsite": ""}
        self.viewlabel = QLabel()
        self.viewlabel.setFont(QFont("monospace"))
        self.statusBar().addPermanentWidget(self.viewlabel)
        self.waiting()
        game.connected.connect(self.on_connected)
        game.disconnected.connect(self.waiting)
        game.event.connect(self.on_event)

    def show_view(self):
        mode, site = self.view["viewmode"], self.view["viewsite"]
        self.viewlabel.setText("view: %s%s" % (mode or "?", "  (%s)" % site if site else ""))

    def on_event(self, ev):
        if ev.get("event") == "var" and ev.get("name") in self.view:
            self.view[ev["name"]] = ev.get("value") or ""
            self.show_view()

    def waiting(self):
        self.statusBar().showMessage("Waiting for the game on %s:%d (start it with --control)"
                                     % (self.game.host, self.game.port))

    def on_connected(self, hello):
        self.statusBar().showMessage("Connected to %s %s (protocol %s)"
                                     % (hello.get("engine"), hello.get("version"), hello.get("protocol")))
        self.game.call(lambda c: sorted(i["name"] for i in c.list()),
                       lambda names: None if isinstance(names, Exception) else self.console.names.setStringList(names))
        def got_view(r):
            if isinstance(r, Exception):
                return
            self.view.update(r)
            self.show_view()
        self.game.call(lambda c: {n: c.get(n).get("value") or "" for n in ("viewmode", "viewsite")}, got_view)


def main(argv):
    ap = argparse.ArgumentParser(description="A panel for Harmos, outside the game.")
    ap.add_argument("--host", default=hc.DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=hc.DEFAULT_PORT)
    ap.add_argument("--root", default=ROOT, help="the repository, where maps are built (%(default)s)")
    a = ap.parse_args(argv[1:])
    app = QApplication(argv[:1])
    game = Game(a.host, a.port)
    w = Panel(game, os.path.abspath(a.root))
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
