# Changelog

## Unreleased — Temporary Admission workspace

- Add a lazy Admission page under More for the verified GTNH 2.9.0 / Forge 1.7.10 / 10.13.4.1614 profile.
- Pin the Temporary Admission v0.2.0-rc.4 JAR and vendored JSON CLI by SHA-256.
- Add a safe RC2/RC3-to-RC4 update path that closes a verified active window and requires the server/process inventory to be stopped before replacing the JAR.
- Add Mixin provider, online-mode, native whitelist, state-directory and live PID/cwd runtime readiness gates.
- Add asynchronous JSON CLI controls, bounded account/duration inputs, fail-closed state handling and an explicit disabled-by-default install flow.
- Add operator/dependency documentation and manager/UI/lazy-loading regression tests.

## Unreleased

- Add an opt-in native Qt system tray. Closing the window hides Crucible only when **Keep Crucible running in the system tray when its window closes** is enabled; explicit Quit exits Crucible without stopping tmux-managed Minecraft servers.
- Add a compact tray server menu for registered Crucible instances, with current textual status, exact-state Start/Stop actions, Open in Crucible, and Open folder. It reuses the main window's shared health result and existing server artwork.
- Add on-demand system resource summaries for Crucible plus registered server JVMs, whole-system CPU/RAM, and optional GPU/VRAM. No recurring GPU sampler or telemetry service is started; the menu samples on demand with bounded waits and caches the result briefly.
- Add per-server Start and graceful Stop desktop shortcuts in Desktop, Applications menu, or both. Desktop location is editable; launchers use stable instance IDs, fail closed on uncertain states, and never offer force-kill. A two-phase stop heartbeat disarms the live watchdog before Stop and marks clean only after the session is confirmed gone.
- Keep the existing crash watchdog dormant when no server needs monitoring; its 10-second timer resumes when a server is watched again.
- Show Checking until the immediate startup tmux inventory resolves. Host-reboot crash recovery now reports what happened without starting Minecraft; the owner explicitly chooses when each server starts.
- Verify shortcut ownership before updating/removing an existing hashed desktop-entry filename, so a coincidentally named user launcher is never overwritten or deleted.
- Add regression coverage for shortcut file safety, server-state gates, resource aggregation, and tray menu behavior.

- Fix Add Mod icon paging: prioritize the selected/current viewport rows, cap the appendable icon queue at 48 jobs, and avoid cancelling earlier-page fetches. Use deliberate loading/missing/failed placeholders; cap decoded images at 64×64, the pixmap LRU at 256 entries, and icon-state bookkeeping at 1,024 entries. Eviction also replaces result-row QIcons so rows do not retain old pixel data.
- Fetch provider icons through an HTTPS-only, provider-host allowlisted path with validated redirects, a maximum 8 MiB response, 64 KiB body reads, socket timeouts, and no provider credentials. The body reader checks a monotonic deadline; urllib response-header parsing remains bounded per socket wait rather than by a strict end-to-end wall-clock deadline. Invalid images and oversized dimensions fail gracefully instead of remaining stuck as an ellipsis.
- Expand the offline UI preview suite with synthetic first-page, missing-detail, later-page and selected-detail Add Mod screenshots; add controlled queue-priority, timeout, cancellation, URL-security and Qt pagination/cache regressions.

- Prepare a conservative CurseForge fallback: hide online CurseForge browsing/key controls and block its API, CDN, media/icon, saved-identity lookup and stale resolved-file install paths until written app-specific authorization and retention guidance are reviewed. Keep Modrinth and local/manual JAR workflows available; preserve existing installed files and local records.

- Fix the Add Mod dialog startup race: deferred initial search is now owned by the dialog and cannot launch a background request after early close. The Qt smoke regression verifies that close-before-startup launches no worker.
- Isolate Qt smoke tests from the developer's real CurseForge key and live CurseForge API so ordinary tests are deterministic and never consume personal credentials.

## v0.8.1 — GTNH player sharing and world library

- Add a visual World Library with named world creation, automatic verified safety snapshots, recoverable old-world folders, and direct switching between saved worlds. New worlds are generated only when the owner manually starts the server.
- Keep dangerous permanent world deletion behind collapsed Advanced actions.
- Label automatic pre-swap snapshots with the world name they preserve so they are identifiable in the saved-world list.
- Harden Prism client-pack exports for GTNH 1.7.10: use neutral recipient settings (approximately 70% mouse sensitivity, 8-chunk render distance, vanilla inventory/sneak/sprint controls), never copy the owner's personal options, and exclude the server-only JourneyMap companion.
- Expand bounded privacy scanning for GTNH configuration, quest/localization text, and nested guide archives; omit stale config backup files and improve credential detection.
- Keep mod redistribution status explicit: unknown/unverified mod JARs are not represented as cleared for rehosting. Use the official GTNH download distribution when sharing the base pack.

## v0.8.0 — Server-manager refinement

- Pack update/rollback safety: recheck that the server is stopped and its configured IPv4 port is free immediately before swapping directories. Reject unsafe `level-name` paths, symlinked world roots, and nested symlinks or special files in preserved trees rather than following external paths.

