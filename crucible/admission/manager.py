"""Crucible integration for the server-side Temporary Admission mod.

Only the verified Minecraft 1.7.10 Forge runtime is enabled here. This module
never changes server.properties, networking, firewall policy, or world data.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
import tempfile
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from ..data.instance_model import ServerInstance
from ..process.resource_monitor import _proc_cwd

RELEASE_TAG = "v0.2.0-rc.4"
SUPPORTED_PACK_VERSION = "2.9.0"
SUPPORTED_FORGE_VERSION = "10.13.4.1614"
JAR_NAME = "TemporaryAdmission-Forge1710.jar"
JAR_SHA256 = "90f34e442d5c5cef9409d4cfd831bb1a846bea1b0ebd5777a47bb193c8771a36"
KNOWN_PREVIOUS_JAR_SHA256 = frozenset({
    "5a3ef05d4d4c90858c4f5f0045291121e6d8fdfa8ed0fc86cfac22744e97dfff",
    "e44be0a62b805e0b74dffc53f481d68105a1747f2e71aa916c74726e9eeca80b",
})
VENDORED_CLI_SHA256 = "20c05ab58600eb0a63dee0fd9b316b0be61fa4fa052289c0ac96065a0b8794f6"
JAR_URL = (
    "https://github.com/Roaring1/temporary-admission/releases/download/"
    f"{RELEASE_TAG}/{JAR_NAME}"
)
MAX_JAR_BYTES = 32 * 1024 * 1024
MAX_CONFIG_BYTES = 16 * 1024
MAX_PROPERTIES_BYTES = 128 * 1024
SERVER_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_ALLOWED_RELEASE_HOSTS = frozenset({"github.com", "release-assets.githubusercontent.com"})


@dataclass(frozen=True)
class AdmissionInspection:
    supported: bool
    reason: str
    server_root: Path | None
    jar_status: str
    config_status: str
    enabled: bool
    server_id: str | None
    online_mode: bool
    whitelist: bool
    mixin_provider: bool
    state_dir_compatible: bool
    runtime_ready: bool
    detail: str = ""

    @property
    def installed(self) -> bool:
        return self.jar_status in {"verified", "update_available"}

    @property
    def configured(self) -> bool:
        return self.config_status in {"enabled", "disabled"}


def _root_for(instance: ServerInstance) -> Path:
    return Path(instance.path).expanduser().resolve(strict=True)


def _read_properties(root: Path) -> dict[str, str]:
    path = root / "server.properties"
    if path.is_symlink() or not path.is_file():
        return {}
    if path.stat().st_size > MAX_PROPERTIES_BYTES:
        return {}
    values: dict[str, str] = {}
    for line in path.read_bytes().decode("ISO-8859-1").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "!")) or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def _mixin_provider_present(root: Path) -> bool:
    """Detect a Mixin runtime bundled in one of the server's mod JARs."""
    mods = root / "mods"
    if mods.is_symlink() or not mods.is_dir():
        return False
    required = {
        "org/spongepowered/asm/mixin/Mixin.class",
        "org/spongepowered/asm/launch/MixinBootstrap.class",
    }
    for jar in mods.glob("*.jar"):
        try:
            if jar.is_symlink() or not jar.is_file() or jar.stat().st_size > 128 * 1024 * 1024:
                continue
            with zipfile.ZipFile(jar) as archive:
                names = set(archive.namelist())
            if required.issubset(names):
                return True
        except (OSError, zipfile.BadZipFile, RuntimeError):
            continue
    return False


def _has_custom_state_dir_override(root: Path) -> bool:
    """Crucible's panel intentionally uses the mod's default instance-local state path."""
    for script in root.glob("*.sh"):
        try:
            if script.is_symlink() or not script.is_file() or script.stat().st_size > 256 * 1024:
                continue
            if re.search(
                r"-Dtemporaryadmission\.stateDir\s*=",
                script.read_text(encoding="utf-8", errors="replace"),
            ):
                return True
        except OSError:
            continue
    return False


