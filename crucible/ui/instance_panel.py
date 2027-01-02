"""
crucible/ui/instance_panel.py

Right-hand panel shown when an instance is selected.
Header: server identity artwork, name, version, explicit text status, Start/Stop actions.
Body: primary tabs Console, Mods, Worlds, Setup, and Diagnostics. Worlds
is the home for saved worlds and recovery. Less-frequent Config, Players,
Notes, and Info pages live under a compact More menu.

Status state machine:
  stopped  -> starting  (tmux.start() succeeds)
  starting -> running   (log watcher sees "Done (Xs)!" line)
  running  -> stopping  (log watcher sees "Stopping the server")
  stopping -> stopped   (health check: tmux session gone)
  * -> stopped          (health check: tmux session gone at any time)
  stopped -> running    (health check: session found -- started externally)

The health check never overrides "starting" -> "running".
Only the log event does that.
"""

from __future__ import annotations

import time
from datetime import datetime

from PyQt6.QtCore import (
    QMetaObject,
    QObject,
    QSize,
    Qt,
    QThread,
    QTimer,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..data.instance_manager import InstanceManager
from ..data.instance_model import ServerInstance
from ..data.world_start_summary import (
    WorldStartSummary,
    inspect_instance_world_start,
)
from ..process.log_watcher import LogWatcher
from ..process.startup_patterns import RE_SERVER_DONE, stale_starting_should_promote
from ..process.tmux_manager import TmuxManager
from . import theme
from .tabs import ConsoleTab
from .thread_lifecycle import connect_thread_cleanup

# Fallback "Done (Xs)!" detector used only while "starting", read straight off
# the tmux pane. Shares the exact pattern with log_watcher's log-file parsing
# (via startup_patterns) so a startup line still promotes the status to
# "running" even if log-file parsing misses it (wrong log path for an unusual
# loader/modpack, permissions, rotation edge cases, etc.), and the two
# detection paths can never drift apart.
_RE_DONE_FALLBACK = RE_SERVER_DONE

# How often to auto-query TPS when server is running (ms)
_TPS_POLL_MS = 30_000
# While the server is in a transient "stopping"/"starting" state, poll the tmux
# session this often so the header flips to the resolved state quickly instead
# of waiting up to HEALTH_CHECK_INTERVAL_MS (5s) for the slow health check.
_TRANSITION_POLL_MS = 1_200


class _TmuxWorker(QObject):
    """
    Runs a blocking TmuxManager call on a worker thread and emits
    finished(ok, message) back on the main thread.
    """

    finished = pyqtSignal(bool, str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            ok, msg = self._fn()
        except Exception as exc:
            ok, msg = False, str(exc)
        self.finished.emit(ok, msg)


class _WorldStartSummaryWorker(QObject):
    """Inspect the selected save without blocking the Qt GUI or touching tmux."""

    finished = pyqtSignal(str, int, object, bool)

    def __init__(
        self,
        instance: ServerInstance,
        generation: int,
        for_start: bool,
    ):
        super().__init__()
        self._instance = instance
        self._generation = generation
        self._for_start = for_start

    def run(self) -> None:
        try:
            summary = inspect_instance_world_start(self._instance)
        except Exception as exc:  # noqa: BLE001 - worker boundary must report scan failures.
            summary = WorldStartSummary(
                world_name="(unknown)",
                world_path=self._instance.path_obj,
                state="unavailable",
                size_bytes=0,
                newest_file_mtime=None,
                region_files=0,
                player_files=0,
                error=str(exc),
            )
        self.finished.emit(
            self._instance.id,
            self._generation,
            summary,
            self._for_start,
        )


class InstancePanel(QWidget):
    """
    Displays full details for one selected server instance.

    Signals
    ───────
    status_changed(instance_id, new_status)  — emitted after start/stop
    """

    status_changed = pyqtSignal(str, str)
    action_feedback_requested = pyqtSignal(str, str, bool)
    watchdog_watch_requested = pyqtSignal(object, bool)
    watchdog_unwatch_requested = pyqtSignal(str)
    watchdog_stop_completed_requested = pyqtSignal(str)
    watcher_reset_requested = pyqtSignal(object)
    fix_loading_requested = pyqtSignal(object)
    inspect_logs_requested = pyqtSignal(object)

    def __init__(self, manager: InstanceManager, parent=None):
        super().__init__(parent)
        self._manager:  InstanceManager       = manager
        self._tmux:     TmuxManager           = TmuxManager()
        self._instance: ServerInstance | None = None
        self._watcher:  LogWatcher | None     = None
        self._w_thread: QThread | None        = None
        self._current_status: str             = "stopped"
        self._starting_since: float | None    = None
        self._ip_request_generation: int       = 0
        self._manual_stop_generation: int       = 0
        self._watchdog = None
        self._wd_thread:      QThread | None  = None
        # Expensive tabs are loaded on first view per instance, not all at once
        # during every sidebar selection.
        self._loaded_tabs: set[QWidget] = set()
        # Non-primary pages start as light placeholders. Their module imports
        # and widget trees are created only when the user first opens them.
        self._tab_placeholders: dict[int, QWidget] = {}
        self._lazy_tab_attributes = {
            1: "_mods",
            2: "_world",
            3: "_setup",
            4: "_info",
            5: "_config",
            6: "_players",
            7: "_notes",
            8: "_admission",
        }
        self._mods: QWidget | None = None
        self._world: QWidget | None = None
        self._setup: QWidget | None = None
        self._info: QWidget | None = None
        self._config: QWidget | None = None
        self._players: QWidget | None = None
        self._player_history_tracker = None
        self._notes: QWidget | None = None
        self._admission: QWidget | None = None
        self._tps_poll_inflight = False
        self._world_summary_generation = 0
        self._world_summary_threads: list[QThread] = []
        self._world_summary_workers: list[_WorldStartSummaryWorker] = []
        self._world_start_pending_instance_id: str | None = None

        self._build_ui()
        self._feedback_timer = QTimer(self)
        self._feedback_timer.setSingleShot(True)
        self._feedback_timer.timeout.connect(self._feedback_label.hide)
        self._show_empty()
        self._worker_threads: list[QThread]    = []  # keep refs alive until done
        self._workers:        list[_TmuxWorker] = []  # CRITICAL: prevent GC before thread runs

        # Auto-TPS timer -- fires every 30s when server is running
        self._tps_timer = QTimer(self)
        self._tps_timer.setInterval(_TPS_POLL_MS)
        self._tps_timer.timeout.connect(self._auto_tps)

        # Fast transition poll -- only active while "stopping"/"starting".
        # Resolves the header to "offline"/"online" as soon as the tmux session
        # settles, so a stopping server doesn't sit on "STOPPING…" for seconds
        # after it has actually exited.
        self._transition_timer = QTimer(self)
        self._transition_timer.setInterval(_TRANSITION_POLL_MS)
        self._transition_timer.timeout.connect(self._poll_transition)
        self._transition_polling = False  # a check is currently in flight

    # Lazy workspace pages

    def _ensure_tab_created(self, index: int) -> QWidget | None:
        """Replace a tab placeholder with its real page on first selection."""
        attribute = self._lazy_tab_attributes.get(index)
        if attribute is None:
            return self._tabs.widget(index)

        existing = getattr(self, attribute)
        if existing is not None:
            return existing

        placeholder = self._tab_placeholders.get(index)
        if placeholder is None:
            return None

        # Construct first. If a module/widget fails to initialize, the visible
        # placeholder and tab index remain intact rather than losing the page.
        page = self._construct_lazy_tab(index)
        title = self._tabs.tabText(index)
        icon = self._tabs.tabIcon(index)
        tooltip = self._tabs.tabToolTip(index)
        whats_this = self._tabs.tabWhatsThis(index)
        was_visible = self._tabs.tabBar().isTabVisible(index)
        was_enabled = self._tabs.isTabEnabled(index)
        selected_index = self._tabs.currentIndex()
        previous_block_state = self._tabs.blockSignals(True)
        try:
            self._tabs.removeTab(index)
            self._tabs.insertTab(index, page, icon, title)
            self._tabs.setTabToolTip(index, tooltip)
            self._tabs.setTabWhatsThis(index, whats_this)
            self._tabs.setTabEnabled(index, was_enabled)
            self._tabs.tabBar().setTabVisible(index, was_visible)
            self._tabs.setCurrentIndex(selected_index)
        finally:
            self._tabs.blockSignals(previous_block_state)

        setattr(self, attribute, page)
        self._tab_placeholders.pop(index, None)
        placeholder.deleteLater()
        return page

    def _construct_lazy_tab(self, index: int) -> QWidget:
        """Import and construct precisely the requested secondary page."""
        if index == 1:
            from .tabs import ModsTab

            return ModsTab(self._manager)
        if index == 2:
            from .tabs import WorldTab

            page = WorldTab(self._manager)
            page.set_config_guard(self._confirm_config_changes)
            page.set_config_reload(self._reload_config_from_disk)
            return page
        if index == 3:
            from .tabs import SetupTab

            return SetupTab(self._manager)
        if index == 4:
            from .tabs import InfoTab

            page = InfoTab()
            page.fix_loading_requested.connect(self.fix_loading_requested)
            page.inspect_logs_requested.connect(self.inspect_logs_requested)
            return page
        if index == 5:
            from .tabs import ConfigTab

            return ConfigTab()
        if index == 6:
            from .tabs import PlayersTab

            return PlayersTab()
        if index == 7:
            from .tabs import NotesTab

            return NotesTab(self._manager)
        if index == 8:
            from .tabs import AdmissionTab

            return AdmissionTab()
        raise IndexError(f"Unknown lazy workspace tab index: {index}")

    def _connect_players_to_console(self) -> None:
        """Relay current-instance player events to an opened Players page."""
        if self._players is None:
            return
        self._disconnect_players_from_console()
        self._console.online_player_joined.connect(self._players._on_joined)
        self._console.online_player_left.connect(self._players._on_left)
        self._console.online_players_cleared.connect(
            self._players._on_server_stopped
        )

    def _disconnect_players_from_console(self) -> None:
        """Stop live events reaching a Players page for the previous server."""
        if self._players is None:
            return
        for signal, slot in (
            (self._console.online_player_joined, self._players._on_joined),
            (self._console.online_player_left, self._players._on_left),
            (
                self._console.online_players_cleared,
                self._players._on_server_stopped,
            ),
        ):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass

    def _attach_player_history_tracker(self, instance: ServerInstance) -> None:
        """Capture player history without importing or constructing PlayersTab."""
        from ..data.player_history import PlayerHistoryTracker

        tracker = PlayerHistoryTracker(instance.path)
        self._player_history_tracker = tracker
        self._console.online_player_joined.connect(tracker.record_joined)
        self._console.online_player_left.connect(tracker.record_left)
        self._console.online_players_cleared.connect(tracker.record_server_stopped)

    def _disconnect_player_history_tracker(self) -> bool:
        """Flush and retire history capture before changing its owner or server."""
        tracker = self._player_history_tracker
        if tracker is None:
            return True
        connections = (
            (self._console.online_player_joined, tracker.record_joined),
            (self._console.online_player_left, tracker.record_left),
            (self._console.online_players_cleared, tracker.record_server_stopped),
        )
        for signal, slot in connections:
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        # Do not detach a dirty tracker if persistence failed. Reconnect its
        # event source so history continues accumulating while the user fixes
        # the file/permission issue and retries the handoff.
        if not tracker.close():
            for signal, slot in connections:
                try:
                    signal.connect(slot)
                except (RuntimeError, TypeError):
                    pass
            return False
        self._player_history_tracker = None
        return True

    def _confirm_config_changes(self) -> bool:
        """No Config page means no unsaved Config edits can exist."""
        return (
            self._config.confirm_discard_or_save()
            if self._config is not None
            else True
        )

    def _reload_config_from_disk(self) -> None:
        """Refresh an already-open Config editor after a World operation."""
        if self._config is not None:
            self._config.reload_from_disk()

    # Off-thread helper

    def _run_tmux(self, fn, callback) -> None:
        """Run fn() (a blocking TmuxManager call) in a worker QThread,
        then call callback(ok: bool, msg: str) on the main thread."""
        thread = QThread()
        worker = _TmuxWorker(fn)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(callback)
        # QThread objects live in the GUI thread. A queued quit slot would
        # deadlock if close() waits while the GUI event loop is blocked.
        worker.finished.connect(thread.quit, Qt.ConnectionType.DirectConnection)

        def _cleanup():
            if thread in self._worker_threads:
                self._worker_threads.remove(thread)
            if worker in self._workers:
                self._workers.remove(worker)

        connect_thread_cleanup(thread, _cleanup)
        self._worker_threads.append(thread)
        self._workers.append(worker)   # MUST hold ref — PyQt6 won't
        thread.start()

    # UI construction

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header
        header = QWidget()
        header.setObjectName("InstanceHeader")
        header.setStyleSheet(f"QWidget#InstanceHeader {{ background-color: {theme.MANTLE}; border-bottom: 1px solid {theme.SURFACE1}; }} QWidget#InstanceHeader QLabel {{ background: transparent; border: none; }}")
        header.setMinimumHeight(104)
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(12, 8, 12, 8)
        header_layout.setSpacing(8)
        h_layout = QHBoxLayout()
        header_layout.addLayout(h_layout)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        header_layout.addLayout(actions)
        h_layout.setContentsMargins(16, 8, 16, 8)
        h_layout.setSpacing(12)

        # Server identity emblem. The source image is the same artwork used
        # in the rail; MainWindow can animate that identity into this anchor
        # when a different server is selected.
        self._identity_icon = QLabel()
        self._identity_icon.setObjectName("ServerIdentityIcon")
        self._identity_icon.setFixedSize(46, 46)
        self._identity_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._identity_icon.setStyleSheet(
            f"background: {theme.SURFACE0}; border: 1px solid {theme.SURFACE1}; "
            f"border-radius: 8px; padding: 2px;"
        )
        self._identity_icon.setAccessibleName("Selected server artwork")
        self._identity_icon.setAccessibleDescription(
            "The same server icon shown in the server list."
        )
        h_layout.addWidget(self._identity_icon)

        # Name + version
        name_col = QVBoxLayout()
        name_col.setSpacing(2)
        self._name_label = QLabel("—")
        self._name_label.setObjectName("HeaderName")
        self._name_label.setWordWrap(True)
        self._ver_label  = QLabel("")
        self._ver_label.setObjectName("HeaderVersion")
        self._ver_label.setWordWrap(True)
        self._world_summary_label = QLabel("World: select a server")
        self._world_summary_label.setObjectName("WorldStartSummary")
        self._world_summary_label.setWordWrap(True)
        self._world_summary_label.setStyleSheet(
            f"color: {theme.SUBTEXT}; font-size: 11px;"
        )
        self._world_summary_label.setAccessibleName("Selected world start summary")
        self._world_summary_label.setAccessibleDescription(
            "Shows the folder selected by server.properties, its approximate "
            "size, newest world-file timestamp, and whether it already exists."
        )
        name_col.addWidget(self._name_label)
        name_col.addWidget(self._ver_label)
        name_col.addWidget(self._world_summary_label)
        h_layout.addLayout(name_col, stretch=1)

        # Status label: text remains explicit; color is only a secondary cue.
        self._status_label = QLabel("")
        self._status_label.setObjectName("StatusLabel")
        self._status_label.setMinimumWidth(190)
        self._status_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._status_label.setStyleSheet(
            f"color: {theme.SURFACE2}; font-size: 13px; font-weight: 700;"
        )
        h_layout.addWidget(self._status_label)

        # External IP copy button
        self._btn_ip = QPushButton("Copy IP")
        self._btn_ip.setFixedHeight(28)
        self._btn_ip.setFixedWidth(90)
        self._btn_ip.setAccessibleName("Copy external server IP address")
        self._btn_ip.setToolTip("Copy external server IP to clipboard")
        self._btn_ip.setStyleSheet(
            f"QPushButton {{ background: {theme.SURFACE0}; color: {theme.SUBTEXT}; "
            f"border: 1px solid {theme.SURFACE1}; border-radius: 4px; font-size: 11px; }}"
            f"QPushButton:hover {{ background: {theme.SURFACE1}; color: {theme.TEXT}; }}"
            f"QPushButton:pressed {{ background: {theme.SURFACE2}; }}"
        )
        self._btn_ip.clicked.connect(self._copy_external_ip)
        actions.addWidget(self._btn_ip)

        self._feedback_label = QLabel("")
        self._feedback_label.setObjectName("HeaderFeedback")
        self._feedback_label.setStyleSheet(
            f"color: {theme.SUBTEXT}; font-size: 11px; padding: 0 8px;"
        )
        self._feedback_label.setVisible(False)
        actions.addWidget(self._feedback_label)
        actions.addStretch()

        # Manual lifecycle is deliberately explicit: Stop, confirm Stopped,
        # then Start. There is no hidden one-click Restart path.
        self._btn_start = QPushButton("Start")
        self._btn_stop = QPushButton("Stop")
        self._btn_start.setObjectName("PrimaryButton")
        self._btn_start.setAccessibleName("Start selected server")
        self._btn_stop.setObjectName("DangerButton")
        self._btn_stop.setAccessibleName("Stop selected server")

        for btn in (self._btn_start, self._btn_stop):
            btn.setFixedHeight(44)
            btn.setMinimumWidth(104)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            actions.addWidget(btn)

        self._btn_start.clicked.connect(self._do_start)
        self._btn_stop.clicked.connect(self._do_stop)

        self._header = header
        layout.addWidget(header)

        # Tabs
        self._tabs = QTabWidget()
        self._tabs.setAccessibleName("Selected server workspace pages")
        self._tabs.tabBar().setAccessibleName("Server workspace navigation")
        self._tabs.setDocumentMode(True)
        # Qt otherwise draws its native tab-bar base in the unused space to
        # the right of the last visible tab, which looks like a stray bright
        # line beneath the More corner widget. Crucible draws one quiet rule
        # through the tab-bar stylesheet instead.
        self._tabs.tabBar().setDrawBase(False)

        # Console is the normal landing page, so keep its controls ready when
        # a server is selected. The seven secondary pages are built only when
        # opened; Console owns live player events until Players is selected.
        self._console = ConsoleTab()
        self._tabs.addTab(self._console, "Console")
        for index, label in (
            (1, "Mods"),
            (2, "Worlds"),
            (3, "Setup"),
            (4, "Diagnostics"),
            (5, "Config"),
            (6, "Players"),
            (7, "Notes"),
            (8, "Admission"),
        ):
            placeholder = QWidget()
            placeholder.setObjectName("LazyWorkspacePage")
            placeholder.setAccessibleName(
                f"{label} page, created when selected"
            )
            self._tab_placeholders[index] = placeholder
            self._tabs.addTab(placeholder, label)
        # Only secondary configuration/reference pages live under More.
        self._more_tab_labels = {
            5: "Config & settings",
            6: "Players",
            7: "Notes",
            8: "Admission",
        }
        self._more_tab_actions = {}
        self._more_menu = QMenu(self)
        for index, label in self._more_tab_labels.items():
            action = self._more_menu.addAction(label)
            action.setCheckable(True)
            action.triggered.connect(
                lambda _checked=False, target=index: self._tabs.setCurrentIndex(target)
            )
            self._more_tab_actions[index] = action
            self._tabs.tabBar().setTabVisible(index, False)

        self._more_tabs_button = QToolButton()
        self._more_tabs_button.setObjectName("MoreTabsButton")
        self._more_tabs_button.setText("More")
        self._more_tabs_button.setAccessibleName("More workspace tabs")
        self._more_tabs_button.setMinimumHeight(44)
        self._more_tabs_button.setMinimumWidth(84)
        self._more_tabs_button.setMenu(self._more_menu)
        self._more_tabs_button.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup
        )
        self._more_tabs_button.setToolTip(
            "Config, players, notes, and temporary admission controls"
        )
        self._more_tabs_button.setStyleSheet(
            f"QToolButton#MoreTabsButton {{ color: {theme.SUBTEXT}; "
            "padding: 6px 10px; border: none; font-weight: 600; } "
            f"QToolButton#MoreTabsButton:hover {{ color: {theme.TEXT}; "
            f"background: {theme.SURFACE0}; }}"
            f"QToolButton#MoreTabsButton:focus {{ color: {theme.TEXT}; "
            f"background: {theme.SURFACE0}; border: 2px solid {theme.ACCENT}; "
            "border-radius: 4px; }"
        )
        self._tabs.setCornerWidget(
            self._more_tabs_button, Qt.Corner.TopRightCorner
        )

        # World swaps/resets/seed changes must never proceed with unsaved
        # server.properties edits in flight -- reuse ConfigTab's own
        # save/discard guard rather than duplicating that logic, and let
        # WorldTab refresh ConfigTab's buffer after it writes the seed directly.
        # Console is the primary workspace. Its optional external tmux
        # terminal action stays inside the Console page, not in the global header.
        self._tabs.currentChanged.connect(self._on_tab_changed)
        self._console.lifecycle_command_sent.connect(
            self._on_console_lifecycle_command
        )
        self._console.open_terminal_requested.connect(self._do_attach)

        layout.addWidget(self._tabs, stretch=1)

        # Make the keyboard transition from workspace navigation deterministic
        # across Qt styles: Tab enters the current page at its first control.
        # This is especially important for the primary Console landing page.
        QWidget.setTabOrder(self._tabs.tabBar(), self._console._view)

        # A real empty state replaces the disabled server tabs on first launch.
        self._empty_state = QWidget()
        empty_layout = QVBoxLayout(self._empty_state)
        empty_layout.setContentsMargins(48, 32, 48, 32)
        empty_layout.addStretch()
        self._empty_title = QLabel()
        self._empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 20px; font-weight: 700;"
        )
        empty_layout.addWidget(self._empty_title)
        self._empty_message = QLabel()
        self._empty_message.setWordWrap(True)
        self._empty_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_message.setStyleSheet(
            f"color: {theme.SUBTEXT}; font-size: 13px; padding-top: 6px;"
        )
        empty_layout.addWidget(self._empty_message)
        empty_layout.addStretch()
        layout.addWidget(self._empty_state, stretch=1)
        self._empty_state.hide()

        self._set_buttons_enabled(False)

    def _copy_external_ip(self) -> None:
        """Fetch the public IP without letting a stale result target another server."""
        inst = self._instance
        if inst is None:
            return
        self._ip_request_generation += 1
        generation = self._ip_request_generation
        instance_id = inst.id
        try:
            port = inst.server_port()
            port_number = int(port)
            if not 1 <= port_number <= 65535:
                raise ValueError("server-port is outside the valid TCP range")
        except Exception:
            QMessageBox.warning(
                self,
                "Invalid server port",
                "Crucible cannot make a reliable connection address because "
                "server.properties has a blank or invalid server-port. Correct "
                "the port in Config before copying the connection address.",
            )
            return
        self._btn_ip.setText("…")
        self._btn_ip.setEnabled(False)

        import threading
        def _worker():
            try:
                from ..data.netinfo import public_host
                ip = public_host(timeout=5) or ""
            except Exception:
                ip = ""
            from PyQt6.QtCore import Q_ARG, QMetaObject
            QMetaObject.invokeMethod(
                self, "_on_ip_fetched", Qt.ConnectionType.QueuedConnection,
                Q_ARG(int, generation), Q_ARG(str, instance_id),
                Q_ARG(str, ip), Q_ARG(str, port),
            )
        threading.Thread(target=_worker, daemon=True).start()

    @pyqtSlot(int, str, str, str)
    def _on_ip_fetched(self, generation: int, instance_id: str,
                       ip: str, port: str) -> None:
        if (
            generation != self._ip_request_generation
            or self._instance is None
            or self._instance.id != instance_id
        ):
            return
        self._btn_ip.setEnabled(True)
        if ip:
            addr = f"{ip}:{port}"
            try:
                QApplication.clipboard().setText(addr)
            except Exception:
                pass
            self._btn_ip.setText("Copied!")
            self._btn_ip.setToolTip(f"Copied {addr} to clipboard")
        else:
            self._btn_ip.setText("Copy failed")
            self._btn_ip.setToolTip(
                "Could not fetch your public IP (no internet?). "
                "Players on your LAN can still use your local IP."
            )
        QTimer.singleShot(
            2000, lambda: self._reset_ip_button(generation, instance_id)
        )

    def _reset_ip_button(self, generation: int, instance_id: str) -> None:
        if (
            generation == self._ip_request_generation
            and self._instance is not None
            and self._instance.id == instance_id
        ):
            self._btn_ip.setText("Copy IP")

    def _show_empty(self) -> None:
        self._instance = None
        self._header.hide()
        self._tabs.hide()
        self._empty_state.show()
        if self._manager.instances:
            self._name_label.setText("Select a server")
            self._ver_label.setText("Choose one from the list on the left.")
            self._empty_title.setText("Select a server")
            self._empty_message.setText(
                "Choose a server from the list on the left to manage its console, mods, world, backups, and settings."
            )
        else:
            self._name_label.setText("Welcome to Crucible")
            self._ver_label.setText("Add a server to get started.")
            self._empty_title.setText("No servers yet")
            self._empty_message.setText(
                "Use + Add server on the left to create a server, install a modpack, or import existing files."
            )
        self._status_label.setText("")
        self._set_buttons_enabled(False)

    # Public API

    def _set_identity_icon(self, instance: ServerInstance) -> None:
        """Keep the workspace identity artwork in sync with the selected instance."""
        from ..data.server_icons import resolve_icon_path

        self._identity_icon.setPixmap(
            QIcon(str(resolve_icon_path(instance))).pixmap(QSize(40, 40))
        )
        self._identity_icon.setAccessibleName(f"{instance.name} server artwork")
        self._identity_icon.setAccessibleDescription(
            f"Configured artwork for {instance.name}; the same image is used in the server list."
        )

    def load(self, instance: ServerInstance, status_hint: str | None = None) -> bool:
        """Switch panels safely; return False when the old view must remain."""
        if self._instance is not None and self._instance.id == instance.id:
            return True
        if self._instance is not None and self._has_mutating_operations():
            QMessageBox.information(
                self, "Operation in progress",
                "Wait for the current start, stop, backup, setup, or mod "
                "operation to finish before switching servers.",
            )
            return False
        if self._instance is not None and not self._confirm_config_changes():
            return False
        # Flush before changing the selected server. If the sidecar cannot be
        # published, keep the current view/tracker active and let the user retry.
        if not self._disconnect_player_history_tracker():
            QMessageBox.warning(
                self,
                "Player history could not be saved",
                "Crucible could not safely save recent-player history for the "
                "current server. The server selection was not changed. Resolve "
                "the file or permission issue and retry.",
            )
            return False
        if self._notes is not None:
            self._notes.flush()
        self._disconnect_players_from_console()
        # Do not synchronously stop/wait/recreate the log QThread on every
        # sidebar click. _start_watcher() reuses it and queues a cheap reset.
        self._tps_timer.stop()
        self._ip_request_generation += 1
        self._btn_ip.setEnabled(True)
        self._btn_ip.setText("Copy IP")

        self._world_start_pending_instance_id = None
        self._instance = instance
        self._attach_player_history_tracker(instance)
        self._set_identity_icon(instance)
        # Changing server selection always lands on the live console workspace.
        # Block the tab signal here; the new instance's selected page is loaded
        # once, after the per-instance loaded-tab cache is cleared below.
        self._tabs.blockSignals(True)
        self._tabs.setCurrentWidget(self._console)
        self._tabs.blockSignals(False)
        self._header.show()
        self._empty_state.hide()
        self._tabs.show()
        self._name_label.setText(instance.name)
        self._ver_label.setText(instance.version or " · ".join(filter(None, [instance.minecraft_version, instance.loader, instance.loader_version])))
        self._set_buttons_enabled(True)

        # Sidebar health checks already know the current state. Reuse that
        # background result instead of spawning a blocking tmux/procfs probe
        # on every click. If no result exists yet, show Checking; the persistent
        # health worker will replace it. Preserve an explicit Unknown result
        # rather than retrying the same potentially slow/unavailable probe here.
        status = status_hint if status_hint is not None else "checking"
        self._update_status_display(status)
        self._loaded_tabs.clear()
        self._world_summary_label.setText("World: checking selected folder…")
        self._world_summary_label.setToolTip(
            "Checking the world folder configured by server.properties."
        )
        self._request_world_start_summary(instance, for_start=False)

        # Start watchdog once
        self._ensure_watchdog()
        if status == "running":
            self.watchdog_watch_requested.emit(instance, instance.auto_restart)
            self._update_tps_polling()

        # Load only the visible tab. Mods, backups, player JSON, validation,
        # and process scans can be expensive on large servers and must not all
        # run synchronously merely because a sidebar row was clicked.
        self._tabs.setEnabled(True)
        self._load_current_tab()

        # Start log watcher
        self._start_watcher(instance)
        return True

    def current_instance_id(self) -> str | None:
        return self._instance.id if self._instance is not None else None

    def focus_console(self) -> None:
        """Show the selected server console without reloading the instance."""
        if self._instance is None:
            return
        self._tabs.setCurrentWidget(self._console)
        self._load_current_tab()
        self._update_tps_polling()

    def show_feedback(self, message: str, duration_ms: int = 4_000) -> None:
        """Show brief action feedback in the selected-server header, not a footer."""
        self._feedback_label.setText(message)
        self._feedback_label.setVisible(bool(message))
        if message:
            self._feedback_timer.start(max(1_000, duration_ms))
        else:
            self._feedback_timer.stop()

    def prepare_to_remove(self, instance: ServerInstance) -> bool:
        if self._instance is None or self._instance.id != instance.id:
            return True
        if self.has_active_operations():
            QMessageBox.information(
                self, "Operation in progress",
                "Wait for the current operation to finish before removing this server.",
            )
            return False
        if not self._confirm_config_changes():
            return False
        if self._notes is not None:
            self._notes.flush()
        return True

    def clear(self) -> None:
        if self._instance is not None:
            self.watchdog_unwatch_requested.emit(self._instance.id)
        self._disconnect_players_from_console()
        if self._notes is not None:
            self._notes.flush()
        self._stop_watcher()
        self._tps_timer.stop()
        self._ip_request_generation += 1
        self._world_start_pending_instance_id = None
        self._world_summary_generation += 1
        self._instance = None
        self._world_summary_label.setText("World: select a server")
        self._tabs.setEnabled(False)
        self._show_empty()

    def update_status(self, status: str) -> None:
        """
        Called by the 5-second health-check timer in the main window.

        Rules:
          • "starting" is never overridden by the health check — only the
            log-watcher's server_started signal promotes it to "running".
          • "stopping" is kept until the session disappears.
          • Any other transition (session vanished ��� stopped, external
            start detected → running) is applied immediately.
        """
        if self._current_status == "starting" and status == "running":
            # Session still alive but server not ready yet -- keep "starting"
            return
        if self._current_status == "stopping" and status == "running":
            # Session still alive, stop command issued -- keep "stopping"
            return

        if status == self._current_status:
            return   # nothing changed — skip filesystem scan + widget rebuild
        # If the health check now says running but we were stopped,
        # the server was probably started externally -- accept it.
        self._update_status_display(status)
        if self._instance and self._info in self._loaded_tabs:
            self._info.load(self._instance, status)

    # Sidebar context-menu proxies

    def _do_start_for(
        self, instance: ServerInstance, status_hint: str | None = None
    ) -> None:
        if (self._instance is None or self._instance.id != instance.id) and not self.load(
            instance, status_hint=status_hint
        ):
            return
        self._do_start()

    def _do_stop_for(
        self,
        instance: ServerInstance,
        status_hint: str | None = None,
        *,
        graceful_only: bool = False,
    ) -> None:
        if graceful_only and self._instance is not None and self._instance.id != instance.id:
            self._do_stop_unselected(instance, status_hint)
            return
        if (self._instance is None or self._instance.id != instance.id) and not self.load(
            instance, status_hint=status_hint
        ):
            return
        self._do_stop(allow_force=not graceful_only)

    def _do_stop_unselected(
        self, instance: ServerInstance, status_hint: str | None
    ) -> None:
        """Gracefully stop a non-selected server without changing the workspace."""
        if status_hint not in {"running", "starting"}:
            self.action_feedback_requested.emit(
                "Server action unavailable",
                f"{instance.name} is {status_hint or 'unknown'}. Stop requires a confirmed running session.",
                True,
            )
            return

        self.watchdog_unwatch_requested.emit(instance.id)
        self.status_changed.emit(instance.id, "stopping")
        result: dict[str, bool | None] = {}

        def _stop() -> tuple[bool, str]:
            ok, message = self._tmux.stop(instance, graceful=True, timeout_s=90)
            running = True if ok else self._tmux.probe_running(instance)
            result["running"] = running
            result["java_up"] = (
                self._tmux.is_java_foreground(instance)
                if running is True and not ok else None
            )
            return ok, message

        def _done(ok: bool, message: str) -> None:
            observed = result.get("running")
            if ok or observed is False:
                self.watchdog_stop_completed_requested.emit(instance.id)
                self.status_changed.emit(instance.id, "stopped")
                if not ok:
                    self.action_feedback_requested.emit(
                        "Server stopped",
                        f"{instance.name} is no longer running. {message}",
                        False,
                    )
                return
            if observed is True:
                self.watchdog_watch_requested.emit(
                    instance,
                    instance.auto_restart if result.get("java_up") is True else False,
                )
                self.status_changed.emit(instance.id, "running")
            else:
                # Unknown stays unknown and leaves the stop-requested heartbeat
                # in place. A later confirmed GUI selection can re-register it.
                self.status_changed.emit(instance.id, "unknown")
            self.action_feedback_requested.emit(
                "Could not stop server",
                f"{instance.name}: {message}",
                True,
            )

        self._run_tmux(_stop, _done)

    # Watchdog lifecycle

    def _ensure_watchdog(self) -> None:
        if self._watchdog is not None:
            return
        from ..process.watchdog import Watchdog

        self._wd_thread = QThread()
        self._watchdog  = Watchdog()
        self._watchdog.moveToThread(self._wd_thread)
        self.watchdog_watch_requested.connect(self._watchdog.watch)
        self.watchdog_unwatch_requested.connect(self._watchdog.unwatch)
        self.watchdog_stop_completed_requested.connect(
            self._watchdog.stop_completed
        )
        self._wd_thread.started.connect(self._watchdog.start)
        self._watchdog.crash_detected.connect(self._on_crash)
        self._watchdog.restarted.connect(self._on_auto_restarted)
        self._watchdog.restart_failed.connect(self._on_restart_failed)
        self._wd_thread.start()

    def _on_crash(self, instance_id: str) -> None:
        if self._instance and self._instance.id == instance_id:
            self._update_status_display("stopped")
            self._tps_timer.stop()
            self.status_changed.emit(instance_id, "stopped")
            self._console._append_system(
                "Warning: server session vanished unexpectedly - possible crash"
            )

    def _on_auto_restarted(self, instance_id: str) -> None:
        if self._instance and self._instance.id == instance_id:
            self._update_status_display("starting")
            self.status_changed.emit(instance_id, "running")
            self._console._append_system("Auto-restarted after crash")

    def _on_restart_failed(self, instance_id: str, reason: str) -> None:
        if self._instance and self._instance.id == instance_id:
            self._console._append_system(f"Auto-restart failed: {reason}")

    # Log watcher lifecycle

    def _start_watcher(self, instance: ServerInstance) -> None:
        if self._watcher is None:
            self._w_thread = QThread(self)
            self._w_thread.setObjectName("CrucibleLogWatcherThread")
            self._watcher = LogWatcher(instance)
            self._watcher.moveToThread(self._w_thread)
            self.watcher_reset_requested.connect(self._watcher.reset)
            # Panel-level hooks are connected once for the persistent worker.
            self._watcher.server_started.connect(self._on_log_server_started)
            self._watcher.server_stopping.connect(self._on_log_server_stopping)
            self._watcher.log_rotated.connect(self._on_log_rotated)
            self._w_thread.started.connect(self._watcher.start)
            self._console.attach(instance, self._watcher)
            self._w_thread.start()
            return

        # Switching servers is now non-blocking: disconnect only the visible
        # consumers, reconnect them to the same worker, and queue a reset in
        # that worker's event loop. No BlockingQueuedConnection and no wait().
        self._console.detach()
        self._console.attach(instance, self._watcher)
        self.watcher_reset_requested.emit(instance)

    def _stop_watcher(self) -> None:
        self._console.detach()
        self._disconnect_players_from_console()
        self._disconnect_player_history_tracker()
        if self._watcher:
            try:
                self._watcher.server_started.disconnect(self._on_log_server_started)
                self._watcher.server_stopping.disconnect(self._on_log_server_stopping)
                self._watcher.log_rotated.disconnect(self._on_log_rotated)
            except (RuntimeError, TypeError):
                pass
            if self._w_thread and self._w_thread.isRunning():
                QMetaObject.invokeMethod(
                    self._watcher, "stop", Qt.ConnectionType.BlockingQueuedConnection
                )
            self._watcher = None
        if self._w_thread:
            self._w_thread.quit()
            # A timed wait() can time out while the worker is still
            # finishing up (e.g. mid-poll). Never drop the last Python
            # reference to a QThread that is still running -- PyQt6
            # aborts the process with "QThread: Destroyed while thread
            # is still running" if we do. Fall back to an unbounded wait
            # so we only null the reference once it has truly stopped.
            if not self._w_thread.wait(2000):
                self._w_thread.wait()
            self._w_thread = None

    @pyqtSlot(str, str)
    def _on_console_lifecycle_command(self, instance_id: str, command: str) -> None:
        """Fold accepted console lifecycle commands into panel state.

        This is intent, not final truth: the log watcher and tmux health checks
        still decide when the process has actually stopped.
        """
        if self._instance is None or self._instance.id != instance_id:
            return
        if command.casefold() != "stop":
            return
        if self._watchdog:
            self.watchdog_unwatch_requested.emit(instance_id)
        if self._current_status in ("running", "starting"):
            self._update_status_display("stopping")
            self.status_changed.emit(instance_id, "stopping")
            self._tps_timer.stop()
            self._console._append_system(
                "Crucible recognized 'stop'; waiting for the tmux session to exit…"
            )
            self._manual_stop_generation += 1
            generation = self._manual_stop_generation
            QTimer.singleShot(
                120_000,
                lambda: self._check_manual_stop_timeout(instance_id, generation),
            )

    def _check_manual_stop_timeout(self, instance_id: str, generation: int) -> None:
        """Resume normal monitoring if a typed stop never actually stops."""
        if (
            generation != self._manual_stop_generation
            or self._instance is None
            or self._instance.id != instance_id
            or self._current_status != "stopping"
        ):
            return
        inst = self._instance

        def _done(running: bool | None, _msg: str) -> None:
            if (
                generation != self._manual_stop_generation
                or self._instance is not inst
                or self._current_status != "stopping"
            ):
                return
            if running is True:
                self._update_status_display("running")
                self.status_changed.emit(inst.id, "running")
                if self._watchdog:
                    self.watchdog_watch_requested.emit(inst, inst.auto_restart)
                self._console._append_system(
                    "The server did not stop after 120 seconds; monitoring resumed."
                )
            elif running is None:
                QTimer.singleShot(
                    30_000,
                    lambda: self._check_manual_stop_timeout(instance_id, generation),
                )

        self._run_tmux(lambda: (self._tmux.probe_running(inst), ""), _done)

    # Log-event handlers (called from main thread via queued signal)

    @pyqtSlot(float)
    def _on_log_server_started(self, secs: float) -> None:
        """Fired when 'Done (Xs)!' appears in the log — server is genuinely ready."""
        if self._instance:
            self._update_status_display("running")
            self.status_changed.emit(self._instance.id, "running")
            self._update_tps_polling()
            if self._watchdog:
                self.watchdog_watch_requested.emit(self._instance, self._instance.auto_restart)

    @pyqtSlot()
    def _on_log_server_stopping(self) -> None:
        """Fired when 'Stopping the server' appears — show stopping state."""
        if self._instance and self._current_status == "running":
            self._update_status_display("stopping")
            self.status_changed.emit(self._instance.id, "stopping")
            self._tps_timer.stop()

    @pyqtSlot()
    def _on_log_rotated(self) -> None:
        """Log file shrank — server restarted.  Break the stopping→running deadlock.

        The health-check guard blocks 'stopping'→'running' transitions (intentionally,
        so a graceful stop isn't overridden).  But after a restart the log file
        rotates before 'Done!' fires, so we must transition to 'starting' here to
        let the health check and server_started signal take over correctly.
        """
        if self._current_status in ("stopping", "stopped"):
            self._update_status_display("starting")
            if self._instance:
                self.status_changed.emit(self._instance.id, "running")

    # Auto-TPS

    def _console_is_focused(self) -> bool:
        """True when the Console tab is the visible/active tab in this panel."""
        return self.isVisible() and self._tabs.currentWidget() is self._console

    def _update_tps_polling(self) -> None:
        """Poll TPS only while the server runs AND the Console tab is focused.

        This keeps us from pointlessly sending /tick (or /tps) — and spamming the
        log — when the user isn't even looking at the console. The System tab is
        already focus-gated the same way via its show/hide events.
        """
        want = (
            self._current_status == "running"
            and self._instance is not None
            and self._instance.tps_command() is not None
            and self._console_is_focused()
        )
        if want:
            if not self._tps_timer.isActive():
                self._tps_timer.start()
                self._auto_tps()   # take an immediate first sample
        else:
            self._tps_timer.stop()

    def _load_current_tab(self) -> None:
        inst = self._instance
        if inst is None:
            return
        self._ensure_tab_created(self._tabs.currentIndex())
        tab = self._tabs.currentWidget()
        if tab is None or tab in self._loaded_tabs:
            return
        status = self._current_status
        if tab is self._setup:
            self._setup.load(inst)
        elif tab is self._mods:
            self._mods.load(inst)
        elif tab is self._notes:
            self._notes.load(inst)
        elif tab is self._info:
            self._info.load(inst, status)
        elif tab is self._config:
            self._config.load(inst)
        elif tab is self._world:
            self._world.load(inst)
        elif tab is self._admission:
            self._admission.load(inst, status)
        elif tab is self._players:
            # Console receives worker-thread LogWatcher signals first. This
            # synchronous GUI-thread handoff is race-safe: an earlier event is
            # included in the snapshot; a later event is relayed after connect.
            tracker = self._player_history_tracker
            tracker_flushed = tracker.flush() if tracker is not None else True
            if not tracker_flushed:
                QMessageBox.warning(
                    self,
                    "Player history could not be saved",
                    "Crucible could not safely save recent-player history. The "
                    "Players page was not opened, and live history capture remains "
                    "active. Resolve the file or permission issue and retry.",
                )
                self._tabs.setCurrentWidget(self._console)
                return
            join_times = tracker.join_times if tracker is not None else {}
            self._players.load(inst)
            self._players._online = set(self._console._active_players)
            self._players._join_times = {
                name: joined_at
                for name, joined_at in join_times.items()
                if name in self._players._online
            }
            self._players._refresh_online_list()
            if not self._disconnect_player_history_tracker():
                QMessageBox.warning(
                    self,
                    "Player history could not be saved",
                    "Crucible could not finish saving recent-player history. "
                    "The Console remains active; retry opening Players after "
                    "resolving the file or permission issue.",
                )
                self._tabs.setCurrentWidget(self._console)
                return
            self._connect_players_to_console()
        # Console is attached by the watcher lifecycle rather than load().
        # (System performance stats are now loaded as part of Info, above.)
        self._loaded_tabs.add(tab)

    def _on_tab_changed(self, index: int) -> None:
        self._ensure_tab_created(index)
        self._update_more_tabs_button(index)
        self._load_current_tab()
        self._update_tps_polling()

    def _update_more_tabs_button(self, index: int | None = None) -> None:
        current = self._tabs.currentIndex() if index is None else index
        selected_label = self._more_tab_labels.get(current)
        self._more_tabs_button.setText(
            f"More: {selected_label}" if selected_label else "More"
        )
        for target, action in self._more_tab_actions.items():
            action.setChecked(target == current)

    def _auto_tps(self) -> None:
        """Periodically ask the server for TPS data, if its loader supports it.

        Vanilla/Fabric/Quilt have no TPS command, so we send nothing rather than
        spamming "Unknown or incomplete command" into their console.
        """
        if self._tps_poll_inflight:
            return
        inst = self._instance
        if inst and self._current_status == "running":
            cmd = inst.tps_command()
            if cmd:
                self._tps_poll_inflight = True

                def _done(_ok: bool, _msg: str) -> None:
                    self._tps_poll_inflight = False

                self._run_tmux(
                    lambda: (self._tmux.send_command(inst, cmd), ""), _done
                )

    # Status display

    def _update_status_display(self, status: str) -> None:
        if status == "starting" and self._current_status != "starting":
            self._starting_since = time.monotonic()
        elif status != "starting":
            self._starting_since = None
        self._current_status = status
        color = theme.STATUS_COLORS.get(status, theme.SURFACE2)
        # Keep the console state label in sync with the panel -- single source of truth.
        # Text communicates lifecycle state; color is only a secondary cue.
        self._console.notify_status(status)
        if self._admission is not None:
            self._admission.set_server_status(status)

        label_text = {
            "running":      "SERVER ONLINE",
            "stopped":      "SERVER OFFLINE",
            "starting":     "STARTING…",
            "stopping":     "STOPPING…",
            "tmux_missing": "CONSOLE SERVICE UNAVAILABLE",
            "missing":      "SERVER FILES MISSING",
            "unmanaged":    "RUNNING OUTSIDE MANAGED TMUX",
            "unknown":      "STATUS TEMPORARILY UNAVAILABLE",
            "checking":     "CHECKING SERVER STATUS…",
        }.get(status, status.upper())

        self._status_label.setText(label_text)
        self._status_label.setAccessibleName(
            f"Selected server status: {label_text.strip()}"
        )
        self._status_label.setAccessibleDescription(
            "Current server lifecycle and management availability. "
            "Start is available only when Stopped is confirmed; Stop is "
            "available only while Running or Starting."
        )
        self._status_label.setStyleSheet(
            f"color: {color}; font-size: 12px; font-weight: 600;"
        )

        self._btn_start.setEnabled(status == "stopped")
        self._btn_stop.setEnabled(status in ("running", "starting"))

        # Drive (or stop) the fast transition poll based on the new state.
        if status in ("starting", "stopping"):
            if not self._transition_timer.isActive():
                self._transition_timer.start()
        else:
            self._transition_timer.stop()
            self._transition_polling = False

    def _poll_transition(self) -> None:
        """Check the tmux session while in a transient state and resolve fast.

        Runs the (blocking) ``is_running`` check off the main thread. When the
        session has gone away we flip "stopping" (and a "starting" server that
        died during boot) straight to "stopped" without waiting for the slow
        5-second health check.
        """
        inst = self._instance
        if inst is None or self._current_status not in ("starting", "stopping"):
            self._transition_timer.stop()
            self._transition_polling = False
            return
        if self._transition_polling:
            return  # previous check still running -- don't stack them up
        self._transition_polling = True
        expecting = self._current_status

        def _done(is_running: bool | None, packed: str) -> None:
            self._transition_polling = False
            # Bail out if the user switched servers or the state already moved.
            if self._instance is not inst or self._current_status != expecting:
                return
            if is_running is None:
                return  # uncertain is not stopped; retry on the next timer tick
            # `packed` carries a 1-char java-foreground flag ahead of the pane
            # tail text -- _TmuxWorker's finished signal is a fixed (bool, str)
            # pair, so a third value piggybacks on the string rather than
            # changing that shared worker's contract.
            java_flag, tail = (packed[:1], packed[1:]) if packed else ("?", "")
            java_up = {"1": True, "0": False}.get(java_flag)
            if not is_running:
                # Session gone: a stopping server is now stopped; a starting
                # server that vanished before "Done" crashed/exited.
                self._update_status_display("stopped")
                self.status_changed.emit(inst.id, "stopped")
                if self._info in self._loaded_tabs:
                    self._info.load(inst, "stopped")
                return
            if expecting == "starting" and tail:
                # Fallback: read "Done (Xs)!" straight off the pane. Normally
                # the log watcher promotes "starting" -> "running" first, but
                # this covers cases where log-file parsing misses the line
                # (wrong log path for the loader/modpack, permissions, a log
                # rotated right at boot, etc.) so the UI never gets stuck.
                m = _RE_DONE_FALLBACK.search(tail)
                if m:
                    self._on_log_server_started(float(m.group(1)))
                    return
            if expecting == "starting" and self._starting_since is not None:
                # Last-resort escape hatch: both the log-watcher and the pane
                # fallback above depend on catching "Done!" at the right
                # moment. If that's ever missed entirely (e.g. several rapid
                # restarts rotating the log faster than a read can keep up),
                # nothing else can ever promote "starting" -> "running" while
                # this instance stays selected -- the health check is
                # deliberately barred from doing so. See
                # stale_starting_should_promote() for the reasoning.
                elapsed = time.monotonic() - self._starting_since
                if stale_starting_should_promote(elapsed, java_foreground=java_up):
                    self._update_status_display("running")
                    self.status_changed.emit(inst.id, "running")
                    self._update_tps_polling()
                    if self._watchdog:
                        self.watchdog_watch_requested.emit(inst, inst.auto_restart)
                    self._console._append_system(
                        "Never saw the \"Done!\" startup line, but java has "
                        "been running steadily for several minutes -- marking "
                        "the server online."
                    )

        def _check() -> tuple[bool | None, str]:
            running = self._tmux.probe_running(inst)
            tail = ""
            java_up: bool | None = None
            # Only pay for a pane capture / foreground check while genuinely
            # waiting on "Done": this is the fallback path for when log-file
            # parsing misses it.
            if running and expecting == "starting":
                try:
                    tail = self._tmux.capture_pane_tail(inst)
                except Exception:
                    tail = ""
                try:
                    java_up = self._tmux.is_java_foreground(inst)
                except Exception:
                    java_up = None
            java_flag = "1" if java_up is True else "0" if java_up is False else "?"
            return running, java_flag + tail

        self._run_tmux(_check, _done)

    def _set_buttons_enabled(self, enabled: bool) -> None:
        # Hidden, rather than merely disabled, controls are less confusing when
        # no server exists or none is selected.
        for btn in (self._btn_ip, self._btn_start, self._btn_stop):
            btn.setVisible(enabled)
            btn.setEnabled(enabled)

    # World pre-start inspection

    @staticmethod
    def _format_world_size(size_bytes: int) -> str:
        value = float(max(0, size_bytes))
        for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
            if value < 1024.0 or unit == "TiB":
                return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
            value /= 1024.0
        return f"{value:.1f} TiB"

    @staticmethod
    def _format_world_mtime(timestamp: float | None) -> str:
        if timestamp is None:
            return "no saved-file timestamp"
        try:
            return datetime.fromtimestamp(timestamp).astimezone().strftime(
                "%Y-%m-%d %H:%M"
            )
        except (OverflowError, OSError, ValueError):
            return "timestamp unavailable"

    def _request_world_start_summary(
        self,
        instance: ServerInstance,
        *,
        for_start: bool,
    ) -> None:
        """Run a fresh, read-only world scan and ignore stale instance results."""
        if self._instance is None or self._instance.id != instance.id:
            return
        self._world_summary_generation += 1
        generation = self._world_summary_generation

        thread = QThread()
        thread.setObjectName("CrucibleWorldStartSummaryThread")
        worker = _WorldStartSummaryWorker(instance, generation, for_start)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_world_start_summary_ready)
        # QThread objects live in the GUI thread. Quit directly from the
        # worker so shutdown can wait without needing the GUI event loop.
        worker.finished.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        worker.finished.connect(worker.deleteLater)

        def _cleanup(t=thread, w=worker) -> None:
            if t in self._world_summary_threads:
                self._world_summary_threads.remove(t)
            if w in self._world_summary_workers:
                self._world_summary_workers.remove(w)

        connect_thread_cleanup(thread, _cleanup)
        self._world_summary_threads.append(thread)
        self._world_summary_workers.append(worker)
        thread.start()

    def _render_world_start_summary(self, summary: WorldStartSummary) -> None:
        state_labels = {
            "existing": "Existing",
            "new": "New - generated on Start",
            "incomplete": "Incomplete",
            "unsafe": "Unsafe selection",
            "unavailable": "Could not verify",
        }
        state = state_labels.get(summary.state, "Unknown")
        size = self._format_world_size(summary.size_bytes)
        modified = self._format_world_mtime(summary.newest_file_mtime)
        text = (
            f"World: {summary.world_name} - {state} - {size} - "
            f"modified {modified}"
        )
        if summary.selection_changed:
            text = (
                f"World selection changed: {summary.previous_world_name} -> "
                f"{summary.world_name}"
            )
            color = theme.RED
        elif summary.unexpected_empty:
            text = (
                f"Check world selection: {summary.world_name} is {state.lower()}; "
                f"other developed saves exist ({', '.join(summary.other_developed_worlds[:3])})"
            )
            if len(summary.other_developed_worlds) > 3:
                text += f" and {len(summary.other_developed_worlds) - 3} more"
            color = theme.RED
        elif summary.state in {"unsafe", "unavailable"}:
            color = theme.RED
        else:
            color = theme.SUBTEXT
        self._world_summary_label.setText(text)
        self._world_summary_label.setStyleSheet(
            f"color: {color}; font-size: 11px; "
            + ("font-weight: 700;" if color == theme.RED else "")
        )

        details = [
            f"World folder: {summary.world_path}",
            f"State: {state}",
            f"Approximate size: {size}",
            f"Newest world-file modification: {modified}",
            f"Region files: {summary.region_files}",
            f"Player data files: {summary.player_files}",
            f"Previously started world: {summary.previous_world_name or 'not recorded'}",
            (
                "Other developed worlds: "
                + (", ".join(summary.other_developed_worlds) or "none detected")
            ),
            (
                "The timestamp is the newest regular world-file modification; "
                "it is not proof of a clean server shutdown."
            ),
        ]
        if summary.error:
            details.append(f"Inspection error: {summary.error}")
        self._world_summary_label.setToolTip("\n".join(details))
        self._world_summary_label.setAccessibleDescription("\n".join(details))

    def _confirm_world_before_start(self, summary: WorldStartSummary) -> bool:
        """Require explicit confirmation when selected-world intent is uncertain."""
        if not summary.requires_confirmation:
            return summary.state == "existing"

        if summary.selection_changed:
            explanation = (
                f"The last recorded start used '{summary.previous_world_name}', "
                f"but server.properties now selects '{summary.world_name}'.\n\n"
                "Crucible will start only the newly selected folder. The previously "
                "used world and other saved worlds will remain untouched."
            )
        elif summary.other_developed_worlds:
            others = ", ".join(summary.other_developed_worlds[:6])
            if len(summary.other_developed_worlds) > 6:
                others += f", and {len(summary.other_developed_worlds) - 6} more"
            previous = summary.previous_world_name or "not recorded yet"
            explanation = (
                f"The configured folder '{summary.world_name}' is {summary.state}. "
                f"The previously started world is {previous}. Other developed "
                f"world saves are present: {others}.\n\n"
                "Starting now will open or generate only the configured folder. "
                "The other world folders will remain untouched."
            )
        elif summary.state == "new":
            explanation = (
                f"The configured folder '{summary.world_name}' does not exist yet. "
                "Minecraft will generate it when the server starts. No other "
                "developed world folder was detected in this server directory."
            )
        else:
            explanation = (
                f"The configured folder '{summary.world_name}' appears incomplete "
                "and has no developed region or player data. Starting may continue "
                "this folder or generate a fresh world."
            )

        box = QMessageBox(self)
        box.setIcon(
            QMessageBox.Icon.Warning
            if summary.other_developed_worlds or summary.state == "incomplete"
            or summary.selection_changed
            else QMessageBox.Icon.Information
        )
        box.setWindowTitle("Confirm world before start")
        box.setText(f"Crucible is configured to start '{summary.world_name}'.")
        box.setInformativeText(explanation)
        start_button = box.addButton(
            "Start selected world", QMessageBox.ButtonRole.AcceptRole
        )
        cancel_button = box.addButton(
            QMessageBox.StandardButton.Cancel
        )
        box.setDefaultButton(cancel_button)
        box.exec()
        return box.clickedButton() is start_button

    def _on_world_start_summary_ready(
        self,
        instance_id: str,
        generation: int,
        summary: WorldStartSummary,
        for_start: bool,
    ) -> None:
        if generation != self._world_summary_generation:
            return
        if self._instance is None or self._instance.id != instance_id:
            return
        self._render_world_start_summary(summary)
        if not for_start or self._world_start_pending_instance_id != instance_id:
            return
        self._world_start_pending_instance_id = None

        if self._current_status != "stopped":
            self._btn_start.setText("Start")
            self._btn_start.setEnabled(False)
            self.show_feedback(
                "Start was cancelled because the server is no longer confirmed stopped."
            )
            return
        if self._instance.world_level_name() != summary.world_name:
            self._btn_start.setText("Start")
            self._btn_start.setEnabled(True)
            self.show_feedback(
                "World selection changed during inspection. Review it again before starting."
            )
            self._request_world_start_summary(self._instance, for_start=False)
            return

        if summary.state in {"unsafe", "unavailable"}:
            QMessageBox.warning(
                self,
                "World selection could not be verified",
                "Crucible did not start the server because it could not safely "
                "verify the configured world folder.\n\n"
                + (summary.error or str(summary.world_path)),
            )
            self._btn_start.setText("Start")
            self._btn_start.setEnabled(self._current_status == "stopped")
            return

        if not self._confirm_world_before_start(summary):
            self._btn_start.setText("Start")
            self._btn_start.setEnabled(self._current_status == "stopped")
            return
        self._begin_start_after_world_check(instance_id, summary.world_name)

    # Button actions

    def _preflight_properties(self, inst) -> None:
        """Auto-repair crash-causing server.properties values before launch.

        Catches the classic blank/garbled numeric setting (e.g. server-port=)
        that makes Minecraft die with NumberFormatException before boot.
        """
        try:
            from ..data import properties as _props
            props_path = inst.path_obj / "server.properties"
            if not _props.has_blocking_errors(
                props_path, minecraft_version=inst.effective_minecraft_version()
            ):
                return
            res = _props.autorepair_file(
                props_path, only_errors=True, minecraft_version=inst.effective_minecraft_version()
            )
            if res.changed:
                QMessageBox.information(
                    self, "Fixed server settings",
                    "Crucible auto-corrected settings that would have crashed the "
                    "server before it started:\n\n"
                    + "\n".join(f"  •  {k}: '{o}' → '{n}'" for k, o, n in res.changed)
                    + "\n\nA backup was saved as server.properties.bak.",
                )
        except Exception:
            pass

    def _choose_fml_query_result(self, inst: ServerInstance) -> str | None:
        """Choose a Forge/FML startup answer entirely in the GUI."""
        if inst.fml_query_result in {"confirm", "cancel"}:
            return inst.fml_query_result
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Forge startup question")
        box.setText("How should Forge handle startup confirmation questions?")
        box.setInformativeText(
            "Older Forge servers can pause and ask for confirm or cancel. "
            "Continue accepts Forge's proposed registry/world changes. "
            "Cancel rejects them and may stop startup."
        )
        yes = box.addButton("Continue startup", QMessageBox.ButtonRole.AcceptRole)
        no = box.addButton("Cancel Forge changes", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Don't start", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(yes)
        box.exec()
        if box.clickedButton() is yes:
            return "confirm"
        if box.clickedButton() is no:
            return "cancel"
        return None

    def _do_start(self) -> None:
        if self._current_status != "stopped":
            self.show_feedback(
                "Start is available only after the server is confirmed stopped."
            )
            return
        mods_busy = self._mods is not None and self._mods.has_active_operation()
        setup_busy = self._setup is not None and self._setup.has_active_operation()
        if mods_busy or setup_busy:
            QMessageBox.information(
                self,
                "Operation in progress",
                "Wait for mod or setup operations to finish before starting this server.",
            )
            return
        if not self._instance:
            return
        if self._world_start_pending_instance_id is not None:
            return

        inst = self._instance
        self._world_start_pending_instance_id = inst.id
        self._btn_start.setEnabled(False)
        self._btn_start.setText("Checking world…")
        self._request_world_start_summary(inst, for_start=True)

    def _begin_start_after_world_check(
        self, instance_id: str, inspected_world_name: str
    ) -> None:
        """Continue only after the selected world remains the inspected folder."""
        inst = self._instance
        if inst is None or inst.id != instance_id:
            return
        if self._current_status != "stopped":
            self._btn_start.setText("Start")
            self._btn_start.setEnabled(False)
            self.show_feedback(
                "Start was cancelled because the server is no longer confirmed stopped."
            )
            return
        if inst.world_level_name() != inspected_world_name:
            self._btn_start.setText("Start")
            self._btn_start.setEnabled(True)
            self.show_feedback(
                "World selection changed during inspection. Review it again before starting."
            )
            self._request_world_start_summary(inst, for_start=False)
            return
        fml_choice = self._choose_fml_query_result(inst)
        if fml_choice is None:
            self._btn_start.setText("Start")
            self._btn_start.setEnabled(self._current_status == "stopped")
            return
        # The FML prompt may remain open while server.properties is edited
        # outside Crucible. Recheck the target immediately before dispatching
        # the tmux start command; never silently start an uninspected folder.
        if self._current_status != "stopped":
            self._btn_start.setText("Start")
            self._btn_start.setEnabled(False)
            self.show_feedback(
                "Start was cancelled because the server is no longer confirmed stopped."
            )
            return
        if inst.world_level_name() != inspected_world_name:
            self._btn_start.setText("Start")
            self._btn_start.setEnabled(self._current_status == "stopped")
            self.show_feedback(
                "World selection changed before start. Review it again before starting."
            )
            self._request_world_start_summary(inst, for_start=False)
            return
        self._btn_start.setEnabled(False)
        self._btn_start.setText("Starting…")
        self._preflight_properties(inst)

        def _on_done(ok: bool, msg: str) -> None:
            if ok:
                inst.extra["last_started_world"] = inspected_world_name
                self._manager.update_instance(inst)
                # Session created - enter "starting" state.
                # Header transitions to ONLINE only after the log watcher
                # sees the server's Done line.
                self._update_status_display("starting")
                self.status_changed.emit(inst.id, "running")
            else:
                QMessageBox.critical(self, "Could not start server", msg)
                self._btn_start.setEnabled(self._current_status == "stopped")
            self._btn_start.setText("Start")

        self._run_tmux(
            lambda: self._tmux.start(inst, fml_query_result=fml_choice),
            _on_done,
        )

    def _restore_after_failed_stop(
        self,
        inst: ServerInstance,
        *,
        auto_restart: bool | None = None,
    ) -> None:
        """Resume monitoring without auto-restarting a wrapper still shutting down."""
        if self._instance is not inst:
            return
        self._update_status_display("running")
        self.status_changed.emit(inst.id, "running")
        if self._watchdog:
            self.watchdog_watch_requested.emit(
                inst,
                inst.auto_restart if auto_restart is None else auto_restart,
            )

    def _do_stop(self, *, allow_force: bool = True) -> None:
        if (
            not self._instance
            or self._current_status not in ("running", "starting")
        ):
            return
        inst = self._instance
        if self._watchdog:
            self.watchdog_unwatch_requested.emit(inst.id)
        self._manual_stop_generation += 1
        self._update_status_display("stopping")
        self.status_changed.emit(inst.id, "stopping")
        self._tps_timer.stop()
        self._btn_stop.setEnabled(False)
        self._btn_stop.setText("Stopping…")

        stop_state: dict[str, bool | None] = {}

        def _stop() -> tuple[bool, str]:
            ok, message = self._tmux.stop(inst, graceful=True, timeout_s=90)
            if not ok:
                running = self._tmux.probe_running(inst)
                stop_state["running"] = running
                stop_state["java_up"] = (
                    self._tmux.is_java_foreground(inst)
                    if running is True else None
                )
            return ok, message

        def _on_done(ok: bool, msg: str) -> None:
            if ok:
                self._update_status_display("stopped")
                self.status_changed.emit(inst.id, "stopped")
                self.watchdog_stop_completed_requested.emit(inst.id)
                self._btn_stop.setText("Stop")
                self._btn_stop.setEnabled(False)
                return

            if not allow_force:
                self._restore_after_failed_stop(
                    inst,
                    auto_restart=(
                        inst.auto_restart if stop_state.get("java_up") is True else False
                    ),
                )
                self._console._append_system(
                    f"Graceful Stop did not complete: {msg}"
                )
                self.action_feedback_requested.emit(
                    "Could not stop server", msg, True
                )
                self._btn_stop.setText("Stop")
                self._btn_stop.setEnabled(
                    self._current_status in ("running", "starting")
                )
                return

            reply = QMessageBox.question(
                self,
                "Could not stop server",
                f"{msg}\n\nForce-kill? (no world save)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            )
            if reply == QMessageBox.StandardButton.Yes:
                def _on_kill(ok2: bool, msg2: str) -> None:
                    if ok2:
                        self._update_status_display("stopped")
                        self.status_changed.emit(inst.id, "stopped")
                        self.watchdog_stop_completed_requested.emit(inst.id)
                    else:
                        self._restore_after_failed_stop(
                            inst,
                            auto_restart=(
                                inst.auto_restart
                                if stop_state.get("java_up") is True else False
                            ),
                        )
                        QMessageBox.critical(self, "Force-kill failed", msg2)
                    self._btn_stop.setText("Stop")
                    self._btn_stop.setEnabled(
                        self._current_status in ("running", "starting")
                    )

                self._run_tmux(
                    lambda: self._tmux.stop(inst, graceful=False), _on_kill
                )
            else:
                self._restore_after_failed_stop(
                    inst,
                    auto_restart=(
                        inst.auto_restart if stop_state.get("java_up") is True else False
                    ),
                )
                self._btn_stop.setText("Stop")
                self._btn_stop.setEnabled(
                    self._current_status in ("running", "starting")
                )

        self._run_tmux(_stop, _on_done)

    def _do_attach(self) -> None:
        if not self._instance:
            return
        ok, msg = self._tmux.attach(self._instance)
        if not ok:
            QMessageBox.warning(self, "Attach", msg)

    # Cleanup

    def _has_mutating_operations(self) -> bool:
        """True while a server or user-data operation is in progress."""
        tmux_busy = any(t.isRunning() for t in self._worker_threads)
        world_busy = self._world is not None and self._world.has_active_operation()
        setup_busy = self._setup is not None and self._setup.has_active_operation()
        mods_busy = self._mods is not None and self._mods.has_active_operation()
        admission_busy = self._admission is not None and self._admission.busy
        return tmux_busy or world_busy or setup_busy or mods_busy or admission_busy

    def has_active_operations(self) -> bool:
        """True while close/removal could interrupt a mutating operation."""
        return self._has_mutating_operations()

    def shutdown(self) -> None:
        """Stop worker-owned timers and safely join read-only summary scans."""
        if self._notes is not None:
            self._notes.flush()
        if self._admission is not None:
            self._admission.shutdown()
        # World summaries are read-only and should never veto a close event.
        # Invalidate queued results, then join their workers before the panel is
        # destroyed so Qt cannot see a live QThread whose owner was collected.
        self._world_summary_generation += 1
        self._world_start_pending_instance_id = None
        for thread in tuple(self._world_summary_threads):
            if thread.isRunning() and not thread.wait(2_000):
                thread.wait()
        self._world_summary_threads.clear()
        self._world_summary_workers.clear()
        self._tps_timer.stop()
        self._transition_timer.stop()
        self._stop_watcher()
        if self._watchdog is not None and self._wd_thread is not None:
            if self._wd_thread.isRunning():
                QMetaObject.invokeMethod(
                    self._watchdog, "stop", Qt.ConnectionType.BlockingQueuedConnection
                )
            self._watchdog = None
            self._wd_thread.quit()
            # Same rationale as _stop_watcher(): a timed-out wait() does
            # NOT mean the thread stopped, so never null the reference on
            # a timeout alone -- fall back to an unbounded wait first.
            if not self._wd_thread.wait(2000):
                self._wd_thread.wait()
            self._wd_thread = None

    def closeEvent(self, event) -> None:
        if self.has_active_operations():
            event.ignore()
            return
        self.shutdown()
        super().closeEvent(event)
