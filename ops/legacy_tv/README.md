# Inspected 2017 NOOBS TV preview

This kit reproduces the reviewed legacy installation: Pi 3B, Recalbox 17.12.02, inactive Raspbian 9 on partitions 6/7, and Recalbox as the normal partition-8 boot. It is specific to that inspected layout. It does not flash an image, resize partitions, program OTP, replace games/saves, or change the normal boot default.

`install_preview.py` defaults to a read-only plan. Run it from the inspected Recalbox installation, with the adjacent `payload` directory. Review the plan before explicitly adding `--apply`. It refuses an active/mismatched Raspbian root and unreviewed boot directives. An existing preview must use its recorded rollback/update procedure; do not rerun the fresh installer over it. Versioned backups preserve original metadata and verify current files before rollback.

The payload installs the desktop kiosk, bridge readiness helper and boot guard. A warm launch selects Raspbian partition 6 for that boot. Without a root-owned readiness confirmation, the guard returns to games after four minutes. The inspected Buffalo controller can return to games by holding **L + R + Select + Start for three seconds**. The guard reads controller events without grabbing them from Chromium.

## Private Mac bridge

Keep the deployed app, private state/venv and bridge under `~/Library/Application Support/SkyDeck/{app,state,bridge}`. LaunchAgents cannot reliably read protected Documents folders. Set the app's private `.env.local` and job arguments to canonical Library paths. Keep state/log directories mode `0700` and credential files `0600`, outside the app and Git. Move an existing state directory opaquely so its usage ledger remains authoritative; never restore older billing counters during rollback.

`mac_bridge.py` uses standard SSH with a pinned, already verified host key, dedicated identity, noninteractive authentication, keepalives and bounded reconnect delays. The only reverse listener is **Pi 127.0.0.1:8765 → Mac 127.0.0.1:8765**. Supply `--identity`, `--known-hosts`, `--host` and `--host-key-alias` explicitly. The generic alias default is `skydeck-tv`; it must match the verified known-hosts entry.

The `.plist.example` is an uninstalled template. Replace every host/path placeholder and create its private log directory before separately reviewing/installing it. The Mac companion must be running, the Mac awake and the user logged in. The bridge invokes the installed Pi readiness helper after connecting; the helper checks loopback health and the pi-owned Chromium main process, dedicated profile and an exact allowed live or demo kiosk URL. Confirm rendering and controls on the physical TV separately.

The optional fallback host uses the same pinned SSH identity; it does not relax host-key checking. A reviewed one-shot demo marker can select the fixed sample-flight URL for one launch. The kiosk validates ownership, permissions and file identity, then consumes that marker before startup. An absent or unsafe marker selects live mode. Other query strings and hosts are rejected by readiness checks.

`secure_ssh.py` is also preview-only by default. Before `--apply --key-verified`, prove a separate, pinned-host dedicated-key login while retaining an administrator connection. The script validates effective key-only SSH policy and preserves a configuration backup; it does not create a key or change the local account password.

## Offline checks

Run `python3 -m unittest discover -s ops/legacy_tv -p 'test_*.py'`. Fixtures use temporary files, fake processes and clocks. They do not connect to a Pi, read real credentials, install jobs, mount real partitions or reboot anything. No state, host records, deployment manifests, personal plists, backups or keys are included in this directory.