def _load_config(root: Path) -> tuple[dict | None, str]:
    path = root / "listen-server.json"
    if not path.exists():
        return None, "missing"
    if path.is_symlink() or not path.is_file():
        return None, "invalid"
    try:
        if path.stat().st_size > MAX_CONFIG_BYTES:
            return None, "invalid"
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            return None, "invalid"
        server_id = payload.get("server_id")
        declared_root = payload.get("server_root")
        enabled = payload.get("enabled")
        if (
            not isinstance(server_id, str)
            or not SERVER_ID_RE.fullmatch(server_id)
            or not isinstance(declared_root, str)
            or not declared_root.strip()
            or not isinstance(enabled, bool)
        ):
            return None, "invalid"
        declared = Path(declared_root).expanduser()
        if not declared.is_absolute():
            declared = root / declared
        if declared.resolve() != root:
            return None, "invalid"
        return payload, "enabled" if enabled else "disabled"
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None, "invalid"


def _runtime_marker_valid(root: Path, server_id: str | None) -> bool:
    if not server_id:
        return False
    state_dir = root / ".temporary-admission"
    if state_dir.is_symlink() or not state_dir.is_dir():
        return False
    marker = state_dir / "runtime.json"
    if marker.is_symlink() or not marker.is_file():
        return False
    try:
        if marker.stat().st_size > MAX_CONFIG_BYTES:
            return False
        data = json.loads(marker.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return False
        if (
            data.get("schema_version") != 1
            or data.get("server_id") != server_id
            or data.get("server_root") != str(root)
            or data.get("mixin_applied") is not True
            or data.get("security_verified") is not True
            or data.get("recovery_completed") is not True
        ):
            return False
        pid = data.get("pid")
        jvm_started_at_ms = data.get("jvm_started_at_ms")
        if (
            isinstance(pid, bool) or not isinstance(pid, int) or pid <= 1
            or isinstance(jvm_started_at_ms, bool)
            or not isinstance(jvm_started_at_ms, int)
            or jvm_started_at_ms <= 0
        ):
            return False
        proc = Path("/proc") / str(pid)
        if not proc.is_dir():
            return False
        # Bind the marker to this exact process incarnation, not just a PID
        # that the kernel may have reused after a crash or restart.
        stat_fields = (proc / "stat").read_text(encoding="ascii").rsplit(")", 1)
        if len(stat_fields) != 2:
            return False
        process_fields = stat_fields[1].split()
        if len(process_fields) <= 19:
            return False
        start_ticks = int(process_fields[19])
        boot_line = next(
            (
                line for line in Path("/proc/stat").read_text(encoding="ascii").splitlines()
                if line.startswith("btime ")
            ),
            None,
        )
        if boot_line is None or len(boot_line.split()) < 2:
            return False
        boot_time = int(boot_line.split()[1])
        ticks_per_second = int(os.sysconf("SC_CLK_TCK"))
        if ticks_per_second <= 0:
            return False
        actual_start_ms = int(
            (boot_time + start_ticks / ticks_per_second) * 1000
        )
        if abs(actual_start_ms - jvm_started_at_ms) > 5000:
            return False
        cwd = _proc_cwd(pid)
        if not cwd or Path(cwd).resolve() != root:
            return False
        args = (proc / "cmdline").read_bytes().split(b"\0")
        if not args or not args[0]:
            return False
        executable = os.path.basename(os.fsdecode(args[0])).lower()
        return "java" in executable
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return False


def inspect_instance(instance: ServerInstance) -> AdmissionInspection:
    try:
        root = _root_for(instance)
    except OSError as exc:
        return AdmissionInspection(
            False, f"Server directory is unavailable: {exc}", None,
            "unknown", "unknown", False, None, False, False, False, False, False,
        )

    version = instance.effective_minecraft_version()
    pack_version = getattr(instance, "version", "").strip()
    loader = instance.effective_loader()
    loader_version = getattr(instance, "loader_version", "")
    if (
        pack_version != SUPPORTED_PACK_VERSION
        or version != "1.7.10"
        or loader != "forge"
        or loader_version != SUPPORTED_FORGE_VERSION
    ):
        return AdmissionInspection(
            False,
            "Temporary Admission currently supports only GTNH 2.9.0 / Minecraft 1.7.10 / Forge 10.13.4.1614.",
            root, "unsupported", "unsupported", False, None,
            False, False, False, False, False,
        )

    mods = root / "mods"
    if mods.is_symlink() or not mods.is_dir():
        return AdmissionInspection(
            False, "The server mods/ directory is missing or is a symbolic link.",
            root, "unsafe", "unknown", False, None, False, False, False, False, False,
        )

    jar = mods / JAR_NAME
    if jar.is_symlink():
        jar_status = "unsafe"
    elif not jar.exists():
        jar_status = "missing"
    elif not jar.is_file() or jar.stat().st_size > MAX_JAR_BYTES:
        jar_status = "invalid"
    else:
        digest = hashlib.sha256()
        try:
            with jar.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            actual_digest = digest.hexdigest()
            if actual_digest == JAR_SHA256:
                jar_status = "verified"
            elif actual_digest in KNOWN_PREVIOUS_JAR_SHA256:
                jar_status = "update_available"
            else:
                jar_status = "mismatch"
        except OSError:
            jar_status = "unreadable"

    config, config_status = _load_config(root)
    server_id = config.get("server_id") if config else None
    properties = _read_properties(root)
    online_mode = properties.get("online-mode", "").lower() == "true"
    whitelist = properties.get("white-list", "").lower() == "true"
    mixin_provider = _mixin_provider_present(root)
    custom_state_dir = _has_custom_state_dir_override(root)
    state_dir_compatible = not custom_state_dir
    runtime_ready = (
        jar_status == "verified"
        and config_status == "enabled"
        and mixin_provider
        and state_dir_compatible
        and online_mode
        and whitelist
        and _runtime_marker_valid(root, server_id)
    )
    detail = ""
    if config_status == "invalid":
        detail = "listen-server.json is invalid, unsafe, or points to another server directory."
    elif jar_status == "mismatch":
        detail = "An existing Temporary Admission JAR does not match the pinned release; it was not replaced."
    elif jar_status == "unsafe":
        detail = "The admission JAR is a symbolic link; refusing to use it."
    elif custom_state_dir:
        detail = "A custom -Dtemporaryadmission.stateDir override was found in a server launch script; Crucible currently requires the default .temporary-admission directory."
    elif not mixin_provider:
        detail = "No Mixin runtime classes were detected in mods/*.jar; install the modpack's compatible Mixin provider before enabling admission."
    elif not online_mode or not whitelist:
        detail = "server.properties must retain online-mode=true and white-list=true."
    return AdmissionInspection(
        True, "", root, jar_status, config_status,
        bool(config and config.get("enabled") is True),
        server_id, online_mode, whitelist, mixin_provider,
        state_dir_compatible, runtime_ready, detail,
    )


class _ReleaseRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlsplit(newurl)
        if (
            parsed.scheme != "https"
            or parsed.hostname not in _ALLOWED_RELEASE_HOSTS
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
        ):
            raise urllib.error.URLError("blocked redirect outside the pinned GitHub release hosts")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download_release_jar(destination: Path) -> None:
    parsed = urlsplit(JAR_URL)
    if parsed.scheme != "https" or parsed.hostname != "github.com":
        raise ValueError("pinned release URL is not an approved HTTPS GitHub URL")
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
        _ReleaseRedirectHandler(),
    )
    request = urllib.request.Request(
        JAR_URL,
        headers={"User-Agent": "Crucible-TemporaryAdmission/1.0", "Accept": "application/octet-stream"},
    )
    fd, temporary_name = tempfile.mkstemp(
        prefix=".temporary-admission-", suffix=".jar", dir=str(destination.parent)
    )
    temporary = Path(temporary_name)
    digest = hashlib.sha256()
    received = 0
    try:
        with os.fdopen(fd, "wb") as output:
            with opener.open(request, timeout=30) as response:
                final = urlsplit(response.geturl())
                if final.scheme != "https" or final.hostname not in _ALLOWED_RELEASE_HOSTS:
                    raise ValueError("release download ended outside the approved GitHub asset hosts")
                declared = response.headers.get("Content-Length")
                if declared and int(declared) > MAX_JAR_BYTES:
                    raise ValueError("release JAR exceeds the safe download size limit")
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    received += len(chunk)
                    if received > MAX_JAR_BYTES:
                        raise ValueError("release JAR exceeds the safe download size limit")
                    digest.update(chunk)
                    output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
        if received <= 0 or digest.hexdigest() != JAR_SHA256:
            raise ValueError("downloaded JAR failed its pinned SHA-256 verification")
        os.chmod(temporary, 0o644)
        os.replace(temporary, destination)
        dirfd = os.open(destination.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _atomic_write_config(path: Path, config: dict) -> None:
    if path.is_symlink():
        raise ValueError("refusing to replace a symbolic-link admission config")
    payload = (json.dumps(config, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, temporary_name = tempfile.mkstemp(
        prefix=".listen-server-", suffix=".tmp", dir=str(path.parent)
    )
    temporary = Path(temporary_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o600)
        dirfd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _default_server_id(instance: ServerInstance) -> str:
    suffix = re.sub(r"[^A-Za-z0-9._-]", "-", str(instance.id))
    return ("crucible-" + suffix)[:64]


def install_instance(instance: ServerInstance) -> str:
    """Install the pinned mod and create a disabled config; never enable implicitly."""
    inspection = inspect_instance(instance)
    if not inspection.supported or inspection.server_root is None:
        raise ValueError(inspection.reason or "unsupported server profile")
    if not inspection.state_dir_compatible:
        raise ValueError("Crucible requires the default .temporary-admission state directory; remove the custom JVM stateDir override first")
    if inspection.jar_status in {"mismatch", "unsafe", "invalid", "unreadable"}:
        raise ValueError(inspection.detail or f"existing JAR state is {inspection.jar_status}")
    if inspection.config_status == "invalid":
        raise ValueError(inspection.detail)
    if inspection.jar_status == "missing" and inspection.config_status == "enabled":
        raise ValueError("disable admission before restoring a missing JAR")
    root = inspection.server_root
    mods = root / "mods"
    jar = mods / JAR_NAME
    if inspection.jar_status in {"missing", "update_available"}:
        _download_release_jar(jar)
    if inspection.config_status == "missing":
        config = {
            "server_id": _default_server_id(instance),
            "server_root": ".",
            "enabled": False,
        }
        _atomic_write_config(root / "listen-server.json", config)
    if inspection.config_status == "enabled":
        return "Updated the verified server mod. The existing enabled config was preserved; restart the server before managing windows."
    return "Installed the verified server mod. Admission remains disabled until explicitly enabled."


def set_enabled(instance: ServerInstance, enabled: bool) -> str:
    """Enable/disable at rest only; a server restart is required for changes."""
    inspection = inspect_instance(instance)
    if not inspection.supported or inspection.server_root is None:
        raise ValueError(inspection.reason or "unsupported server profile")
    if enabled and inspection.jar_status != "verified":
        raise ValueError("the pinned Temporary Admission server JAR is not installed and verified")
    root = inspection.server_root
    config, config_status = _load_config(root)
    if config_status == "invalid":
        raise ValueError("listen-server.json is invalid or points to another server directory")
    if config_status == "missing":
        raise ValueError("a valid listen-server.json is required before changing admission state")
    if enabled and not inspection.state_dir_compatible:
        raise ValueError("Crucible requires the default .temporary-admission state directory; remove the custom JVM stateDir override first")
    if enabled and not inspection.mixin_provider:
        raise ValueError("a Mixin runtime provider must be present in mods/*.jar before admission can be enabled")
    if enabled and not (inspection.online_mode and inspection.whitelist):
        raise ValueError("server.properties must have online-mode=true and white-list=true")
    if config is None:
        config = {
            "server_id": _default_server_id(instance),
            "server_root": ".",
            "enabled": False,
        }
    config["enabled"] = bool(enabled)
    _atomic_write_config(root / "listen-server.json", config)
    return (
        "Admission enabled. Restart the server before opening a window."
        if enabled else
        "Admission disabled. Restart the server before the mod's setting changes take effect."
    )


def cli_script() -> Path:
    path = Path(__file__).with_name("listen")
    if path.is_symlink() or not path.is_file():
        raise RuntimeError("the vendored Temporary Admission CLI is missing or unsafe")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != VENDORED_CLI_SHA256:
        raise RuntimeError("the vendored Temporary Admission CLI failed its pinned SHA-256 check")
    return path


def runtime_ready(instance: ServerInstance) -> bool:
    return inspect_instance(instance).runtime_ready
