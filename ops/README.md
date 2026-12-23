# Sky Deck release operations

The release-package tooling below targets a future supported Pi-local runtime. It is separate from the temporary living-room deployment: the Mac runs the companion, and a loopback SSH bridge feeds the Pi’s existing Raspbian Chromium60 kiosk. The TV and Buffalo left/right controls have been confirmed. Private state is canonical under the Mac’s `~/Library/Application Support/SkyDeck/state`; preserve its single usage ledger during updates. See [Architecture](../Architecture.md) for the current preview and its Mac dependency, and [the inspected legacy kit](legacy_tv/README.md) for its deployed helper source and offline checks.

`skydeck_ops.py` uses Python's standard library for versioned builds, integrity verification, safe staging, atomic activation, and rollback. Private state stays outside releases. Environments are versioned by requirements digest so an older release can recover its matching dependencies.

```text
<SKY_DECK_ROOT>/
  releases/0.1.0/{manifest.json,app/...}
  current -> releases/0.1.0
  previous -> releases/<prior version>
  envs/<requirements SHA-256>/bin/python
<SKY_DECK_STATE_DIR>/             # private, mode `0700`; never packaged/served
  home-location.json
  ...astronomy, imagery, NASA and browser caches
```

## Build and verify locally

From the application folder containing `sky-deck-demo.html`:

```sh
SKY_BUILD_DIR=/absolute/private/skydeck-releases
python3 ops/skydeck_ops.py build --source . --output "$SKY_BUILD_DIR" --version 0.1.0
python3 ops/skydeck_ops.py verify "$SKY_BUILD_DIR/sky-deck-0.1.0.tar.gz" --sha256 "REPLACE_WITH_TRUSTED_SHA256"
python3 -m unittest discover -s ops -p 'test_*.py'
```

The public allowlist includes frontend/runtime/ops, credited assets and portable public tests. It excludes work, private configuration/caches, virtual environments, `.git`, logs and known private snapshots. Symlinks in selected trees are refused. Public NOAA snapshot images and video formats remain included. A reference-coverage test detects omitted static dependencies.

Outputs: tarball, `.sha256`, and `.manifest.json`. The embedded manifest inventories each file's size/hash; generated `app/release.json` identifies the version/build. SHA-256 verifies integrity, not publisher identity: use a separately trusted/reviewed digest when transferring an archive. Builds require an explicit version, never overwrite it, and need no Git repository.

## Future device preparation

Run a reviewed installer copy as a dedicated desktop user on the new OS. Examples use `/home/skydeck`; change every absolute path to match the device.

```sh
SKY_ROOT=/home/skydeck/.local/share/skydeck
SKY_STATE=/home/skydeck/.local/share/skydeck-private
python3 /path/to/reviewed/skydeck_ops.py install /path/to/sky-deck-0.1.0.tar.gz --root "$SKY_ROOT" --sha256 "REPLACE_WITH_TRUSTED_SHA256"
```

`install` only verifies/stages. It does not switch, download code, install dependencies, run root commands, or register a service. Extraction accepts exactly the manifest's regular-file inventory; traversal, links, duplicates, unexpected/missing files, oversized payloads and changed bytes fail.

Provision a new environment using approved ARM64 wheels. Current pins were tested on the Mac, not ARM64; Python 3.11/3.12 are candidates to validate. Do not copy the Mac venv or mutate a prior environment in place.

```sh
SKY_REQ_ID=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["requirementsSha256"])' "$SKY_ROOT/releases/0.1.0/manifest.json")
python3.11 -m venv "$SKY_ROOT/envs/$SKY_REQ_ID"
"$SKY_ROOT/envs/$SKY_REQ_ID/bin/python" -m pip install --no-index --find-links /path/to/reviewed-arm64-wheelhouse --requirement "$SKY_ROOT/releases/0.1.0/app/runtime/requirements.txt"
"$SKY_ROOT/envs/$SKY_REQ_ID/bin/python" -m pip check
"$SKY_ROOT/envs/$SKY_REQ_ID/bin/python" -m unittest discover -s "$SKY_ROOT/releases/0.1.0/app/tests"
```

The requirements digest identifies the intended environment; it does not attest installed wheel contents. Retain older environments for rollback.

