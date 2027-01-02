"""One-shot, fail-closed installer invoked asynchronously by the Crucible UI."""
from __future__ import annotations

import argparse
import json
import signal
import subprocess
import sys
from pathlib import Path

from ..data.instance_model import ServerInstance
from ..process.tmux_manager import TmuxManager
from .manager import cli_script, inspect_instance, install_instance, set_enabled


def _ensure_stopped(instance: ServerInstance) -> None:
    tmux = TmuxManager()
    session = tmux.probe_running(instance)
    if session is True:
        raise RuntimeError("the server tmux session is present; stop the server before installing mods")
    if session is None:
        raise RuntimeError("Crucible could not verify the tmux session; installation was refused")
    pids = tmux._unmanaged_pids(instance)
    if pids is None:
        raise RuntimeError("the process inventory is incomplete; installation was refused")
    if pids:
        raise RuntimeError(
            "a matching Minecraft JVM is running outside the managed tmux session "
            f"(PID(s): {', '.join(map(str, pids))}); installation was refused"
        )


def _close_window_before_replace(instance: ServerInstance) -> None:
    root = Path(instance.path).expanduser().resolve(strict=True)
    completed = subprocess.run(
        [
            sys.executable,
            str(cli_script()),
            "--server-root", str(root),
            "--state-dir", str(root / ".temporary-admission"),
            "--stop",
            "--json",
        ],
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            "could not safely close the existing admission window before updating: "
            + (completed.stderr.strip() or completed.stdout.strip() or "CLI failed")
        )
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("admission stop command returned invalid JSON; update was refused") from exc
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise RuntimeError(
            "could not verify that the existing admission window was closed; update was refused"
        )


def _terminate(signum, _frame) -> None:
    raise SystemExit(128 + signum)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--action", choices=("install", "enable", "disable"), required=True)
    parser.add_argument("--server-root", required=True)
    parser.add_argument("--pack-version", required=True)
    parser.add_argument("--instance-id", required=True)
    parser.add_argument("--tmux-session", required=True)
    parser.add_argument("--minecraft-version", required=True)
    parser.add_argument("--loader", required=True)
    parser.add_argument("--loader-version", required=True)
    args = parser.parse_args(argv)
    try:
        root = Path(args.server_root).expanduser().resolve(strict=True)
        instance = ServerInstance(
            str(root),
            "Crucible admission manager",
            version=args.pack_version,
            id=args.instance_id,
            tmux_session=args.tmux_session,
            minecraft_version=args.minecraft_version,
            loader=args.loader,
            loader_version=args.loader_version,
        )
        if (
            instance.version.strip() != "2.9.0"
            or instance.effective_minecraft_version() != "1.7.10"
            or instance.effective_loader() != "forge"
            or instance.loader_version != "10.13.4.1614"
        ):
            raise ValueError(
                "Temporary Admission currently supports only GTNH 2.9.0 / Minecraft 1.7.10 / Forge 10.13.4.1614"
            )
        _ensure_stopped(instance)
        if args.action == "install":
            inspection = inspect_instance(instance)
            if (
                inspection.state_dir_compatible
                and inspection.config_status == "enabled"
                and inspection.jar_status in {"missing", "update_available"}
            ):
                _close_window_before_replace(instance)
            message = install_instance(instance)
        else:
            message = set_enabled(instance, args.action == "enable")
        print(json.dumps({"ok": True, "message": message}, separators=(",", ":")))
        return 0
    except (OSError, RuntimeError, ValueError, TypeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, separators=(",", ":")))
        return 2


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _terminate)
    raise SystemExit(main())
