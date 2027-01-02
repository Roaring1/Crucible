from __future__ import annotations

import hashlib
import json
import os
import shutil
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest

from crucible.admission import manager
from crucible.data.instance_model import ServerInstance


@pytest.fixture
def server(tmp_path):
    root = tmp_path / "server"
    (root / "mods").mkdir(parents=True)
    with zipfile.ZipFile(root / "mods" / "mixin-provider.jar", "w") as archive:
        archive.writestr("org/spongepowered/asm/mixin/Mixin.class", b"fixture")
        archive.writestr("org/spongepowered/asm/launch/MixinBootstrap.class", b"fixture")
    (root / "server.properties").write_text(
        "online-mode=true\nwhite-list=true\nenable-query=false\nenable-rcon=false\n",
        encoding="ISO-8859-1",
    )
    instance = ServerInstance(
        str(root),
        "Admission test",
        version="2.9.0",
        minecraft_version="1.7.10",
        loader="forge",
        loader_version="10.13.4.1614",
        id="test-instance",
        tmux_session="test-instance",
    )
    jar_bytes = b"verified temporary admission test artifact"
    digest = hashlib.sha256(jar_bytes).hexdigest()
    patcher = patch.object(manager, "JAR_SHA256", digest)
    patcher.start()
    yield root, instance, jar_bytes, digest
    patcher.stop()


def write_config(root: Path, *, enabled: bool = False, server_root: str = "."):
    (root / "listen-server.json").write_text(
        json.dumps({
            "server_id": "test-server",
            "server_root": server_root,
            "enabled": enabled,
        }),
        encoding="utf-8",
    )


def _proc_start_time_ms(pid: int) -> int:
    fields = Path(f"/proc/{pid}/stat").read_text(encoding="ascii").rsplit(")", 1)[1].split()
    start_ticks = int(fields[19])
    boot_time = next(
        int(line.split()[1])
        for line in Path("/proc/stat").read_text(encoding="ascii").splitlines()
        if line.startswith("btime ")
    )
    return int((boot_time + start_ticks / os.sysconf("SC_CLK_TCK")) * 1000)


def test_only_exact_verified_profile_is_supported(server):
    _root, instance, _jar, _digest = server
    inspection = manager.inspect_instance(instance)
    assert inspection.supported
    assert inspection.jar_status == "missing"

    instance.minecraft_version = "1.21.1"
    inspection = manager.inspect_instance(instance)
    assert not inspection.supported
    assert "only GTNH 2.9.0 / Minecraft 1.7.10 / Forge 10.13.4.1614" in inspection.reason

    instance.minecraft_version = "1.7.10"
    instance.loader = "neoforge"
    assert not manager.inspect_instance(instance).supported

    instance.loader = "forge"
    instance.loader_version = "10.13.4.1615"
    inspection = manager.inspect_instance(instance)
    assert not inspection.supported
    assert "10.13.4.1614" in inspection.reason

    instance.loader_version = "10.13.4.1614"
    instance.version = "2.9.1"
    inspection = manager.inspect_instance(instance)
    assert not inspection.supported
    assert "GTNH 2.9.0" in inspection.reason


def test_install_downloads_pinned_artifact_and_creates_disabled_config(server):
    root, instance, jar_bytes, _digest = server

    def fake_download(destination: Path):
        destination.write_bytes(jar_bytes)

    with patch.object(manager, "_download_release_jar", side_effect=fake_download):
        message = manager.install_instance(instance)

    assert "remains disabled" in message
    assert (root / "mods" / manager.JAR_NAME).read_bytes() == jar_bytes
    config_path = root / "listen-server.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    assert config == {
        "server_id": "crucible-test-instance",
        "server_root": ".",
        "enabled": False,
    }
    assert config_path.stat().st_mode & 0o777 == 0o600
    inspection = manager.inspect_instance(instance)
    assert inspection.jar_status == "verified"
    assert inspection.config_status == "disabled"
    assert not inspection.runtime_ready


def test_symlinked_admission_jar_is_rejected(server, tmp_path):
    root, instance, _jar, _digest = server
    external = tmp_path / "external-admission.jar"
    external.write_bytes(b"untrusted")
    (root / "mods" / manager.JAR_NAME).symlink_to(external)
    inspection = manager.inspect_instance(instance)
    assert inspection.jar_status == "unsafe"
    with pytest.raises(ValueError, match="symbolic link"):
        manager.install_instance(instance)


def test_known_previous_release_allowlist_is_exact():
    assert manager.KNOWN_PREVIOUS_JAR_SHA256 == frozenset({
        "5a3ef05d4d4c90858c4f5f0045291121e6d8fdfa8ed0fc86cfac22744e97dfff",
        "e44be0a62b805e0b74dffc53f481d68105a1747f2e71aa916c74726e9eeca80b",
    })