- Port-preflight safety: if Crucible cannot read `/proc/net/tcp` to check a configured port, it now reports the check as unknown and refuses to assume the port is free.
- Legacy loader detection: infer a missing loader from exact server launcher artifacts (including old Forge universal JARs) for read-only features such as TPS polling, while explicit registry metadata remains authoritative. Normalize human-labelled Minecraft version metadata too.
- Port reporting: `server_port()` now honors Java's last-property-value rule for duplicate `server-port` entries, and the connection-address buttons refuse to copy an invalid port instead of fabricating an `IP:port` string.
- Startup safety: check live local IPv4 TCP listeners before launching a server and explain a port collision before creating a tmux session; ignore transient TIME_WAIT sockets and fail open if procfs cannot be inspected.
- Property repair safety: don't offer or apply misleading fuzzy renames for legacy `server-id`/`server-name` fields where the nearest standard Java properties (`server-ip`/`level-name`) mean something different. Other clear typo suggestions remain available.
- Legacy server compatibility: resolve Minecraft versions from explicit metadata or exact server/Forge jar names, recognize pre-removal `server.properties` keys, accept numeric legacy difficulty/gamemode and old modded world-type names, and normalize escaped enum colons. Bare pack versions are no longer mistaken for Minecraft versions.
- Version-aware property validation: `spawn-animals` and `spawn-npcs` are recognized on Minecraft versions before 1.21.2, while newer/unknown versions still report them as unsupported.
- Property validation: accept syntactically valid namespaced custom `level-type` presets (including Java-properties escaped colons) so modded generators such as WorldWeaver are not incorrectly advised to switch to vanilla terrain.
- Registry concurrency: the GUI now reconciles CLI lifecycle writes that change only `last_started`, while preserving the safety warning for real config edits, additions/removals, malformed files, and concurrent rewrites.
- Live Minecraft-style command suggestions above the console, including gamerules, values, player names, caret-aware Tab completion and keyboard selection.
- Compatible mod release lists for upgrades and downgrades; exact online identity by SHA-1; official CurseForge provider with session-only API-key entry and author-restriction handling.
- Verified staged mod/dependency changes, retained originals and recovery receipts, ordinary I/O rollback, conflict checks and stopped-server guards. Failed downloads never retire the original.
- Explicit JAR environment badges for Fabric, Quilt and declared Forge metadata; unknown is never treated as proof of compatibility.
- Discoverable rename/F2 without moving files, chosen import names, app-wide server drops, a resizable player panel and a compact two-row header.
- Machine-normalized CPU percentages and resident-memory wording, visible first in Info. Actionable log diagnostics with source-file access.
- Client-pack export hardening: exact loader/source validation, content-hash mod deduplication, safe exclusions for symlinks, and no recompression of JARs. Excludes `defaultconfigs/` by default. Adds a per-file SHA-256 manifest, local archive checksum, bounded config secret heuristics with coverage status, and optional per-server Prism-source persistence. A generated ZIP was imported into a clean Prism 11.1.1 instance; hosted sharing remains tracked in [the roadmap](docs/development/client-pack-sharing-roadmap.md).
- Client-pack reconciliation: use the selected installed, exact-version Prism profile for client content; exclude explicit server-only JARs, preserve eligible profile-exclusive mods with review warnings, reject duplicate enabled mod IDs before writing, retain the server artifact when a profile JAR conflicts by mod ID, and explain when a saved ZIP must first be imported into Prism.
- Added 85 behavioral regression cases plus real-Qt interaction coverage; full suite: 417 passed, 31 subtests passed. Live Modrinth download, SHA-1 lookup and downgrade tested in an isolated folder.
- Hardened official API/CDN authentication and redirects; removed legacy pack-import CDN guesses and public-redirect fallback. Added 34 credential-boundary and failure-path cases. No shared key is bundled; provider approval and distribution/retention permissions remain open.
- CurseForge live authentication and in-game/modpack-specific compatibility remain unverified; command vocabulary is local rather than a live Brigadier tree.

## v0.7.1 -- Modpack updates: engine, CLI, GUI, and rollback

Also folds in the GUI's legacy Forge startup answers, which had shipped
only to the installed copy on disk and were missing from this lineage:
Setup -> Legacy Forge startup questions, passed to Java as
-Dfml.queryResult=confirm|cancel, including via JAVA_TOOL_OPTIONS.

