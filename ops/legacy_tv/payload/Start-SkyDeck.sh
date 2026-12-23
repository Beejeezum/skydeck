#!/bin/sh
# Selects only the next warm boot; NOOBS defaults stay untouched.
set -eu
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
test "$(cat /recalbox/recalbox.version)" = '17.12.02' || exit 1
test -w /sys/module/bcm2709/parameters/reboot_part || exit 1
python /recalbox/share/system/skydeck-preview/check_no_game.py
sync
printf '6\n' > /sys/module/bcm2709/parameters/reboot_part
/sbin/reboot