def test_known_previous_release_updates_atomically_and_preserves_config(server):
    root, instance, _fixture_bytes, _fixture_digest = server
    old_bytes = b"known previous release bytes"
    new_bytes = b"new pinned release bytes"
    old_digest = hashlib.sha256(old_bytes).hexdigest()
    new_digest = hashlib.sha256(new_bytes).hexdigest()
    destination = root / "mods" / manager.JAR_NAME
    destination.write_bytes(old_bytes)
    write_config(root, enabled=True)
    with (
        patch.object(manager, "JAR_SHA256", new_digest),
        patch.object(manager, "KNOWN_PREVIOUS_JAR_SHA256", frozenset({old_digest})),
    ):
        assert manager.inspect_instance(instance).jar_status == "update_available"

        def atomic_fake_download(path: Path):
            temporary = path.with_name(".new-admission-test.jar")
            temporary.write_bytes(new_bytes)
            os.replace(temporary, path)

        with patch.object(manager, "_download_release_jar", side_effect=atomic_fake_download):
            message = manager.install_instance(instance)
        assert "existing enabled config was preserved" in message
        assert destination.read_bytes() == new_bytes
        assert manager.inspect_instance(instance).jar_status == "verified"
        assert json.loads((root / "listen-server.json").read_text())["enabled"] is True


def test_existing_mismatched_jar_is_never_overwritten(server):
    root, instance, _jar_bytes, _digest = server
    destination = root / "mods" / manager.JAR_NAME
    destination.write_bytes(b"unexpected replacement")
    before = destination.read_bytes()
    with pytest.raises(ValueError, match="does not match the pinned release"):
        manager.install_instance(instance)
    assert destination.read_bytes() == before


def test_enable_requires_mixin_provider(server):
    root, instance, jar_bytes, _digest = server
    (root / "mods" / manager.JAR_NAME).write_bytes(jar_bytes)
    (root / "mods" / "mixin-provider.jar").unlink()
    write_config(root, enabled=False)
    with pytest.raises(ValueError, match="Mixin runtime provider"):
        manager.set_enabled(instance, True)


def test_enable_requires_online_mode_and_native_whitelist(server):
    root, instance, jar_bytes, _digest = server
    (root / "mods" / manager.JAR_NAME).write_bytes(jar_bytes)
    write_config(root, enabled=False)
    properties = root / "server.properties"
    properties.write_text("online-mode=false\nwhite-list=true\n", encoding="ISO-8859-1")
    with pytest.raises(ValueError, match="online-mode=true"):
        manager.set_enabled(instance, True)

    properties.write_text("online-mode=true\nwhite-list=true\n", encoding="ISO-8859-1")
    message = manager.set_enabled(instance, True)
    assert "Restart the server" in message
    assert json.loads((root / "listen-server.json").read_text())["enabled"] is True
    assert manager.inspect_instance(instance).enabled


def test_custom_jvm_state_directory_override_blocks_enable(server):
    root, instance, jar_bytes, _digest = server
    (root / "mods" / manager.JAR_NAME).write_bytes(jar_bytes)
    write_config(root, enabled=False)
    (root / "startserver-java17.sh").write_text(
        "java -Dtemporaryadmission.stateDir=/var/lib/other-state -jar server.jar\n",
        encoding="utf-8",
    )
    inspection = manager.inspect_instance(instance)
    assert not inspection.runtime_ready
    assert "custom -Dtemporaryadmission.stateDir" in inspection.detail
    with pytest.raises(ValueError, match="default .temporary-admission"):
        manager.set_enabled(instance, True)
    with pytest.raises(ValueError, match="default .temporary-admission"):
        manager.install_instance(instance)


def test_runtime_ready_rechecks_current_authentication_settings(server):
    root, instance, jar_bytes, _digest = server
    (root / "mods" / manager.JAR_NAME).write_bytes(jar_bytes)
    write_config(root, enabled=True)
    with patch.object(manager, "_runtime_marker_valid", return_value=True):
        (root / "server.properties").write_text(
            "online-mode=false\nwhite-list=true\n", encoding="ISO-8859-1"
        )
        assert not manager.inspect_instance(instance).runtime_ready
        (root / "server.properties").write_text(
            "online-mode=true\nwhite-list=false\n", encoding="ISO-8859-1"
        )
        assert not manager.inspect_instance(instance).runtime_ready
        (root / "server.properties").write_text(
            "online-mode=true\nwhite-list=true\n", encoding="ISO-8859-1"
        )
        assert manager.inspect_instance(instance).runtime_ready


def test_missing_jar_requires_disable_before_restore(server):
    root, instance, jar_bytes, _digest = server
    write_config(root, enabled=True)
    with pytest.raises(ValueError, match="disable admission"):
        manager.install_instance(instance)
    message = manager.set_enabled(instance, False)
    assert "Admission disabled" in message
    assert json.loads((root / "listen-server.json").read_text())["enabled"] is False
    (root / "mods" / manager.JAR_NAME).write_bytes(jar_bytes)
    assert manager.inspect_instance(instance).jar_status == "verified"


