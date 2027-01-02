from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from crucible.admission.manager import AdmissionInspection
from crucible.data.instance_model import ServerInstance
from crucible.ui.tabs import admission_tab as admission_ui


_APP = None


def _app():
    global _APP
    if _APP is None:
        _APP = QApplication.instance() or QApplication([])
    return _APP


def test_open_window_requires_live_runtime_marker_and_running_server(tmp_path):
    _app()
    root = tmp_path / "server"
    root.mkdir()
    instance = ServerInstance(
        str(root), "UI test", version="2.9.0", minecraft_version="1.7.10",
        loader="forge", loader_version="10.13.4.1614", tmux_session="ui-test",
    )
    tab = admission_ui.AdmissionTab()
    tab._instance = instance
    tab._server_status = "running"
    tab._inspection = AdmissionInspection(
        True, "", root, "verified", "enabled", True,
        "test-server", True, True, True, True, False,
    )
    tab._render()
    assert not tab._open.isEnabled()

    tab._inspection = AdmissionInspection(
        True, "", root, "verified", "enabled", True,
        "test-server", True, True, True, True, True,
    )
    tab._state_verified = False
    tab._render()
    assert not tab._open.isEnabled()

    tab._state_verified = True
    tab._render()
    assert tab._open.isEnabled()

    tab._inspection = AdmissionInspection(
        True, "", root, "verified", "enabled", True,
        "test-server", False, True, True, True, True,
    )
    tab._render()
    assert not tab._open.isEnabled()

    tab._inspection = AdmissionInspection(
        True, "", root, "verified", "enabled", True,
        "test-server", True, True, True, True, True,
    )
    tab._state = {
        "status": "active",
        "requested_count": 1,
        "admissions": [],
        "remaining_seconds": 20,
    }
    tab._render()
    assert not tab._open.isEnabled()
    assert tab._close.isEnabled()

    tab._server_status = "stopped"
    tab._state = {"status": "closed"}
    tab._render()
    assert not tab._open.isEnabled()
    tab.shutdown()


def test_known_previous_release_update_requires_verified_session_state(tmp_path):
    _app()
    root = tmp_path / "server"
    root.mkdir()
    instance = ServerInstance(
        str(root), "Update test", version="2.9.0", minecraft_version="1.7.10",
        loader="forge", loader_version="10.13.4.1614", tmux_session="update-test",
    )
    tab = admission_ui.AdmissionTab()
    tab._instance = instance
    tab._server_status = "stopped"
    tab._inspection = AdmissionInspection(
        True, "", root, "update_available", "enabled", True,
        "test-server", True, True, True, True, False,
    )
    tab._state_verified = False
    tab._render()
    assert tab._install.text() == "Update"
    assert not tab._install.isEnabled()
    assert not tab._open.isVisible()

    tab._state_verified = True
    tab._state = {"status": "active", "requested_count": 1, "admissions": []}
    tab._render()
    assert tab._install.isEnabled()
    assert tab._close.isEnabled()
    assert not tab._open.isVisible()
    tab.shutdown()


def test_custom_state_directory_hides_management_controls(tmp_path):
    _app()
    root = tmp_path / "server"
    root.mkdir()
    instance = ServerInstance(
        str(root), "Custom state test", version="2.9.0", minecraft_version="1.7.10",
        loader="forge", loader_version="10.13.4.1614", tmux_session="custom-state",
    )
    tab = admission_ui.AdmissionTab()
    tab._instance = instance
    tab._server_status = "stopped"
    tab._inspection = AdmissionInspection(
        True, "", root, "update_available", "enabled", True,
        "test-server", True, True, True, False, False,
        "Custom state directory is unsupported.",
    )
    tab._state_verified = True
    tab._state = {"status": "active", "requested_count": 1, "admissions": []}
    tab._render()
    assert "Custom state directory" in tab._detail.text()
    assert not tab._install.isEnabled()
    assert not tab._refresh.isVisible()
    assert not tab._open.isVisible()
    assert not tab._close.isVisible()
    assert not tab._disable.isEnabled()
    tab.shutdown()


def test_cli_status_consumes_json_without_shell_parsing(tmp_path):
    _app()
    root = tmp_path / "server"
    root.mkdir()
    script = tmp_path / "fake_listen.py"
    state = {
        "status": "active",
        "session_id": "test-session",
        "target_server": "test-server",
        "requested_count": 2,
        "admissions": [],
        "remaining_seconds": 15,
    }
    script.write_text(
        "import json; print(json.dumps("
        + repr({"ok": True, "action": "status", "state": state})
        + "))",
        encoding="utf-8",
    )
    instance = ServerInstance(
        str(root), "Process test", version="2.9.0", minecraft_version="1.7.10",
        loader="forge", loader_version="10.13.4.1614", tmux_session="process-test",
    )
    tab = admission_ui.AdmissionTab()
    tab._instance = instance
    tab._inspection = AdmissionInspection(
        True, "", root, "verified", "enabled", True,
        "test-server", True, True, True, True, False,
    )
    with patch.object(admission_ui, "cli_script", return_value=script):
        tab._run_cli("status", ["--status"])
        deadline = 5_000
        while tab.busy and deadline > 0:
            QTest.qWait(10)
            deadline -= 10
    assert not tab.busy
    assert tab._state == state
    tab.shutdown()
