"""The offscreen screenshot helper should render real UI without desktop interaction."""
import os
import subprocess
import sys
from pathlib import Path


def test_capture_ui_previews_writes_expected_pngs(tmp_path):
    repo = Path(__file__).resolve().parents[1]
    script = repo / "scripts" / "capture_ui_previews.py"
    env = {
        **os.environ,
        "QT_QPA_PLATFORM": "offscreen",
        "PYTHONPATH": str(repo),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    result = subprocess.run(
        [sys.executable, str(script), "--output", str(tmp_path)],
        check=False,
        env=env,
        capture_output=True,
        text=True,
        # Capturing 25 real Qt states can exceed 25s on a loaded CI runner,
        # especially under newer Python runtimes. This is a slow QA artifact
        # check, not a latency-sensitive unit test.
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr

    expected = (
        "main-empty.png",
        "add-server-menu.png",
        "server-appearance-dialog.png",
        "main-selected.png",
        "main-selected-compact.png",
        "workspace-console.png",
        "workspace-mods.png",
        "workspace-mods-compact.png",
        "workspace-mod-keyboard-focus.png",
        "workspace-players.png",
        "workspace-players-keyboard-focus.png",
        "workspace-admission-not-installed.png",
        "workspace-world.png",
        "workspace-world-recovery.png",
        "workspace-world-recovery-compact.png",
        "workspace-diagnostics.png",
        "workspace-keyboard-focus.png",
        "server-rail-context-menu.png",
        "create-server.png",
        "import-files.png",
        "install-modpack.png",
        "add-mod-icons-first-page.png",
        "add-mod-icons-missing-detail.png",
        "add-mod-icons-later-page.png",
        "add-mod-icons-selected-detail.png",
    )
    for filename in expected:
        path = tmp_path / filename
        assert path.is_file(), filename
        data = path.read_bytes()
        assert data.startswith(b"\x89PNG\r\n\x1a\n"), filename
        assert len(data) > 1_000, filename

    assert "Captured 25 UI previews" in result.stdout
