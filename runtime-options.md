# What this Pi can run from the couch

**Best next build: a full-screen Living Room Lab inside the working Recalbox setup, using the Buffalo controller throughout.** Start with native 2D scenes and prepared video/audio, then prove opening an activity and returning to the arcade. A different OS is optional for these projects.

## Confirmed on your hardware

Read-only inspection on December 22, 2026 found a Raspberry Pi 3 Model B Rev 1.2 running **Recalbox 17.12.02**. A game was running during inspection; nothing was rebooted, mounted, installed, or switched.

Your SD card already contains **two operating systems**:

| Installation | SD partitions | Verification |
| --- | --- | --- |
| Recalbox, currently active | p8 boot, p9 root, p10 shared games/data | Running version file and mounted partitions |
| Raspbian full desktop from 2017 | p6 boot, p7 root | NOOBS installation record plus p7 OS files: Raspbian GNU/Linux 9 Stretch, Debian version 9.1 |

NOOBS currently defaults to Recalbox on partition 8. The dormant Raspbian's ability to boot, connect remotely, accept the controller, or return to Recalbox has **not been tested**. Its existence does not establish a usable controller-only desktop.

The active Recalbox installation has **Python 2.7, pygame, SDL 1.2/SDL2, Kodi, OMXPlayer, FFmpeg 3.2, Node, and an old Moonlight client**. No browser executable was found in the standard executable directories. A web prototype viewed on the Mac therefore still needs a Pi runtime or a native adaptation.

The Buffalo presents two directional axes and eight buttons. Kodi already has a user keymap matching its exact device name, including navigation, select, back, playback, and stop. This is encouraging configuration evidence; Kodi controller navigation has not been exercised in this inspection.

## Projects suited to the existing installation

| Experience | What the Pi does | What the Mac or cloud can prepare |
| --- | --- | --- |
| Adventure Door / family game show | Large picture choices, sounds, saved progress, pass-the-controller rounds | Stories, questions, narration, artwork |
| Living Ocean / light garden | Modest animated 2D world with controller interactions | Sprites, backgrounds, music |
| Impossible Museum / family time machine | Select exhibits or memories; show images and play short clips | Rendered object views, captions, H.264 video |
| Local movie and music shelf | Controller navigation and local playback | Organize approved files and artwork |

These are build options, not installed features. A consistent control contract should be tested across every screen: D-pad moves, B selects, A returns, Start opens the activity Hub, and a deliberate exit returns to the arcade. Avoid text entry, desktop dialogs, and login screens during family use. Cached stories and media can work without the Mac running.

## If you want other operating systems

**A fresh separate SD card** is the clearest way to experiment with a current general-purpose OS while preserving this working arcade card. Physical card swapping is not controller-driven. A desktop still needs a dedicated launcher and tested controller mappings to meet your requirement.

**PINN is the strongest multiboot candidate to investigate.** Its official documentation supports programmable USB gamepads and mappings for the boot-selection window. We would need to map this Buffalo specifically and verify boot selection, dialogs, recovery, and the return path. Installing PINN normally formats its target card, so a new card is the sensible test location; do not replace the existing NOOBS installation casually. [PINN controller mappings](https://github.com/procount/pinn/blob/master/joy_keys.md), [installation and multiboot behavior](https://github.com/procount/pinn/blob/master/README_PINN.md).

**Berryboot is a weaker fit for this controller requirement.** Its official guide documents keyboard, mouse, and HDMI-CEC TV-remote operation; it does not establish Buffalo gamepad navigation. Its listed Pi 3/4 download is dated July 2021. [Berryboot guide](https://www.berryterminal.com/doku.php/berryboot).

The prepared modern Recalbox image has not been written to a device. USB boot is disabled on this Pi 3B according to the earlier OTP inspection; this plan does not change that setting.

## Using the Mac for heavier work

The easiest approach is **Mac prepares, Pi presents**: generate or render richer content on the Mac, transfer modest images/audio/H.264 clips, and keep controller input local to the Pi. This avoids depending on a modern browser or streaming service on the 2017 system.

Moonlight can stream applications from a host using Sunshine, but the installed 2017 client has not been tested against a current host. More importantly, Sunshine's current published compatibility table marks macOS gamepad emulation unsupported. Do not count on plug-and-play Buffalo-to-Pi-to-Mac game control. Streaming is a separate experiment after establishing compatible client, host, audio, and input paths. [Moonlight Embedded](https://github.com/moonlight-stream/moonlight-embedded), [Sunshine compatibility](https://docs.lizardbyte.dev/projects/sunshine/latest/).