- **Added modpack updating.** `crucible/importers/pack_update.py` identifies the installed pack, reads a release index (GT New Horizons' `versions.json` by default), plans the update, downloads and verifies the server pack, then installs it by staging the new tree beside the live one and swapping only once the staged copy verifies. The world, `server.properties`, and any mods you added yourself are carried across; the previous install is kept alongside as `.pre-update-<stamp>` and is never deleted automatically.
- **Any source, not just the pack's own index.** `--from` accepts an `https://` link to a server-pack zip, a link to a `versions.json` index, an already-downloaded `.zip`/`.mrpack`, or a bare version like `2.8.4`. Anything ambiguous ("is this actually a modpack?") is described and confirmed before a single file moves.
- **Archives are probed before extraction.** `probe_archive()` reads only the zip central directory and reports what a file really is, rejecting client packs, index-only `.mrpack` files, and things that are not zips at all -- instead of discovering that halfway through unpacking over a working server.
- **Rollback and cleanup.** `crucible rollback` restores a kept pre-update install (optionally carrying the current world forward), and `crucible prune-previous` reclaims the space once you are confident in the new version.
- **Never updates a live server.** An update is blocked while tmux reports the instance running, and equally blocked when tmux cannot give a definite answer, rather than swapping mods under a running JVM.
- **New commands:** `check-updates`, `update`, `rollback`, `prune-previous`, `probe-pack`.
- **The GUI now drives all of it.** The Setup tab gains an update section (check for updates, roll back, prune old installs) and the Mods tab an "Update pack" button; both open `PackUpdateDialog` / `RollbackDialog` (`crucible/ui/pack_update_dialog.py`). Every slow step -- index fetch, probe, download, install, rollback, prune -- runs on a worker thread retired through `connect_thread_cleanup`, so the window never blocks and no QThread is destroyed while still running. All decisions live in `crucible/ui/pack_update_model.py`, which imports no PyQt and is therefore testable on a headless box.
- **Post-update readiness check.** After a successful update both the CLI and the dialog report anything that would stop the server from starting -- EULA, Java, a missing server program -- with the fix for each, and stay quiet when there is nothing to say. It runs on the worker thread rather than the GUI thread, because the check touches the disk and can shell out to java.
- Fixed six bugs found while building this: registry version drift, Modrinth cross-platform installs, GT New Horizons metadata detection, import summaries, and the extraction location.
- Repaired two pre-existing mojibake corruptions (`crucible/ui/instance_panel.py`, `crucible/data/instance_model.py`). The third, in `tests/test_log_tail.py`, is deliberate test data and was left alone.
- Full suite: **313 tests plus 25 subtests, all passing headless** (138 before this work; +126 for the update engine and CLI, +49 for the GUI wiring and the readiness check).

## v0.7.0 — Final pre-publish hardening

- Eliminated remaining short-lived QThread destructor races across server actions, mods, players, imports, downloads, setup, and world operations using confirmed deferred cleanup.
- Hardened world restore against traversal paths, links, special files, duplicate destinations, wrong roots, truncation, and insufficient free space; extraction is now streamed manually.
- Fixed public release URLs, dynamic package-version metadata, and stale network User-Agent versions.
- Added accessible CPU and memory progress bars and friendlier primary wording.
- Retains v0.6.17’s bounded/batched log rendering, persistent health/log threads, and deterministic stopped status.

## v0.6.17

- **Major GUI responsiveness fix for large/active Minecraft logs.** Selecting a server created a new log-watcher QThread and started reading `latest.log` from byte zero. On large modpacks that could replay hundreds of megabytes in 4 MiB chunks, enqueue thousands of formatted QTextEdit insertions, and make KDE report Crucible as “Not responding.” Initial attachment now starts at a real line boundary within only the last 256 KiB of the existing log. Live reading is capped at 256 KiB per worker turn, event parsing stays off the GUI thread, visible console delivery is capped to 500 lines per batch, and backlog draining yields 25 ms between chunks.
- **Sidebar switching is now non-blocking.** Crucible keeps one named `CrucibleLogWatcherThread` alive and queues a reset when another server is selected. It no longer performs a `BlockingQueuedConnection`, thread quit, wait, destruction, and recreation on every sidebar click.
- **Console text rendering is batched.** Each incoming line batch now uses one QTextDocument edit transaction and one repaint instead of triggering layout/repaint work line by line.
- Added regression coverage for bounded tail attachment, persistent watcher switching, paced/capped log delivery, and batched console rendering. Full suite: 138 tests passing.
- Includes the corrected v0.6.16 installer, so this build is verified from the actual published install rather than silently rolling back.

## v0.6.16

- **Fixed the updater silently rolling back every attempted upgrade to v0.6.11.** `install.sh` still hard-coded `VERSION="0.6.10"` while validating staged source. Installing v0.6.12–v0.6.15 therefore failed validation, the installer restored the previous v0.6.11 tree, and the outer helper script continued because it did not use `set -e`. Its final version check ran from the Git checkout and accidentally imported the checkout’s newer source, falsely printing “Installed version: 0.6.15.” The installer now derives its expected version directly from `crucible/__init__.py`, so source and validation cannot drift. The helper script now stops on any installer failure and verifies the version from the published install directory explicitly.
- This release actually deploys all prior fixes: the persistent health thread (GUI abort), deterministic tmux exit-1 handling (“Status check unavailable”), and whole-host crash recovery.

## v0.6.15

- **Fixed the remaining “Status check unavailable” state that kept Start disabled.** `tmux list-sessions` has a stable exit-status contract: exit 1 means there is no tmux server/session to list, but its stderr wording varies across versions, locales, socket states, and distro builds. Crucible was still requiring recognized English error text before interpreting exit 1 as zero sessions, so an unrecognized diagnostic became `unknown`. Exit 1 now always maps to an empty session list and therefore `stopped`; the Start button remains enabled. Unexpected errors and real timeouts still remain `unknown` rather than being guessed offline.
- Includes v0.6.14’s persistent health-thread fix for the sidebar-drag abort. Full suite: 135 tests passing.

## v0.6.14

- **Fixed the recurring GUI abort while dragging a server in the sidebar.** The latest native trace finally exposed the missing context: the main thread was inside `QDrag.exec()` / `QListWidget.startDrag()` when a queued health-check completion callback destroyed the previous short-lived `QThread`. Dragging runs a nested Qt event loop, so the callback could execute at a lifecycle point where PyQt still considered that thread running, producing `QThread: Destroyed while thread is still running` and SIGABRT. The periodic health checker now owns one named, persistent `CrucibleHealthThread` for the entire window lifetime and sends each 5-second status job to it; it is never replaced or nulled during normal GUI operation and is stopped/waited only during window shutdown.
- Added a regression guard requiring the persistent health-thread design and forbidding runtime nulling of that reference. Full suite: 134 tests passing.
- Includes the v0.6.12 tmux missing-socket/no-server status fix, so a dead tmux socket resolves to Stopped and Start remains usable.

## v0.6.13

- **Instrumented the still-unresolved fatal `QThread: Destroyed while thread is still running` abort** instead of guessing at a fourth fix blind. Two prior fixes (v0.6.11's health-thread teardown, and general QThread teardown auditing) did not stop it -- the exact same native stack trace recurred again. A native gdb backtrace off the coredump only shows generic Qt/sip teardown internals (identical every time, since that's just how Qt reports *any* "thread destroyed while running" case) and needs matching debuginfo packages that are a pain to track down. Instead, `crucible gui` now calls Python's own `faulthandler.enable(all_threads=True)` at startup, which installs a low-level handler for SIGABRT (and SIGSEGV etc.) that dumps every live Python thread's *actual source-line* stack the instant the fatal signal fires -- before the process dies. This requires no extra packages and pinpoints exactly which QThread and which line of Crucible's own code was reassigning/dropping it. Output goes to `~/.local/share/crucible/fatal-trace.log` (appended, with a timestamp header per launch).
- Everything from v0.6.12 (tmux "no server" detection fix) is included.

## v0.6.12

- **Fixed: every instance could get stuck showing "Status check unavailable" with the Start button permanently disabled**, whenever tmux itself had no server running yet (e.g. right after the whole tmux server was torn down alongside a crashed Crucible session). `TmuxManager.list_sessions()` only recognized tmux's older "no server running"/"failed to connect to server" wording as "zero sessions" -- newer tmux reports this instead as "error connecting to /tmp/tmux-<uid>/default (No such file or directory)", which fell through to "unknown" status for literally every instance, disabling Start (`_btn_start.setEnabled(status == "stopped")` never sees "stopped"). `list_sessions()` now also recognizes "no such file or directory", "connection refused", and "error connecting to" as "no sessions", not "unknown". Added a regression test; suite is now 133 tests, all passing.
- Still investigating: the underlying fatal `QThread: Destroyed while thread is still running` abort (identical stack trace across the last three coredumps) was not resolved by the v0.6.11 health-thread teardown fix either. This needs a real backtrace off the next coredump to pin down precisely which QThread it is -- see the follow-up message for exact commands.

## v0.6.11

- **Added: whole-host crash recovery.** Watchdog only ever detected a crash while Crucible itself was open and polling tmux -- if the entire PC lost power or hard-froze, Crucible, tmux, and the server all died together and nobody was left to notice, so the next launch looked identical to a normal, intentional stop. `crucible/process/crash_recovery.py` now records a small heartbeat (current Linux boot id + tmux session) whenever an instance is confirmed running, and updates it on every graceful stop or live-witnessed crash. On startup, if a heartbeat still says "running" under a *different* boot id than the current one, with tmux confirming the session is gone, Crucible now knows the whole host went down and reports it -- and auto-restarts that instance if Auto-Restart is enabled for it.
- Added `tests/test_crash_recovery.py` (15 tests) covering heartbeat persistence, boot-id reconciliation, and torn-log corroboration. Suite is now 132 tests, all passing.

## v0.6.10

- **Fixed:** importing a Prism source that was already a complete, ready-to-run dedicated server (e.g. an official modpack "Server Pack" download such as GTNH's) silently dropped the real start script and server jar/loader. The importer only ever copied a narrow client-import allowlist (mods/config/etc.), which is correct for a bare Prism *client* instance but was quietly deleting the actual launcher for anyone importing a pre-built server. Crucible now detects this case (start script or server jar/loader present at the top level of the source) and copies the entire folder instead, and never overwrites a real copied start script with its own placeholder.
- Copied start scripts and known launcher script names now have their executable bit restored after import, in case the source zip lost it.
- Added regression tests covering both the bare-client-instance path (still gets the placeholder + warning) and the prebuilt-server path (real jar/script survive import byte-for-byte). Suite is now 117 tests.

## v0.6.9 -- 2026-07-22 -- fix false-positive "Server program is installed" check; warn before auto-installing Forge on legacy/heavily-modded packs
- **Fixed a real false-positive** reported live by a user importing a GT New Horizons Prism client instance: the Setup tab's checklist showed a green checkmark for "Server program is installed" and every other item green too, yet pressing Start immediately failed with exit code 2. Root cause: `ServerInstance.readiness()` treated the mere *existence* of a file named `start.sh` as proof a server program was installed -- but that `start.sh` was Crucible's own placeholder, written by the Prism importer whenever no real dedicated server jar/loader is found, which always exits 2 until a real jar/loader shows up. A pack-only import (client files with no dedicated server) always has this placeholder present, so the checklist never actually flagged the real problem or surfaced the existing "Install server now" button.
- `readiness()` now recognizes Crucible's own placeholder `start.sh` by its unique fallback-error marker text (`_is_placeholder_start_script()` in `crucible/data/instance_model.py`) and only reports the server program as installed when a real server jar/loader is found, or the discovered start script is a genuine pack-provided launcher (GTNH's `ServerStart.sh`, etc.) -- not Crucible's own stub. The checklist item now correctly turns red with an "Install server now" button and an accurate explanation.
- **Added a warning before auto-installing Forge for Minecraft 1.12.2 and earlier** (`crucible/ui/tabs/setup_tab.py`): heavily modified packs like GT New Horizons patch Forge themselves and publish their own official "Server Pack" download that matches their mods exactly -- Crucible's one-click installer can only fetch the plain public Forge build for that Minecraft version, which is not guaranteed to match. The Setup tab now warns about this and recommends the pack's own Server Pack download before proceeding, instead of silently installing a build that may be subtly incompatible.
- Added `tests/test_readiness_placeholder_detection.py` (6 tests) covering: the detector matches the real importer template, a folder with only the placeholder reports not-installed with the right fix hint, a folder with a genuine pack script reports installed, and a real jar dropped in alongside the placeholder still correctly flips the check to installed. Suite is now 112 tests, all passing.

## v0.6.8 -- 2026-07-21 -- hotfix: World tab "QThread destroyed while running" crash
- Fix a real, reproducible crash (`QThread: Destroyed while thread '' is still running` / `Aborted (core dumped)`) introduced by v0.6.7's World tab background world-size scanner. `WorldTab._start_stats_worker()` unconditionally created a new `QThread` and overwrote `self._stats_thread`, even when a previous scan's thread was still alive -- reachable through completely ordinary use (opening the World tab and clicking Refresh again before the first scan finished, or a completed backup/swap/reset/wipe triggering its own post-op refresh while the tab-load scan was still running on a large GTNH-scale world).
- `_start_stats_worker()` now queues the newest request in `self._stats_pending` and returns immediately if a scan is still running, instead of touching the live `QThread` reference at all. The queued request is only started from `_stats_thread_finished()`, which only runs after the thread has actually stopped -- never destroying a still-running `QThread`.
- Added `tests/test_world_stats_thread_guard.py` (3 tests) as a permanent regression guard for this exact pattern. Suite is now 106 tests, all passing.

## v0.6.7 -- 2026-07-21 -- World tab overhaul, memory suggestion, tab reorg, UI polish
- **World tab overhaul** (`crucible/ui/tabs/world_tab.py`, full rewrite): added "Set Seed", "Reset World" (start-over, keeps a mandatory safety backup and renames the old world aside so it's recoverable), and "Wipe World" (permanent delete, requires typing `WIPE` to confirm, no safety backup by design) alongside the existing named backup/swap workflow. World size and per-dimension stats are now computed on a background worker thread instead of the GUI thread, with collapsible dimension display once a world has more than 6 dimensions, fixing a UI freeze/"Not Responding" spell when opening the tab on large modpack worlds (e.g. GTNH's many dozens of dimension folders).
- **New world logic in `BackupManager`** (`crucible/data/backup_manager.py`): `reset_world()` + `ResetWorldWorker`, `wipe_world()` + `WipeWorldWorker`, following the same background-thread and safety-backup conventions as the existing swap workflow.
- **Suggested server memory**: the Setup tab's memory editor now shows a "Suggested for this machine" amount with a one-click "Apply suggested" button, plus a **GB/MB unit dropdown** next to each of `-Xms`/`-Xmx` so values can be entered in either unit (`crucible/ui/tabs/setup_tab.py`). The suggestion reserves the larger of 2 GB or 25% of total RAM for the OS/everything else, then clamps the remainder to a sane 1-16 GB range.
- **Tab reorganization**: reordered to Setup, Console, Mods, World, Config, Backups, Players, Notes, Info, and folded the standalone System tab's live performance stats into the bottom of the Info tab instead of a separate tab (`crucible/ui/instance_panel.py`, `crucible/ui/tabs/info_tab.py`). `ConfigTab` gained `reload_from_disk()` so the World tab can refresh Config's in-memory state after a swap/reset/wipe changes `level-name` on disk.
- **Readability/width fixes**: the "Add Server Instance" dialog's register-existing-server fields (Server path, Display name, Version, tmux session) no longer clip their text/placeholders -- the dialog is wider and each field has an explicit minimum width (`crucible/ui/add_dialog.py`).
- **More sidebar right-click options**: "Open server folder", "Open backups folder", and "Copy server path" were added to the instance right-click menu, alongside also repairing a pre-existing text-encoding corruption that had silently turned the "Remove from Crucible..." menu item's trash icon into replacement-character boxes (`crucible/ui/sidebar.py`).
- Expand the suite from 93 to 103 tests, covering World Reset/Wipe (safety backup taken, rename-aside recovery, no-op on an already-empty world, permanent delete with no backup) and the suggested-memory heuristic (default fallback, 512 MB rounding, 1-16 GB clamping, monotonic with more RAM).

## v0.6.5 -- hotfix: World tab crash on launch
- Fix `NameError: name 'WorldTab' is not defined` when opening the GUI. v0.6.4 referenced the new `WorldTab` class in `instance_panel.py` but the import statement at the top of that file was never updated to include it.

## v0.6.4 -- 2026-07-21 -- World Backup & Swap
- Add reliable **world identification** to `ServerInstance` (`crucible/data/instance_model.py`): `world_root_path()` resolves `level-name` from `server.properties` (defaulting to `"world"` when unset/missing, matching vanilla behavior), `world_size_bytes()` recursively sums the world folder's size, and `world_dimension_dirs()`/`dimension_label()` detect `DIM*` sibling folders (e.g. `DIM1` = The End, `DIM-1` = The Nether) nested inside the world root, matching the Forge/Fabric/modern-Paper layout used by modpacks like GTNH.
- Extend `BackupEntry`/`BackupManager` (`crucible/data/backup_manager.py`) with **named world slots**: an optional user-supplied `slot_name` stored in a small backward-compatible sidecar JSON file per backup, `rename_slot()`, and prune-exemption for named slots so an intentional checkpoint (e.g. "Pre-1.20 update") is never silently deleted by count/age-based pruning -- only unnamed auto-backups are prunable by default.
- Add **post-write integrity verification**: every backup is re-opened immediately after writing and checked for a valid, non-empty `level.dat` before being reported as successful; a backup that would have silently truncated now raises instead of being trusted.
- Add a **safe world swap workflow** (`BackupManager.swap_world()` + `SwapWorker`): refuses to run unless the live tmux status is exactly `stopped` (fails closed on `running`, `unknown`, `unmanaged`, `missing`, and `tmux_missing`), always takes an automatic pre-swap safety backup of the current world first, performs an atomic rename-based swap (never in-place file copying), verifies `level.dat` and dimension-folder counts after extraction, and **automatically rolls back** to the pre-swap folder if verification fails at any point -- the live world is never left in a half-swapped state. Old pre-swap folders are kept as an extra recovery net and can be pruned on demand via `prune_pre_swap_dirs()`.
- Add a new **World tab** (`crucible/ui/tabs/world_tab.py`): current-world summary (name, size, dimensions present), a named "Backup this world..." quick action with the same tmux-aware save-flush gating as the Backups tab, a saved-worlds table with per-slot Swap/Rename/Delete actions, an explicit pre-swap confirmation dialog that spells out every safety step before it runs, and a pre-swap-folder cleanup control. Wired into `InstancePanel` alongside the existing tabs, including its own busy-state in the panel's active-operation and close-guard checks.
- Cross-link `ConfigTab`'s existing `level-name` danger warning to the new World tab's Swap action, since editing `level-name` directly bypasses every safety check the swap workflow provides.
- Expand the suite from 78 to 93 tests, covering world identification, named-slot metadata and pruning, backup integrity verification, and world swap (success, rollback on verification failure, mismatched-`level-name` refusal, and first-time swap-in with no prior world).

## v0.6.3 — 2026-07-21 — starting-status fallback detection + in-app memory editor
- Fix GUI status potentially getting stuck on "STARTING..." indefinitely if log-file-based "Done" detection missed the startup line. While status is `starting` and the tmux session is confirmed alive, the panel now also captures the live tmux pane tail and searches it for the same `Done (Xs)!` pattern used by the log watcher (shared from a new Qt-free `crucible/process/startup_patterns.py` module so the two detection paths can never drift apart); a match promotes `starting` -> `running` immediately even if the log-file watcher missed it.
- Add `TmuxManager.capture_pane_tail()` as a public, bounded (200 lines / 8000 chars) way to read the current pane's recent output for this fallback check.
- Add an in-app **server memory (Java heap) editor** to the Setup tab: shows this machine's total RAM, lets you set `-Xms`/`-Xmx` in MB, and saves by rewriting only those two flags inside `java_args` -- every other flag (`@java9args.txt`, IPv4 stack flags, GC tuning, etc.) is preserved exactly. Warns if the requested `-Xmx` exceeds or is close to the machine's installed RAM, and rejects `-Xms` > `-Xmx` or non-positive values before saving. Takes effect on the next server start; does not resize an already-running JVM's heap.
- Add `ServerInstance.get_memory_mb()` / `set_memory_mb()` helpers (`crucible/data/instance_model.py`) backing the new editor, with support for existing `K`/`M`/`G`-suffixed values and for java_args that have no `-Xms`/`-Xmx` tokens yet.
- Expand the suite from 71 to 78 tests, covering the new memory parsing/rewriting logic (unit conversion, flag preservation, insertion when absent, min > max, and non-positive validation).

## v0.6.2 — 2026-07-21 — GTNH reboot-wrapper crash/stop detection
- Root cause of "Stop looks like it's being restarted": GTNH's own `startserver-java9.sh`/`.bat` wrap java in a `while true` loop that auto-reboots java ~12 seconds after ANY exit (crash or graceful stop) unless Ctrl-C is sent during the countdown. Because `probe_running()` only checked `tmux has-session` (which the wrapper keeps alive forever), Crucible could never see this.
- Add `TmuxManager.pane_current_command()` and `TmuxManager.is_java_foreground()` to inspect the tmux pane's actual foreground process instead of only the session's existence.
- `stop()` now sends `Ctrl-C` to the pane the first time it observes java is no longer the foreground process (while the session is still alive), interrupting the wrapper's reboot countdown before it can relaunch java; a clearer failure message is reported if the session still doesn't close afterward.
- `Watchdog._poll()` now also treats `is_java_foreground() == False` held for `CRASH_CONFIRM_POLLS` consecutive polls as a confirmed crash, even while `probe_running()` stays `True` under a reboot-wrapper session, so real crashes are detected and reported instead of silently missed.
- Confirmed the existing `TmuxManager.start()` / `is_running()` guard already prevents a duplicate/competing java launch if Crucible's own auto-restart fires while the wrapper script's own countdown is also about to relaunch java.
- Diagnosed two distinct, unrelated `SIGSEGV` crashes reported against GTNH 2.8.4 on OpenJDK Temurin 25+36: a JIT/C2 compiler crash in `ShapedRecipes.func_77569_a`, and a native `libc __strchr_avx2` segfault — both crash types are independent of this wrapper-loop fix; consider Java 17/21 LTS as a more battle-tested runtime if either recurs.
- Expand the suite from 60 to 68 tests, covering pane-foreground detection, Stop's Ctrl-C interrupt behavior, and watchdog crash detection under a surviving reboot-wrapper session.

## v0.6.1 — 2026-07-21 — runtime truth and tmux console correction
- Fix the root cause of GUI console, whitelist, save-flush, TPS, and Stop failures: tmux pane commands require exact target-pane syntax `=session:`, while v0.6.0 incorrectly passed target-session syntax `=session` and received `can't find pane`.
- Add a real tmux integration regression that creates a live session, sends `whitelist add Roaring4`, presses Enter, and verifies the exact received input; also verify capture-pane, has-session, and kill-session target forms.
- Treat tmux query timeout/error as `unknown`, never as offline; transient query failures no longer trigger false GUI offline state, transition completion, watchdog crashes, restarts, or destructive decisions.
- Detect matching Java server processes outside the configured tmux session as `unmanaged` rather than stopped; disable unsafe Start/Restart and explain why Crucible cannot control that console.
- Return actionable tmux stderr in GUI console, whitelist/op, backup save-flush, Stop, and CLI command failures.
- Make graceful Stop permanently non-destructive: timeout never silently force-kills. The GUI must ask explicitly before a no-world-save kill.
- Restore watchdog monitoring and online state after a cancelled/failed Stop or Restart stop phase.
- If an accepted typed `stop` does not actually stop within 120 seconds, re-check live tmux truth and resume monitoring instead of remaining stuck in a fictional stopping state.
- Fix duplicate/eager Info-tab refresh work and a duplicate `unknown` theme key that hid the intended warning color.
- Expand the suite from 54 to 60 tests, including live tmux command delivery, unknown status, unmanaged processes, watchdog uncertainty, and no implicit force-kill.

## v0.6.0 — 2026-07-21 — final release
- Fix installed launcher self-location through `~/.local/bin/crucible` symlinks.
- Fix the `Watchdog.unwatch` PyQt slot signature crash and guard all slot arities.
- Never destroy a still-running QThread after a timed wait; add lifecycle regression scans.
- Lazy-load expensive server tabs and reuse background health status so switching servers does not synchronously scan mods, backups, players, processes, and validation data all at once.
- Move focused TPS sampling off the GUI thread and bound console tmux command timeouts.
- Interpret an exact console `stop` or `/stop` as lifecycle intent, unwatch crash recovery, show `stopping`, and then let log/tmux observation confirm the actual process exit. Similar text such as `say stop` and `stopsound` is not misclassified.
- Report externally deleted server directories as `missing`, while keeping a still-running tmux session controllable even if its files vanished.
- Make add/remove/update/reorder registry commits disk-first and transactional so failed writes cannot create phantom or lost in-memory rows.
- Before either unregistering or deleting a server, probe the exact tmux session live and fail closed on running sessions, timeouts, or unexpected tmux errors; never trust a potentially stale sidebar dot for destruction.
- Detect outside edits/replacements/deletion of `instances.json`, block silent clobbering, and require a safe restart to reconcile; malformed/duplicate registry rows disable writes rather than destroying evidence.
- Expand the regression suite to 52 tests, including the real installed-launcher symlink path.

## v0.6.0 — deep reliability and safety audit
- Prompt to save/discard/cancel unsaved server.properties edits before reload, switch, or removal.
- Block instance switching during active work and safely roll the sidebar selection back.
- Make recursive server deletion transactional, rollback-capable, and unavailable while running.
- Bound crash reports, JAR metadata, registry files, quarantine history, and player JSON reads.

- Detect immediate start-script failure without an unbounded duplicate log.
- Prevent config boolean/key desynchronization and fix Prism export crash.
- Reject modpack path traversal, symlink escapes, and non-HTTPS download URLs.
- Make backups atomic, unique, and ZIP-verified; warn and flush before live backup.
- Reject ambiguous IDs, invalid/duplicate tmux sessions, and unsafe recursive deletes.
- Never fabricate player UUIDs; use the running Minecraft server to resolve profiles.
- Remove generated package metadata/patch artifacts and add regression tests.
- Move server installation and Prism/archive imports off the GUI thread.
- Force exact tmux session targets and send console commands as literal text.
- Fix KDE Konsole/terminal attach argument handling.
- Run periodic tmux health checks off the GUI thread.
- Isolate backup completion from rapid instance switching.
- Defer dialog close/accept until every worker thread has actually exited.
- Replace the duplicated legacy installer with a staged, smoke-tested, rollback-safe updater.
- Add a verified one-line downloader with exact release assets, SHA-256 checks, and safe ZIP validation.
- Package the application icon explicitly and add release-script regression tests.
- Preserve watchdog crash counts across automatic restarts and reset only after stable uptime.
- Require repeated tmux misses before declaring a crash and enforce the configured loop limit.
- Bound log, public-IP, and avatar reads; publish avatar cache files atomically.
- Prevent closing dialogs/app while live workers could be destroyed.
- Route Prism export through the privacy-safe client exporter (never worlds/admin files).
- Bound archive expansion/network downloads and require verified HTTPS.

## v0.5.1 — 2026-06-21

Follow-up to the v0.5.0 release: audited the v0.5.0 fixes (all confirmed good)
and added the quality-of-life tools you actually reach for while running a
modded server.

### Added

- **Console search (Ctrl+F).** A find bar with next/previous, wrap-around, and
  live incremental matching — invaluable for hunting a stack trace or a specific
  mod ID in a noisy modpack log. Esc closes it.
- **"Hide TPS poll output" toggle (on by default).** The focused-only TPS poll
  runs every 30s; its responses (`tick query` / `tps` / `Mean tick time`) are
  now parsed for the readout but kept *out* of the console so they don't bury
  real log lines. Untick to see them.
- **Copy log button.** Copies the whole console buffer to the clipboard — handy
  for sharing a crash when asking for help.
- **Player "Quick effects" menu.** Right-click an online player → *Quick effects*:
  Heal, Feed, Fire resistance, Night vision, Water breathing, and Clear all
  effects — the everyday admin actions, one click away (particles hidden).

### Verified

- Re-audited every v0.5.0 change line by line: the NeoForge/1.21 `tick query`
  TPS fix, Minecraft-style Tab completion, recently-played persistence, teleport
  dialog, and focused-only polling are all correct and intact.

## v0.5.0 — 2026-06-21  (RELEASE)

The server is confirmed working end-to-end (Create+ 1.21.1 NeoForge boots and
plays). This is the first build tagged as a RELEASE.

### Fixed

- **NeoForge 1.21 no longer spams "Unknown or incomplete command".** The
  background TPS poll was always sending `forge tps`, which NeoForge 1.21
  doesn't understand — so the console logged an error every 30 seconds. The TPS
  command is now chosen by *both* Minecraft version and loader:
  - Minecraft **1.21+** uses the built-in vanilla `tick query` (works on every
    loader: vanilla, Fabric, Forge, NeoForge).
  - Older Forge uses `forge tps`; older NeoForge uses `neoforge tps`.
  - Paper-family servers keep `tps`.
  Vanilla/Fabric below 1.21 are still left alone (no command exists).

### Added

- **Minecraft-style Tab autocomplete in the console.** Press Tab to complete the
  command under the cursor and Tab/Shift+Tab to cycle matches, 1:1 with the
  in-game feel. Completes command names, subcommands (e.g. `tick → query`,
  `gamemode → creative`, `forge/neoforge → tps`), dimensions after `in`, and the
  names of online players for player-targeting commands. ↑/↓ history still works.
- **"Recently played" player state.** Players who leave (or who were online when
  the server stops) are kept in a dim *recently played* section instead of just
  disappearing, with "last seen" times. Persisted per-server so it survives app
  restarts. Right-click → *Forget* to remove one.
- **Player teleport dialog.** Right-click a player → *Teleport…* to send them to
  X/Y/Z in a chosen dimension (Overworld / Nether / End / current) or directly
  to another online player.
- **Player info / stats.** Right-click → *Player info / stats…* shows first/last
  seen, sessions, tracked playtime, plus world stats (play time, deaths, mob &
  player kills, jumps, damage, distance) read on demand from the world save.
- **More detail when focused:** the console TPS readout now also shows MSPT when
  the server reports it.

### Changed

- **Stop gathering info nobody's looking at.** TPS is now polled *only* while the
  server is running **and** the Console tab is focused; switching tabs stops it.
  The System tab was already focus-gated. Player stats are read only when you
  open the info dialog — nothing is collected in the background that isn't used.

## v0.4.9 — 2026-06-19

### Fixed

- **"Fix loading errors" now actually finds the culprit mod.** The previous
  release detected the `invalid dist DEDICATED_SERVER` crash but reported "the
  crash log did not name which mod" on real crash *reports*, because the parser
  only understood the console wording (`- Name (id) has failed to load`). It now
  reads every format FML/NeoForge emits:
  - `Failure message: Name (id) has failed to load` (crash-report block)
  - `Mod file: …/<jar>.jar` — the offending jar named directly
  - `Failed to create mod instance. ModID: <id>`
  - `TRANSFORMER/<id>@<version>` stack frames
- **Auto-quarantine is now reliable.** Crucible disables the offending jar found
  by any of the above signals (the `Mod file:` path is matched against the
  installed jars), then — if the crash truly names nothing — falls back to
  scanning `mods/` for client-only jars and disabling those automatically.
- **No more false positives.** Loader/engine jars and `Using Mod File:` JarJar
  dependency warnings are ignored, and a jar is no longer mistaken for the
  loader just because its version string contains "NeoForge" (e.g.
  `statuseffectbars-1.21.1-NeoForge-1.0.2.jar` is correctly treated as a mod).

## v0.4.8 — 2026-06-19

### Fixed

- **Client-only mods no longer crash dedicated servers (auto-fix).** A new
  loading-crash diagnostics engine recognises the classic
  `Attempted to load class …/Screen for invalid dist DEDICATED_SERVER`
  failure (e.g. *Status Effect Bars* in Create+), reads the crash report,
  figures out which jar provides the offending mod id (Fabric `fabric.mod.json`
  + NeoForge/Forge `mods.toml`), and quarantines just that client-only jar by
  renaming it to `*.jar.disabled` — your server-side mods are never touched.
  Re-enable any time from the Mods tab. It also recognises missing/unsupported
  mandatory dependencies and duplicate mods for clearer guidance.

### Added

- **"Fix loading errors…" (right-click a server in the sidebar).** Diagnoses
  the latest crash and offers to disable the culprit client-only mod(s) with one
  click, then tells you to start again.
- **`crucible fix-loading <name>` CLI.** `--apply` to quarantine, `--scan` for a
  static client-only scan (no crash needed), `--restore` to re-enable previously
  quarantined mods, and `--log FILE` to analyse a specific crash/log file.
- **Sidebar drag & drop.** Drag servers in the left pane to reorder them (the
  order is saved). Drop a Prism/MultiMC instance, `.mrpack`, `.zip`, or server
  folder onto the list to import it. Drag a server *out* of the list to copy its
  folder into a file manager, and use the new **"Export for Prism…"** right-click
  action to package a server as a `.zip` you can import via Prism's
  *Add Instance → Import from zip*.

## v0.4.7 — 2026-06-19

### Added

- **One-click server-side modpack hosting.** A new "Install a modpack instead…"
  button in the New Server dialog opens a Modrinth modpack browser. Pick a pack
  and Crucible does everything: downloads the correct dedicated-server loader
  (Fabric/Forge/NeoForge/Quilt/Vanilla) at the pack's Minecraft version, pulls
  every server-side mod from the pack manifest (skipping client-only mods),
  applies the pack's `server-overrides`/`overrides` (configs, server.properties,
  etc.), writes the start script and EULA, and registers the instance — no
  manual mod wrangling. Also available headless via
  `crucible install-modpack <id-or-slug>` and `--mrpack <file>`.
