# Vendored Temporary Admission dependency

Crucible vendors the small operator CLI from:

- Repository: https://github.com/Roaring1/temporary-admission
- Source file: `bin/listen`
- Source revision: `4ba211f26cc70b9565238c6a16ae06d2080d32d4`
- Vendored file: `crucible/admission/listen`
- SHA-256: `20c05ab58600eb0a63dee0fd9b316b0be61fa4fa052289c0ac96065a0b8794f6`
- License: MIT (see adjacent `LICENSE`).

The runtime mod is downloaded only on an explicit Install/Update action:

- Release: https://github.com/Roaring1/temporary-admission/releases/tag/v0.2.0-rc.4
- Asset: `TemporaryAdmission-Forge1710.jar`
- SHA-256: `90f34e442d5c5cef9409d4cfd831bb1a846bea1b0ebd5777a47bb193c8771a36`
- Known previous releases accepted for upgrade only:
  - v0.2.0-rc.2: `5a3ef05d4d4c90858c4f5f0045291121e6d8fdfa8ed0fc86cfac22744e97dfff`
  - v0.2.0-rc.3: `e44be0a62b805e0b74dffc53f481d68105a1747f2e71aa916c74726e9eeca80b`

## Update procedure

1. Review the upstream release and compatibility/security documents.
2. Copy the exact `bin/listen` source into this package and update `VENDORED_CLI_SHA256`.
3. Update `RELEASE_TAG`, `JAR_SHA256`, and the allowlist of known previous release hashes in `manager.py`.
4. Update the README and operator guide.
5. Run the admission manager/UI tests, full Crucible test suite, Qt smoke test and wheel package check.
6. Exercise the installer against a disposable synthetic Forge 1.7.10 instance, verifying the downloaded checksum and disabled-by-default config.
7. Do not replace unknown JAR hashes automatically. Add a prior hash to the upgrade allowlist only when it is an exact previously published artifact.
8. Never use this UI to start/restart a production server or modify network exposure.

The integration currently supports only the verified GTNH 2.9.0 / Minecraft 1.7.10 / Forge 10.13.4.1614 profile. It does not imply support for modern Forge, NeoForge, Fabric, Paper, Spigot, Folia, Purpur or Velocity.
