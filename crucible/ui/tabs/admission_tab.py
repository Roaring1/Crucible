"""Lazy Crucible workspace page for Temporary Admission."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from PyQt6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer
from PyQt6.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...admission.manager import (
    AdmissionInspection,
    cli_script,
    inspect_instance,
)
from ...data.instance_model import ServerInstance
from .. import theme


class AdmissionTab(QWidget):
    """Manage the verified Forge 1.7.10 admission adapter without shell commands."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._instance: ServerInstance | None = None
        self._server_status = "unknown"
        self._inspection: AdmissionInspection | None = None
        self._state: dict | None = None
        self._state_verified = False
        self._busy = False
        self._operation = ""
        self._buffer = bytearray()
        self._page_active = False
        self._message = ""

        self._process = QProcess(self)
        self._process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._process.readyReadStandardOutput.connect(self._read_process_output)
        self._process.finished.connect(self._process_finished)
        self._process.errorOccurred.connect(self._process_error)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(5_000)
        self._refresh_timer.timeout.connect(self.refresh)

        self._build_ui()
        self._render()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        title = QLabel("TEMPORARY ADMISSION")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 13px; font-weight: 700; letter-spacing: 1px;"
        )
        layout.addWidget(title)

        intro = QLabel(
            "Experimental: verified only for GTNH 2.9.0 / Minecraft 1.7.10 / Forge 10.13.4.1614. "
            "Open a short, account-limited admission window; new players still pass "
            "Minecraft's authenticated login, ban, capacity and native whitelist checks."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {theme.SUBTEXT};")
        layout.addWidget(intro)

        self._status = QLabel("Select a supported server.")
        self._status.setObjectName("AdmissionStatus")
        self._status.setWordWrap(True)
        self._status.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 14px; font-weight: 600; padding: 10px; "
            f"background: {theme.SURFACE0}; border-radius: 6px;"
        )
        layout.addWidget(self._status)

        self._detail = QLabel("")
        self._detail.setObjectName("AdmissionDetail")
        self._detail.setWordWrap(True)
        self._detail.setStyleSheet(f"color: {theme.SUBTEXT};")
        layout.addWidget(self._detail)

        limits = QFormLayout()
        limits.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self._count_label = QLabel("Admission limit")
        self._duration_label = QLabel("Window duration")
        self._count = QSpinBox()
        self._count.setRange(1, 50)
        self._count.setValue(1)
        self._count.setSuffix(" account(s)")
        self._count.setAccessibleName("Maximum new accounts admitted in this window")
        self._duration = QSpinBox()
        self._duration.setRange(1, 3600)
        self._duration.setValue(60)
        self._duration.setSuffix(" seconds")
        self._duration.setAccessibleName("Admission window duration in seconds")
        limits.addRow(self._count_label, self._count)
        limits.addRow(self._duration_label, self._duration)
        layout.addLayout(limits)

        actions = QHBoxLayout()
        self._install = QPushButton("Install")
        self._enable = QPushButton("Enable")
        self._disable = QPushButton("Disable")
        self._open = QPushButton("Open window")
        self._close = QPushButton("Close window")
        self._refresh = QPushButton("Refresh")
        self._install.setObjectName("PrimaryButton")
        self._open.setObjectName("PrimaryButton")
        self._close.setObjectName("DangerButton")
        for button in (
            self._install, self._enable, self._disable,
            self._open, self._close, self._refresh,
        ):
            button.setMinimumHeight(38)
            actions.addWidget(button)
        layout.addLayout(actions)

        self._install.clicked.connect(self._confirm_install)
        self._enable.clicked.connect(self._confirm_enable)
        self._disable.clicked.connect(self._confirm_disable)
        self._open.clicked.connect(self._open_window)
        self._close.clicked.connect(self._close_window)
        self._refresh.clicked.connect(self.refresh)
        layout.addStretch(1)

    @property
    def busy(self) -> bool:
        return self._busy or self._process.state() != QProcess.ProcessState.NotRunning

    def load(self, instance: ServerInstance, server_status: str = "unknown") -> None:
        self._instance = instance
        self._server_status = server_status
        self._state = None
        self._state_verified = False
        self._message = ""
        self.refresh()

    def set_server_status(self, status: str) -> None:
        self._server_status = status
        self._render()
        if status == "running" and self._page_active:
            self.refresh()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._page_active = True
        self.refresh()

    def hideEvent(self, event) -> None:
        self._page_active = False
        self._refresh_timer.stop()
        super().hideEvent(event)

    def refresh(self) -> None:
        if self._instance is None or self.busy:
            self._render()
            return
        try:
            self._inspection = inspect_instance(self._instance)
        except (OSError, RuntimeError, ValueError, TypeError) as exc:  # defensive UI boundary
            self._inspection = None
            self._message = f"Inspection failed safely: {exc}"
            self._render()
            return
        inspection = self._inspection
        if (
            inspection.supported
            and inspection.jar_status in {"verified", "update_available", "missing"}
            and inspection.config_status == "enabled"
            and inspection.state_dir_compatible
        ):
            self._run_cli("status", ["--status"])
        else:
            self._state = None
            self._state_verified = False
            self._render()

    def _run_cli(self, operation: str, arguments: list[str]) -> None:
        if self._instance is None or self.busy:
            return
        root = self._instance.path
        try:
            script = cli_script()
        except (OSError, RuntimeError, ValueError) as exc:
            self._state_verified = False
            self._message = f"Admission helper verification failed: {exc}"
            self._render()
            return
        self._operation = operation
        self._buffer.clear()
        self._busy = True
        if operation != "status":
            self._message = ""
        self._render()
        self._process.setWorkingDirectory(root)
        self._process.setProgram(sys.executable)
        self._process.setArguments([
            str(script),
            "--server-root", root,
            "--state-dir", str(Path(root) / ".temporary-admission"),
            "--json",
            *arguments,
        ])
        self._process.start()

    def _run_installer(self, action: str) -> None:
        if self._instance is None or self.busy:
            return
        instance = self._instance
        version = instance.effective_minecraft_version() or ""
        loader = instance.effective_loader() or ""
        self._operation = action
        self._buffer.clear()
        self._busy = True
        self._message = ""
        self._render()
        self._process.setWorkingDirectory(instance.path)
        self._process.setProgram(sys.executable)
        environment = QProcessEnvironment.systemEnvironment()
        package_root = str(Path(__file__).resolve().parents[3])
        existing_pythonpath = environment.value("PYTHONPATH")
        environment.insert(
            "PYTHONPATH",
            package_root + (os.pathsep + existing_pythonpath if existing_pythonpath else ""),
        )
        self._process.setProcessEnvironment(environment)
        self._process.setArguments([
            "-m", "crucible.admission.installer",
            "--action", action,
            "--server-root", instance.path,
            "--pack-version", instance.version,
            "--instance-id", instance.id,
            "--tmux-session", instance.tmux_session,
            "--minecraft-version", version,
            "--loader", loader,
            "--loader-version", instance.loader_version,
        ])
        self._process.start()

    def _read_process_output(self) -> None:
        self._buffer.extend(bytes(self._process.readAllStandardOutput()))

    def _process_error(self, _error) -> None:
        if self._process.state() == QProcess.ProcessState.NotRunning:
            self._finish_failure(self._process.errorString())

    def _process_finished(self, exit_code: int, _exit_status) -> None:
        self._read_process_output()
        operation = self._operation
        self._busy = False
        self._operation = ""
        try:
            payload = json.loads(self._buffer.decode("utf-8", errors="replace"))
            if not isinstance(payload, dict):
                raise TypeError("the admission helper returned an invalid response")
            if exit_code != 0 or payload.get("ok") is not True:
                raise RuntimeError(str(payload.get("error") or "admission operation failed"))
            if operation in {"disable-after-stop", "install-after-stop"}:
                self._message = "Active window closed; continuing the requested stopped-server operation."
                self._render()
                self._run_installer(
                    "disable" if operation == "disable-after-stop" else "install"
                )
                return
            if operation == "status":
                state = payload.get("state")
                self._state = state if isinstance(state, dict) else None
                self._state_verified = True
                self._inspection = (
                    inspect_instance(self._instance) if self._instance is not None else None
                )
                self._render()
                active = bool(self._state and self._state.get("status") == "active")
                if active and self._page_active:
                    self._refresh_timer.start()
                else:
                    self._refresh_timer.stop()
                return
            self._message = str(payload.get("message") or {
                "start": "Admission window opened.",
                "stop": "Admission window closed.",
            }.get(operation, "Admission settings updated."))
        except (ValueError, RuntimeError, TypeError) as exc:
            self._message = str(exc)
            if operation == "status":
                self._state = None
                self._state_verified = False
        self._refresh_timer.stop()
        self._render()
        if operation != "status":
            self.refresh()

    def _finish_failure(self, message: str) -> None:
        self._busy = False
        self._operation = ""
        self._message = message or "Could not start the admission helper."
        self._state = None
        self._state_verified = False
        self._refresh_timer.stop()
        self._render()

    def _confirm_install(self) -> None:
        updating = bool(
            self._inspection
            and self._inspection.jar_status == "update_available"
        )
        title = "Update Temporary Admission" if updating else "Install Temporary Admission"
        message = (
            "Replace the known previous release with the pinned current JAR? "
            "The existing per-server config will be preserved. The server must be stopped."
            if updating else
            "Install the pinned Forge 1.7.10 server mod and create a disabled "
            "per-server config? The server must be stopped."
        )
        message += " Crucible will not start or restart it, change server.properties, or change networking."
        if QMessageBox.question(
            self, title, message,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) == QMessageBox.StandardButton.Yes:
            if updating and self._inspection.config_status == "enabled":
                if not self._state_verified:
                    self._message = "Cannot update until the current admission state has been verified."
                    self._render()
                    return
                if self._state and self._state.get("status") == "active":
                    self._run_cli("install-after-stop", ["--stop"])
                    return
            self._run_installer("install")

    def _confirm_enable(self) -> None:
        if QMessageBox.question(
            self,
            "Enable Temporary Admission",
            "Enable the admission hook for the next server startup? "
            "The server must be stopped. Crucible will not start or restart it.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) == QMessageBox.StandardButton.Yes:
            self._run_installer("enable")

    def _confirm_disable(self) -> None:
        if QMessageBox.question(
            self,
            "Disable Temporary Admission",
            "Close any active admission window and disable the hook for the next "
            "server startup? The server must be stopped.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) == QMessageBox.StandardButton.Yes:
            self._run_cli("disable-after-stop", ["--stop"])

    def _open_window(self) -> None:
        if self._instance is None or self._inspection is None:
            return
        if self._server_status != "running" or not self._inspection.runtime_ready:
            return
        self._run_cli("start", [
            "--count", str(self._count.value()),
            "--duration", str(self._duration.value()),
        ])

    def _close_window(self) -> None:
        self._run_cli("stop", ["--stop"])

    def _render(self) -> None:
        inspection = self._inspection
        if inspection is None:
            self._status.setText("Select a server")
            self._detail.setText("Admission controls are per-server.")
            for button in (
                self._install, self._enable, self._disable,
                self._open, self._close, self._refresh,
            ):
                button.setVisible(False)
            self._count_label.setVisible(False)
            self._duration_label.setVisible(False)
            self._count.setVisible(False)
            self._duration.setVisible(False)
            return
        state = self._state or {}
        supported = bool(inspection and inspection.supported)
        installed = bool(inspection and inspection.installed)
        configured = bool(inspection and inspection.configured)
        enabled = bool(inspection and inspection.enabled)
        active = state.get("status") == "active"
        ready = bool(inspection and inspection.runtime_ready)
        stopped = self._server_status == "stopped"
        running = self._server_status == "running"

        if self._instance is None:
            headline, detail = "Select a server", "Admission controls are per-server."
        elif not supported:
            headline = "Not available for this server"
            detail = inspection.reason if inspection else "Server inspection unavailable."
        elif inspection.config_status == "invalid":
            headline = "Configuration needs attention"
            detail = inspection.detail
        elif inspection.jar_status == "update_available":
            headline = "Update available"
            detail = inspection.detail or (
                "A known previous Temporary Admission release is installed. "
                "Update while the server is stopped to receive surgical crash recovery "
                "and live runtime verification."
            )
        elif inspection.jar_status in {"mismatch", "unsafe", "invalid", "unreadable"}:
            headline = "Installation needs attention"
            detail = inspection.detail or f"JAR state: {inspection.jar_status}."
        elif not installed:
            headline = "Not installed"
            detail = "Install the pinned server mod. Installation is allowed only after Crucible verifies the server is stopped."
        elif inspection.jar_status == "missing" and enabled:
            headline = "Admission enabled · JAR missing"
            detail = "Close any active window, disable admission, then restore the pinned JAR. Crucible will not install a missing runtime while its config remains enabled."
        elif not configured:
            headline = "Installed · not configured"
            detail = "Create the per-server admission configuration; it will remain disabled until you explicitly enable it."
        elif not enabled:
            headline = "Installed · admission disabled"
            detail = inspection.detail or (
                "Enable the hook for the next server startup. "
                "online-mode and the native whitelist must remain enabled."
            )
        elif not inspection.state_dir_compatible:
            headline = "Custom state directory is unsupported"
            detail = inspection.detail
        elif not inspection.mixin_provider:
            headline = "Mixin provider not detected"
            detail = inspection.detail or "Install a compatible Mixin 0.8+ provider before opening an admission window."
        elif not (inspection.online_mode and inspection.whitelist):
            headline = "Unsafe server authentication settings"
            detail = "Admission is blocked unless online-mode=true and white-list=true."
        elif not running:
            headline = "Enabled · server is not running"
            detail = "Start the server normally. Crucible will verify the live JVM, login Mixin, security settings and recovery marker before allowing a window."
        elif not ready:
            headline = "Waiting for verified runtime"
            detail = "The current server process has not produced a valid runtime-ready marker. Restart only after checking the server's startup log."
        elif not self._state_verified:
            headline = "Admission state unavailable"
            detail = "Crucible could not verify the current admission session. Refresh or inspect the private state files; opening is blocked."
        elif active:
            admitted = len(state.get("admissions", []))
            limit = state.get("requested_count", "?")
            remaining = state.get("remaining_seconds")
            headline = f"Admission window active · {admitted}/{limit} admitted"
            detail = (
                f"{remaining} seconds remaining. The window closes automatically "
                "when its timer expires or its admission limit is reached."
                if isinstance(remaining, int)
                else "The active window is being monitored."
            )
        else:
            headline = "Ready to admit"
            detail = "Open a bounded window. Existing whitelist members, operators, bans and server capacity remain governed by the server."

        if self._message:
            detail = f"{detail}\n\n{self._message}" if detail else self._message
        self._status.setText(headline)
        self._detail.setText(detail)

        can_mutate_config = (
            supported and inspection.config_status in {"enabled", "disabled"}
            and inspection.state_dir_compatible and stopped and not self.busy
        )
        state_safe_for_update = bool(
            inspection is not None and (
                inspection.jar_status != "update_available"
                or inspection.config_status != "enabled"
                or self._state_verified
            )
        )
        config_safe_for_install = (
            inspection.config_status != "invalid"
            and not (
                inspection.jar_status == "missing"
                and inspection.config_status == "enabled"
            )
        )
        can_install = (
            supported and config_safe_for_install and inspection.state_dir_compatible
            and stopped and not self.busy and state_safe_for_update and (
                inspection.jar_status in {"missing", "update_available"}
                or (installed and inspection.config_status == "missing")
            )
        )
        self._install.setVisible(
            supported and config_safe_for_install and (
                inspection.jar_status in {"missing", "update_available"}
                or (installed and inspection.config_status == "missing")
            )
        )
        self._install.setEnabled(
            can_install and inspection.jar_status in {"missing", "verified", "update_available"}
        )
        self._install.setText(
            "Update" if inspection.jar_status == "update_available"
            else "Create config" if installed else "Install"
        )
        current_jar = inspection.jar_status == "verified"
        self._enable.setVisible(
            current_jar and inspection.config_status in {"missing", "disabled"}
        )
        self._enable.setEnabled(
            can_mutate_config and current_jar and inspection.state_dir_compatible
            and inspection.mixin_provider and inspection.online_mode and inspection.whitelist
        )
        self._disable.setVisible(enabled)
        self._disable.setEnabled(can_mutate_config)
        self._open.setVisible(current_jar and enabled and inspection.state_dir_compatible)
        self._open.setEnabled(
            installed and enabled and running and ready and self._state_verified
            and inspection.online_mode and inspection.whitelist and inspection.mixin_provider
            and inspection.state_dir_compatible and not active and not self.busy
        )
        self._close.setVisible(enabled and active)
        self._close.setEnabled(not self.busy)
        self._refresh.setVisible(enabled and inspection.state_dir_compatible)
        self._refresh.setEnabled(installed and enabled and not self.busy)
        self._count_label.setVisible(current_jar and enabled and inspection.state_dir_compatible)
        self._duration_label.setVisible(current_jar and enabled and inspection.state_dir_compatible)
        self._count.setVisible(current_jar and enabled and inspection.state_dir_compatible)
        self._duration.setVisible(current_jar and enabled and inspection.state_dir_compatible)
        controls_ready = (
            installed and enabled and running and ready and self._state_verified
            and inspection.online_mode and inspection.whitelist and inspection.mixin_provider
            and inspection.state_dir_compatible and not active and not self.busy
        )
        self._count.setEnabled(controls_ready)
        self._duration.setEnabled(controls_ready)
        for button in (
            self._install, self._enable, self._disable, self._open,
            self._close, self._refresh,
        ):
            button.setVisible(button.isVisible() and self._instance is not None)

    def shutdown(self) -> None:
        self._refresh_timer.stop()
        if self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.terminate()
            if not self._process.waitForFinished(1_500):
                self._process.kill()
                self._process.waitForFinished(1_500)
