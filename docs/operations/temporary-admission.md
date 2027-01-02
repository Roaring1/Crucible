# Temporary Admission in Crucible

## Scope

Crucible's Admission workspace is a local management interface for the Temporary Admission server-side mod. It is intentionally enabled only for GTNH 2.9.0 / Minecraft Java 1.7.10 / Forge 10.13.4.1614. This exact profile is the only one with complete runtime testing.

Modern Forge, NeoForge, Fabric, Quilt, Paper, Spigot, Purpur, Folia, Velocity and Bedrock are not supported by this integration.

## Open the page

Select a server, open **More**, then choose **Admission**.

The page is lazy-loaded. It does not start background polling until opened. It refreshes the CLI state every five seconds only while an admission window is active and the page remains visible.

## Install or update

- The page downloads the pinned v0.2.0-rc.4 Forge 1.7.10 JAR from the official Temporary Admission GitHub release.
- The downloaded JAR is SHA-256 verified before an atomic replacement.
- GitHub redirects are restricted to the approved HTTPS GitHub release asset hosts.
- The exact previous v0.2.0-rc.2 and v0.2.0-rc.3 artifacts are recognized for a safe update to RC4. Unknown or modified JARs are not overwritten.
- Installation and update are refused if Crucible cannot prove that the managed tmux session is stopped and no matching unmanaged Minecraft JVM is running. On Linux hosts where `/proc/<pid>/cwd` is restricted for another user's Java process, Crucible may use `sudo -n /usr/bin/readlink` for that single read-only path lookup; if non-interactive authorization is unavailable, the inventory remains unknown and the operation stays blocked.
- Installation creates a per-server `listen-server.json` with `enabled:false`, mode 0600. It does not enable the hook automatically.
- Crucible does not edit `server.properties`, the whitelist, operators, bans, firewall, routing, DNS, proxy settings or world data during installation.

## Enable

Enable is a separate explicit action and is allowed only when:

- The current pinned JAR checksum is verified.
- A Mixin provider is detected in a top-level mod JAR.
- `online-mode=true`.
- `white-list=true`.
- The server is stopped and the process inventory is complete.

Crucible writes only the `enabled` flag in `listen-server.json` using a private atomic replacement. A manual server restart is required. Crucible never starts or restarts the server.

The Mixin provider scan is a preflight, not proof of compatibility. The mod must still apply its required login Mixin and complete runtime validation during startup.

## Runtime readiness and admission windows

When enabled, the mod writes a private `.temporary-admission/runtime.json` marker only after:
- the required login Mixin is confirmed applied;
- online-mode and native whitelist settings and required server APIs validate;
- startup recovery completes.

The marker is bound to the configured server ID, canonical server root, JVM PID and JVM start timestamp. Crucible verifies that the PID is a live Java process whose working directory is exactly the managed server root, then cross-checks the JVM start timestamp against Linux `/proc` process start ticks to reject PID reuse. Symlinked, stale, mismatched or incomplete markers are rejected.

Crucible also requires a successful JSON status response from the vendored CLI before enabling Open Window. If state cannot be verified, the page fails closed.

The operator can open a window for 1–50 newly authenticated accounts and 1–3600 seconds, or close it early. The background worker closes the window on time/count limits or heartbeat failure.

**The window is temporary; whitelist membership is not.** A successfully admitted account remains on the server's vanilla whitelist after the window closes until an administrator removes it through the normal server whitelist command.

## State-directory rule

Crucible explicitly passes the instance-local `.temporary-admission` directory to its vendored CLI. A custom `-Dtemporaryadmission.stateDir=...` JVM override in a launch script is not supported by the current GUI; enabling is refused. Remove the override or wait for a future integration that can bind both the Java runtime and CLI to the same custom path.

## Troubleshooting

- **Not available for this server:** the instance metadata is not Forge 1.7.10.
- **Mixin provider not detected:** install a compatible Mixin 0.8+ provider in the server's mods folder; runtime startup must still confirm actual application.
- **Unsafe authentication settings:** restore `online-mode=true` and `white-list=true`; Crucible will not weaken either.
- **Waiting for verified runtime:** start the server normally after enabling, then inspect its startup failure/logs. A failed required Mixin or recovery check should prevent normal startup.
- **Admission state unavailable:** refresh and inspect `.temporary-admission`. Crucible does not open a window against corrupt or unreadable state.
- **Installation needs attention:** an unknown or modified JAR is deliberately not overwritten; inspect it manually rather than bypassing the checksum check.

## Security boundaries

This feature is not a sandbox against a compromised server OS account, server administrator, malicious mod/plugin with equivalent process privileges, compromised Minecraft account or incorrectly exposed backend. Keep the server under a dedicated unprivileged account with restrictive filesystem permissions. Do not expose RCON. Review the upstream Temporary Admission SECURITY-REVIEW.md and COMPATIBILITY-MATRIX.md before production use.

## Pinned dependency

See [UPSTREAM.md](../../crucible/admission/UPSTREAM.md) for the vendored CLI revision, checksums and update procedure.