- **Add-a-mod browser: infinite scroll.** Results now load 30 at a time and
  fetch more automatically as you scroll, instead of a single fixed page.
- **Add-a-mod browser: Client / Server filter.** A filter row at the top lets
  you show client- and/or server-side mods (both on by default).
- **Mods tab: per-mod actions.** Right-click any installed mod to Enable/
  Disable it, Check for updates (Modrinth), Verify dependencies, open its
  Modrinth page, or Delete it. Dependency verification scans every recorded mod
  and reports anything missing.

## v0.4.6 — 2026-06-19

### Added

- **Mod browser reworked into a Prism-style UI** (`add_mod_dialog.py`): opens
  to the most popular mods compatible with the server's MC version/loader
  (`modrinth.browse_popular`), shows icons, author, download/follower counts,
  and a detail panel with description, server-compatibility tag
  (client-only / server-required / server-ready), and a live dependency
  preview before installing. Icons and dependency resolution load on
  background threads so the UI never blocks.
- `crucible/mods/modrinth.py` gained `browse_popular()`, `fetch_bytes()`
  (for icons), `humanize_count()` (754M / 134K style formatting), and richer
  `ModHit` fields (`author`, `icon_url`, `follows`, `client_side`,
  `server_side`).

### Changed

- **New Server dialog**: the destination folder now auto-derives from the
  display name as you type, until you manually edit the folder field or use
  Browse… (`new_server_dialog.py`) — previously the name was guessed from the
  folder, which was backwards for the common case.
