# Crucible

A focused Linux desktop app for creating, importing, running, and protecting Minecraft dedicated servers. Servers run in named tmux sessions, so closing Crucible does **not** stop Minecraft.

## What you see

| Area | Purpose |
|---|---|
| Dashboard | Clear state, Start/Stop/Restart, readiness checks, and CPU/memory bars |
| Console | Responsive live log, commands, search, TPS/MSPT, and player activity |
| Setup/import | Existing folders, Prism/MultiMC, `.mrpack`/ZIP, or guided installation |
| Mods/players | Mod inspection and controls; whitelist, ban, op, and player lists |
| World safety | Verified backups, named slots, safe swap/rollback, reset, and wipe confirmation |

Crucible provides **Prism-style local server management and client-pack exchange**—not a cloud control plane or router configurator.

## Install

```bash
bash <(curl --proto '=https' --tlsv1.2 -fsSL \
  https://raw.githubusercontent.com/Roaring1/Crucible/main/get-crucible.sh)
```

The release downloader requires exact source/checksum assets, verifies SHA-256, CRC, archive paths, links, and limits, then runs an atomic staged installer. Requirements: Linux, Python 3.11+, PyQt6 6.5+, tmux, and suitable Java.

## First run

1. Open Crucible or run `crucible gui`.
2. Select **+ Add server**.
3. Choose **Create a server**, **Install a modpack**, or **Import existing files**.
4. Review **Setup**, then select **Start**.

The GUI is primary. Recovery/script commands remain available:

```bash
crucible list
crucible status
crucible start "My Server"
crucible stop "My Server"
crucible attach "My Server"
```

## Safety and performance

- Uncertain status never authorizes destructive work.
- Graceful Stop never silently becomes Force Kill.
- World swaps validate first, create a mandatory safety backup, rename the old world aside, verify the restore, and roll back on failure.
- Restore rejects traversal, links, special files, duplicate destinations, wrong roots, truncation, and insufficient free space.
- Large logs are bounded and batch-rendered; server switching reuses persistent workers; expensive tabs are lazy-loaded.
- State uses words/icons as well as color; resource cards include numbers and accessible progress bars.
- The optional system tray reuses the same five-second server-status result as the main UI. It never owns or stops Minecraft processes.
- Resource usage is sampled only when **System usage** is opened; GPU queries are on-demand and time-bounded, not continuously polled.
- Opening Crucible immediately checks registered tmux sessions and shows **Checking** until their state is confirmed. Host-reboot crash recovery is report-only: Minecraft starts only after an explicit owner action.
- Optional per-server Start and graceful Stop shortcuts are available from the server context menu. Desktop location can be browsed or pasted; Applications entries are per-user and shortcuts use stable instance IDs.

Data locations:

- Registry: `~/.config/crucible/instances.json`
- Backups: `~/.local/share/crucible-backups/`

See `CHANGELOG.md` and GitHub Release notes for full history. Tray, shortcuts, resource sampling, and the future Rust-port boundary are documented in [the feature design](docs/development/tray-shortcuts-resource-usage.md).

## Developer diagnostics

- Inspect the latest GitHub Actions test run, including redacted failure excerpts: `python scripts/ci_report.py`.
- Inspect a notification's exact run: `python scripts/ci_report.py --run-id RUN_ID`.
- Capture the main UI and setup screens offscreen: `python scripts/capture_ui_previews.py`.
- Prepare a folder of screenshots for review without copying base64 into chat: `python scripts/prepare_ui_evidence.py ~/.cache/crucible/ui-previews`.

See [CI and UI evidence](docs/development/ci-and-ui-evidence.md) for details. Screenshot folders synchronized locally by Dropbox can be passed directly to the tool.

## Everyday controls (v0.8)

- **Rename:** select a server and press F2, or right-click its row and choose **Rename server…**. Display names do not move files or change tmux sessions.
- **Import:** drop a server folder or ZIP/mrpack anywhere in the main window. Your chosen folder name becomes the imported server name.
- **Console:** type to see suggestions above the input; use arrows to select, Tab/Shift+Tab to cycle, Escape to dismiss. Arrow keys use command history when suggestions are hidden. Suggestions are a local vocabulary, not a server-provided command tree.
- **Mods:** select a mod and choose Change version to upgrade or downgrade. Identify online matches exact Modrinth file hashes; custom builds with no match remain unlinked. Set the installed Minecraft/loader versions with Server version.
- **CurseForge:** online browsing, API/CDN downloads, provider-backed version changes and CurseForge media/icon fetching are temporarily disabled in this fallback while Crucible-specific authorization and data-retention questions remain unresolved. Modrinth and local/manual workflows remain available. You can obtain a permitted JAR independently and add it with **Add .jar**. Existing JARs and local records are not deleted or rewritten. See [CURSEFORGE.md](CURSEFORGE.md).
- **Compatibility:** Runs on badges reflect declared loader metadata. Unknown means unverified. Never assume a dependency-side declaration describes the whole mod.
- **Players:** drag the horizontal divider to resize Online now; right-click/double-click players for actions.
- **Temporary Admission:** a lazy workspace page for verified GTNH 2.9.0 / Forge 1.7.10 / 10.13.4.1614 servers. It installs/updates a SHA-pinned server mod, enables it only while the server is stopped, verifies the live JVM/Mixin readiness marker, and manages bounded admission windows without shell commands or automatic server restarts. See [the operator guide](docs/operations/temporary-admission.md).
- **Resources:** CPU is the server’s fraction of all logical CPUs, from 0–100%. Hover to see the one-core value. Memory is resident RAM, not configured Java heap.
- **Clients / sharing:** Advanced local export supports Prism/MultiMC ZIP, mrpack and CurseForge-style archives. **Share with players** requires a matching working Prism client source, adds missing client-only mods/config/KubeJS files, keeps server config authoritative when paths conflict, and builds the default Prism ZIP. It shows exact file hashes, privacy findings/scan gaps, and JAR/resource-pack distribution rights; the manifest/review explicitly limit the heuristic privacy scan to eligible config/KubeJS text. Public upload requires explicit approval before a streamed Gofile upload, and the resulting link is automatically copied. Resource packs are off by default and optional; shaderpacks and KubeJS server scripts stay out. Local player ZIPs are kept in a private owner-only folder on POSIX. Gofile free/guest storage may be ephemeral, and live Gofile large-upload behavior still needs an owner-approved test. See [the client-pack sharing roadmap](docs/development/client-pack-sharing-roadmap.md) and [issue #5](https://github.com/Roaring1/Crucible/issues/5).

### Mod-change safety

Stop the server before changing mods. Downloads and required dependencies are staged and SHA-1 verified before publication. Previous JARs and an identity-record snapshot are retained in `<server>/.crucible/mod-history/<operation>/`, alongside a receipt. Normal publication failures roll back; sudden power loss may require recovery from that receipt. Back up worlds separately before changing content mods: replacing a JAR does not migrate a world.

No software can guarantee every third-party mod combination or future upstream release. See RELEASE_NOTES_v0.8.0.md for the tested scope and limits.