Privately provision `home-location.json` and compatible caches in `$SKY_STATE` with directory mode `0700` and files `0600`. Never put state/environments inside a served release. Adapt `examples/runtime.env.example` into a reviewed `~/.config/skydeck/runtime.env` with mode `0600`. Its paths must be literal absolutes, not `~` or shell substitutions. The launcher pins the real release/static directory, overrides the process version from its verified manifest, and removes PYTHONPATH/user-site injection.

## Optional user services and activation

Templates are prepared, not registered. On the target Linux desktop, copy reviewed `systemd/skydeck-*` files into `~/.config/systemd/user/`, then:

```sh
systemctl --user daemon-reload
python3 /path/to/reviewed/skydeck_ops.py activate 0.1.0 --root "$SKY_ROOT" --envs-dir "$SKY_ROOT/envs"
systemctl --user enable skydeck-companion.service
systemctl --user enable --now skydeck-health.timer
```

Activation verifies staged bytes/environment availability, atomically changes pointers, restarts the companion, and waits up to 35 seconds. Both `/api/health` process version and `/release.json` static identity must match. Switch/sync/restart/readiness failure restores the original pointers and restarts/checks the previous release; an initial failure stops the service. Recovery failures are reported honestly. Concurrent operations are locked.

The companion remains bound to literal 127.0.0.1. Its user unit restarts on failure with bounded restart bursts, a private umask and journal rate limits. These follow the [systemd service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html) and [execution](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html) documentation. Device-specific systemd/desktop behavior remains untested.

The optional kiosk requires installed Chromium and a working graphical user session. Set `SKY_DECK_CHROMIUM` in the environment file, import the session's actual display variables, then:

```sh
systemctl --user import-environment DISPLAY WAYLAND_DISPLAY
systemctl --user enable --now skydeck-kiosk.service
```

It waits for exact-release health and uses a dedicated private profile, 64 MiB disk cache, and the normal browser sandbox. Both launchers refuse root. Graphical-session target/display integration and boot-without-login must be deliberately configured/tested on the chosen OS; they are not installed by this tooling.

## Routine updates and recovery

Build a new approved version, verify/stage it, provision any changed environment, run checks, then activate. State-format migrations need separate backups/migration review: code rollback preserves private state rather than reversing data changes.

```sh
python3 /path/to/reviewed/skydeck_ops.py status --root "$SKY_ROOT"
python3 /path/to/reviewed/skydeck_ops.py check --data
python3 /path/to/reviewed/skydeck_ops.py rollback --root "$SKY_ROOT" --envs-dir "$SKY_ROOT/envs"
journalctl --user -u skydeck-companion.service -u skydeck-health.service --since today
```

The optional health timer checks local identity/dashboard summaries every fifteen minutes. It reports stale/unavailable core feeds but neither installs code nor repairs providers. Retain releases/environments deliberately; no automatic deletion/update-channel polling exists. Keep the OS clock synchronized for astronomy/observation ages. Supported OS security/firmware maintenance is separate and needs backups and a tested reboot path.

Service journal rate limits bound bursts. Disk retention is system-wide: `examples/journald-bounds.conf.example` proposes 200 MiB/14-day retention; review its effect on other services before an administrator installs it. No script installs it. [journald storage limits](https://www.freedesktop.org/software/systemd/man/latest/journald.conf.html)

## API paths and scope

- `/api/health`: process readiness/version/bind, not a guarantee of fresh providers.
- `/release.json`: identity generated only in built packages.
- `/api/dashboard`: current application/source-summary contract.
- `/api/map/imagery/near`, `/wide`, `/api/nasa/image/{id}`: existing private-cache image routes.

`check` targets activated packages; an unversioned desktop tree has no generated `/release.json`. Offline tests cover malicious archives, private-file exclusion, required assets, tampering, activation/rollback, pointer-sync failures, process/static version mismatch, and provider fixtures. They do not establish Pi performance, Linux service startup, continuous uptime or live provider availability. These package tests do not attest the separate temporary TV bridge.

[API_MAINTENANCE.md](API_MAINTENANCE.md) separates data refresh, provider-contract checks, application releases and OS maintenance.