- Disabled-button contrast improved in the theme (was unreadably dim).

## v0.4.5 — 2026-06-19

### Fixed

- **Server fails to bind its port on machines with IPv6 disabled.** New
  `crucible/process/netfix.py` forces the JVM onto the IPv4 stack
  (`-Djava.net.preferIPv4Stack=true` / `-Djava.net.preferIPv6Addresses=false`)
  on every start, fixing Netty bind error `-97`
  (`Address family not supported by protocol`) — which looks like a
  port-in-use problem but isn't, and changing the port does nothing. Applied
  both via `CRUCIBLE_JAVA_ARGS` (Crucible's own `start.sh`) and by patching
  `user_jvm_args.txt` for modern Forge/NeoForge run scripts that read JVM
  flags from there instead.
- **Faster start/stop status updates.** A new fast transition poll
  (`_TRANSITION_POLL_MS` = 1.2s) resolves the "starting…"/"stopping…" header
  as soon as the tmux session actually settles, instead of waiting up to the
  5s health-check interval.

## v0.4.4 — 2026-06-19

### Added

- **"Copy connection address" now offers loopback / LAN / public separately**
  (`crucible/data/netinfo.py`): instantly shows `127.0.0.1:<port>` (this PC
  only) and the detected LAN IP (e.g. `192.168.x.x:<port>`, for other devices
  on the same network) with no network calls, and fetches the public WAN IP
  (needs port-forwarding) as a third option. Replaces the old single
  ipify-only public-IP button, which was misleading when testing from the
  same network as the server (NAT hairpinning doesn't loop back to it).
- **Player actions menu** (Players tab): right-click or double-click an
  online player for op/deop, gamemode, teleport to spawn, give item,
  whisper, kick, ban, and pardon — sent as console commands via tmux.
- **Resource monitor** (`crucible/process/resource_monitor.py`): dependency-free
  per-server CPU% / RSS sampling read from `/proc`, surfaced in a new
  **System tab** (`system_tab.py`).
- **Modrinth mod browser/search** (`crucible/mods/modrinth.py`) and an
  "Add mod" dialog (`add_mod_dialog.py`) for searching and installing mods
  directly from the Mods tab.
- **Client pack export** (`crucible/exporters/client_export.py` +
  `client_export_dialog.py`): builds a Prism/MultiMC-importable client pack
  from a running server's mods/config so players can join with matching mods.
- **Drag-and-drop import.** The main window now accepts dropped Prism
  instances, modpack archives, or server folders directly onto the sidebar.
- Console tab gained quick-command affordances.

## v0.4.3 — 2026-06-19

### Added

- **`server.properties` validator and auto-repair** (`crucible/data/properties.py`):
  detects invalid values (e.g. a blank `server-port=` that crashes the server
  with a `NumberFormatException` before it boots), suggests fixes for unknown
  keys, and can auto-correct crash-causing values (advisory ones need
  `--all`). Always writes a `.bak` backup before changing anything.
- **Pre-flight auto-repair before server start.** Both the GUI (Start/Restart
  buttons in `instance_panel.py`) and CLI now run the properties check before
  launch and silently fix blocking errors, surfacing what changed.
- New GUI dialog `properties_dialog.py` (`PropertiesFixDialog`) and a
  "Check settings" button on the Setup tab.
- New CLI command: `crucible fix-properties NAME [--apply] [--all]`.

## v0.4.2 — 2026-06-18

### Added

- **Create a brand-new server from scratch.** New "Create a new server — easiest"
  path in the Add Server dialog (`new_server_dialog.py`) and matching CLI
  (`crucible create-server`, `crucible list-mc-versions`). Vanilla is the
  simplest option; Fabric, Forge, NeoForge, and Quilt are also supported.
- **Server loader installer** (`crucible/importers/serverloader.py`): downloads
  and installs the correct server jar/launcher for a chosen Minecraft version
  and loader, including running the Forge/NeoForge installer jar
  (`--installServer`) when required.
- **Install server loader during Prism import.** `import-prism --install-server`
  and the GUI import path can now fetch a matching server loader automatically
  when the imported pack doesn't already include one.
- Setup tab gained an "Install server loader" action wired to the new
  installer.

## v0.4.1 — 2026-06-18

### Added

- **Mod downloader** (`crucible/importers/downloader.py`): best-effort
  Modrinth/CurseForge mod fetcher — threaded, retries, TLS, atomic writes,
  hash verification, skips server-unsupported mods, never raises.
- `import_prism_source` gained `download_mods` / `download_log_cb` /
  `download_progress_cb`; results are recorded in `import-summary.json` and
  surfaced as warnings.
- "Download from pack" button (Mods tab) with a progress dialog
  (`download_dialog.py`); the Add Server dialog offers a download step right
  after import.
- New easy-mode **Setup tab** (now the first tab): a readiness checklist with
  one-click Accept EULA, Open Folder, Copy Connection Address, and Download
  Mods actions.
- Add Server dialog reworked so Prism/modpack import is the primary path,
  with a new-folder picker; manual registration moved below.
- New `ServerInstance` helpers: `readiness()`, `eula_accepted()` /
  `set_eula_accepted()`, `java_info()`, `has_server_launcher()`,
  `server_port()`.
- New CLI commands: `download-mods`, `accept-eula`, `doctor`; plus
  `import-prism --download-mods`.

### Changed

- `crucible.data` and `crucible.process` now lazy-import their PyQt-backed
  classes, so CLI-only commands (and `--help`) work without PyQt6 installed.

### Fixed

- Hardened `_on_ip_fetched` (None-guard, always returns `ip:port`).
- Fixed a broken Minotar avatar URL; avatar cache moved to
  `~/.local/share/crucible/avatars`.

## v0.4.0 — 2026-06-18

### Added

- **Prism/Modrinth/CurseForge import** (`crucible/importers/prism.py`):
  imports installed Prism/MultiMC instances (`instance.cfg`), Modrinth
  `.mrpack` archives, and CurseForge/Flame pack zips into a server-ready
  folder, copying only server-safe content (`mods/`, `config/`,
  `defaultconfigs/`, `kubejs/`, `scripts/`, `patchouli_books/`, etc.) and
  skipping client-only content (`resourcepacks/`, `saves/`, `options.txt`,
  etc.).
- Generated server wrapper on import: `start.sh` (supports Forge, NeoForge,
  Fabric, Quilt, Paper, vanilla launch layouts), `server.properties`,
  `eula.txt` (defaults to `eula=false` unless `--accept-eula`),
  `.crucible/import-summary.json`, and `CRUCIBLE_IMPORT.md`.
- New CLI commands: `crucible scan-prism <path>` and
  `crucible import-prism <source> <target> [--overwrite] [--accept-eula]`.
- Add Server dialog gained "Import Prism Instance…" and "Import Modpack
  Archive…" actions.
- `ServerInstance` now stores `pack_source`, `minecraft_version`, `loader`,
  `loader_version`, `prism_source`; shown in the Info tab.
- `TmuxManager.start()` passes `java_args` into the generated start script via
  `CRUCIBLE_JAVA_ARGS`, safely shell-quoted.

## v0.3.4 — 2026-04-17

### Fixed

- **Sidebar is now freely resizable.** Removed the hard 300 px max-width cap;
  the splitter handle is now visible and draggable. The pane can also be
  collapsed completely by double-clicking the handle.

- **Config tab: true/false properties now use a dropdown.** Boolean values in
  `server.properties` show a green/red `QComboBox` (true / false) instead of a
  plain text cell — one click to toggle, no typos possible.

- **Server stuck on "Starting…" — fixed.** Root cause: `_TmuxWorker` was being
  garbage-collected by Python before its QThread had a chance to run it.
  PyQt6 holds only a weak reference to connected bound methods, so the worker
  object vanished, the `finished` signal never fired, and the button stayed
  frozen. Fix: `InstancePanel` now keeps a strong reference to every worker
  until its thread finishes.

- **Console printing no lines while stuck on "Starting…" — fixed.** Same root
  cause as above (thread never ran → tmux session never opened → no log file).
  The console status line now shows "⏳ Waiting for server log…" immediately
  after attach so you can see that the watcher is active.

- **Player heads added.** The "Online Now" list in the Players tab now shows
  each player's current skin face sprite (fetched asynchronously from
  `minotar.net`). Avatars are cached for the session; any fetch failure is
  silently ignored so the tab still works offline.

- **Backups no longer deleted on reinstall.** Backup storage moved from
  `~/.local/share/crucible/backups/` (inside `APP_HOME`, wiped by every
  `install.sh` run) to `~/.local/share/crucible-backups/` (separate directory,
  never touched by the installer). `install.sh` automatically migrates any
  existing backups from the old location on first run.

### Fixed / Improved
- **Install is now genuinely self-contained.** `install.sh` works from anywhere —
  Downloads, Desktop, /tmp — it copies itself to `~/.local/share/crucible/` before
  installing, so the extracted zip folder is fully disposable after install.
- **No more editable-mode (`-e`) install.** The old approach left the source code
  sitting wherever you extracted the zip and required it to stay there forever.
  v0.3.2 does a real install: you can delete the zip and extracted folder immediately.
- **Auto-cleanup prompt.** At the end of install, the script offers to delete
  the extracted folder for you.
- **One-liner installer.** `get-crucible.sh` lets you install with a single
  `bash <(curl …)` command — no manual downloading or extracting.
- **Flat zip structure.** Removed the confusing nested `build/` folder.
  The zip now extracts to `crucible_v0_3_2/` with `install.sh` at the top level.
- **PATH fix is automatic.** If `~/.local/bin` wasn't in your PATH, the installer
  adds it to `~/.bashrc` without asking.

## v0.3.1 — 2026-04-16

- Initial release with GUI and CLI
- tmux-backed server management
- Backup tab, mods tab, config tab, console tab, players tab
- Instance registry at `~/.config/crucible/instances.json`
