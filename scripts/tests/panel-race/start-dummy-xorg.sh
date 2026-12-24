#!/bin/bash
# Private rootless Xorg :97 on the dummy driver. /dev/dri and udev are hidden,
# so it can never open, probe or take a real GPU or seat device.
D=$(cd "$(dirname "$0")" && pwd); M=${DUMMY_MODULES:?set DUMMY_MODULES to a dir with drivers/dummy_drv.so}
N=${1:-97}
exec bwrap --die-with-parent --dev-bind / / --tmpfs /dev/dri --tmpfs /run/udev --setenv LIBSEAT_BACKEND noop -- \
  /usr/lib/xorg/Xorg ":$N" -config "$D/dummy-xorg.conf" -modulepath "/usr/lib/xorg/modules,$M" \
  -noreset -nolisten tcp -logfile "${LOGDIR:-/tmp}/x$N.log" -novtswitch -sharevts -keeptty