def test_config_must_match_instance_root(server):
    root, instance, jar_bytes, _digest = server
    (root / "mods" / manager.JAR_NAME).write_bytes(jar_bytes)
    write_config(root, enabled=False, server_root="../other")
    inspection = manager.inspect_instance(instance)
    assert inspection.config_status == "invalid"
    with pytest.raises(ValueError, match="invalid or points to another"):
        manager.set_enabled(instance, True)


def test_symlinked_mods_directory_is_rejected(server, tmp_path):
    root, instance, _jar, _digest = server
    real_mods = tmp_path / "real-mods"
    real_mods.mkdir()
    shutil.rmtree(root / "mods")
    (root / "mods").symlink_to(real_mods, target_is_directory=True)
    inspection = manager.inspect_instance(instance)
    assert not inspection.supported
    assert "symbolic link" in inspection.reason


def test_runtime_marker_requires_live_pid_root_and_all_attestations(server):
    root, _instance, _jar, _digest = server
    state_dir = root / ".temporary-admission"
    state_dir.mkdir()
    marker = state_dir / "runtime.json"
    data = {
        "schema_version": 1,
        "server_id": "test-server",
        "server_root": str(root.resolve()),
        "pid": os.getpid(),
        "jvm_started_at_ms": _proc_start_time_ms(os.getpid()),
        "mixin_applied": True,
        "security_verified": True,
        "recovery_completed": True,
    }
    marker.write_text(json.dumps(data), encoding="utf-8")

    original_readlink = os.readlink

    def fake_readlink(path, *args, **kwargs):
        if str(path) == f"/proc/{os.getpid()}/cwd":
            return str(root.resolve())
        return original_readlink(path, *args, **kwargs)

    with (
        patch.object(manager.os, "readlink", side_effect=fake_readlink),
        patch.object(manager.os.path, "basename", return_value="java"),
    ):
        assert manager._runtime_marker_valid(root.resolve(), "test-server")
        with patch.object(manager, "_proc_cwd", return_value=None):
            assert not manager._runtime_marker_valid(root.resolve(), "test-server")
        assert not manager._runtime_marker_valid(root.resolve(), "wrong-server")
        data["jvm_started_at_ms"] += 60_000
        marker.write_text(json.dumps(data), encoding="utf-8")
        assert not manager._runtime_marker_valid(root.resolve(), "test-server")
        data["jvm_started_at_ms"] = _proc_start_time_ms(os.getpid())
        data["recovery_completed"] = False
        marker.write_text(json.dumps(data), encoding="utf-8")
        assert not manager._runtime_marker_valid(root.resolve(), "test-server")


def test_vendored_cli_is_checksum_pinned():
    script = manager.cli_script()
    assert script.is_file()
    with (
        patch.object(manager, "VENDORED_CLI_SHA256", "0" * 64),
        pytest.raises(RuntimeError, match="pinned SHA-256"),
    ):
        manager.cli_script()


def test_runtime_marker_rejects_dead_pid(server):
    root, _instance, _jar, _digest = server
    state_dir = root / ".temporary-admission"
    state_dir.mkdir()
    (state_dir / "runtime.json").write_text(json.dumps({
        "schema_version": 1,
        "server_id": "test-server",
        "server_root": str(root.resolve()),
        "pid": 2_147_483_647,
        "mixin_applied": True,
        "security_verified": True,
        "recovery_completed": True,
    }), encoding="utf-8")
    assert not manager._runtime_marker_valid(root.resolve(), "test-server")


def test_installer_cli_requires_exact_loader_build(server, capsys):
    root, instance, _jar, _digest = server
    from crucible.admission import installer

    args = [
        "--action", "install",
        "--server-root", str(root),
        "--pack-version", "2.9.0",
        "--instance-id", instance.id,
        "--tmux-session", instance.tmux_session,
        "--minecraft-version", "1.7.10",
        "--loader", "forge",
        "--loader-version", "10.13.4.1614",
    ]
    with (
        patch.object(installer, "_ensure_stopped"),
        patch.object(installer, "install_instance", return_value="ok"),
    ):
        assert installer.main(args) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True

    args[-1] = "10.13.4.1615"
    with patch.object(installer, "_ensure_stopped") as stopped:
        assert installer.main(args) == 2
        stopped.assert_not_called()

    args[-1] = "10.13.4.1614"
    args[args.index("--pack-version") + 1] = "2.9.1"
    with patch.object(installer, "_ensure_stopped") as stopped:
        assert installer.main(args) == 2
        stopped.assert_not_called()


def test_installer_refuses_running_server(server):
    _root, instance, _jar, _digest = server
    from crucible.admission import installer

    with (
        patch.object(installer.TmuxManager, "probe_running", return_value=True),
        pytest.raises(RuntimeError, match="tmux session is present"),
    ):
        installer._ensure_stopped(instance)

    with (
        patch.object(installer.TmuxManager, "probe_running", return_value=False),
        patch.object(installer.TmuxManager, "_unmanaged_pids", return_value=[12345]),
        pytest.raises(RuntimeError, match="running outside"),
    ):
        installer._ensure_stopped(instance)
