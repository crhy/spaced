#!/bin/bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
OUTPUT="${LOCAL_PACKAGE_OUTPUT:-$ROOT/build/local-packages}"
VERSION="$(cat "$ROOT/VERSION")"
# Use the package revision date, so later documentation/test commits cannot
# change the bytes of an already-published native package.
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-$(git -C "$ROOT" log -1 --format=%ct -- packages/spaced-meta/DEBIAN/control packages/spaced-mate-default-settings/DEBIAN/control packages/spaced-themes/DEBIAN/control packages/spaced-nm-focus/DEBIAN/control)}
# spaced-wallpapers keeps its version across OS revisions, so its bytes must
# depend only on its own revision; otherwise an unchanged version would get
# new bytes and build-apt-repo.sh would refuse to republish it.
WALLPAPERS_SOURCE_DATE_EPOCH=${WALLPAPERS_SOURCE_DATE_EPOCH:-$(git -C "$ROOT" log -1 --format=%ct -- packages/spaced-wallpapers/DEBIAN/control)}
# spaced-themer carries the upstream app version (1.7.0), which is independent
# of the OS release like spaced-wallpapers, so its bytes must depend only on
# its own control file; fall back to the shared epoch until it has a first
# commit.
THEMER_SOURCE_DATE_EPOCH=${THEMER_SOURCE_DATE_EPOCH:-$(git -C "$ROOT" log -1 --format=%ct -- packages/spaced-themer/DEBIAN/control)}
: "${THEMER_SOURCE_DATE_EPOCH:=$SOURCE_DATE_EPOCH}"

mkdir -p "$OUTPUT"

# Per-package overlay path lists. Each list must be disjoint: dpkg refuses to
# overwrite a file owned by another package, so no path may appear twice.
# The Spaced-* theme glob is handled separately in stage_themes and belongs
# to spaced-themes.
WALLPAPER_PATHS=(
    usr/share/backgrounds/spaced
    usr/share/mate-background-properties/spaced-linux.xml
)
THEME_PATHS=(
    boot/grub/themes/spaced
    usr/share/icons
    usr/share/spaced-themes
)
SETTINGS_PATHS=(
    etc/X11/Xsession.d/05spaced-reset-session-env
    etc/X11/Xsession.d/10spaced-xdg-runtime
    etc/X11/Xsession.d/12spaced-compiz-imgjpeg
    etc/X11/Xsession.d/24spaced-user-bin
    etc/X11/Xsession.d/25spaced-flatpak-exports
    etc/X11/Xsession.d/26spaced-portal-db-repair
    etc/X11/Xsession.d/28spaced-audacious-pipewire-fallback
    etc/X11/Xsession.d/35spaced-gpu-roles
    etc/X11/Xsession.d/40spaced-application-theming
    etc/X11/Xsession.d/80spaced-portal-guard
    etc/X11/xorg.conf.d/20-spaced-amdgpu.conf
    etc/apt/apt.conf.d
    etc/apt/preferences.d
    etc/apt/sources.list.d/spaced-apt.list
    etc/bazaar
    etc/cron.daily/spaced-peer-cache
    etc/init.d/spaced-peers
    etc/cron.daily/spaced-prune-crashes
    etc/cron.daily/spaced-update-check
    etc/default/spaced-first-boot-snapshot
    etc/dpkg/dpkg.cfg.d/spaced-firmware
    etc/fastfetch
    etc/init.d/spaced-boot-good
    etc/init.d/spaced-first-boot-snapshot
    etc/init.d/spaced-gpu-guard
    etc/init.d/spaced-ssh-hostkeys
    etc/init.d/spaced-testpage-live
    etc/init.d/spaced-wsdd
    # Issue #495: the ipp-usb package ships only a systemd unit and a udev
    # rule that triggers it, so the sysvinit image starts the IPP-over-USB
    # daemon through this script (standalone mode scans the USB ports).
    etc/init.d/ipp-usb
    # Issue #495: cups-browsed's memory growth under discovery churn is glibc
    # per-thread arena retention; this wrapper exports MALLOC_ARENA_MAX=1 and
    # then execs Debian's init script (diverted to cups-browsed.init.distrib).
    etc/init.d/cups-browsed
    # a09 F9: zram-tools ships only a systemd unit; this wrapper starts the
    # compressed swap for small machines on this sysvinit image.
    etc/init.d/zramswap
    etc/kernel/postinst.d/zz-spaced-boot-once
    etc/lightdm/lightdm.conf.d/60-spaced-installed.conf
    etc/lightdm/lightdm-gtk-greeter.conf.d/60-spaced-installed.conf
    etc/NetworkManager/dispatcher.d/90-spaced-samba-ready
    etc/profile.d/spaced-application-theming.sh
    etc/profile.d/spaced-flatpak-exports.sh
    etc/profile.d/spaced-user-bin.sh
    etc/profile.d/spaced-xdg-runtime.sh
    etc/profile.d/spaced-xdg-user-dirs.sh
    etc/security/limits.d/60-spaced-coredump.conf
    etc/skel
    etc/sysctl.d/60-spaced-coredump.conf
    etc/sysctl.d/70-spaced-memory.conf
    etc/sysctl.d/70-spaced-watchers.conf
    etc/brave/policies/managed/spaced-extensions.json
    # Defaults the user may change (issue #579). Brave accepts this only for the
    # policies marked can_be_recommended; its own (wallet, Talk ...) are not.
    etc/brave/policies/recommended/spaced-defaults.json
    etc/xdg/autostart/spaced-audio-restore.desktop
    etc/xdg/autostart/spaced-boot-fallback-notice.desktop
    etc/udev/rules.d/72-spaced-ipp-usb.rules
    etc/udev/rules.d/85-hwclock.rules
    etc/udev/rules.d/85-spaced-power.rules
    etc/xdg/autostart/spaced-desktop-icon-repair-before-caja.desktop
    etc/xdg/autostart/spaced-desktop-icon-repair.desktop
    etc/xdg/autostart/spaced-display-repair.desktop
    etc/xdg/autostart/spaced-update-notify.desktop
    etc/xdg/autostart/spaced-enable-flatpak-remotes.desktop
    etc/xdg/autostart/spaced-flatpak-share.desktop
    etc/xdg/autostart/spaced-flatpak-nvidia.desktop
    etc/xdg/autostart/spaced-first-login-repair.desktop
    etc/xdg/autostart/spaced-flatpak-desktop-entries.desktop
    etc/xdg/autostart/spaced-frame-scale-watch.desktop
    etc/xdg/autostart/spaced-gpu-trial.desktop
    etc/xdg/autostart/spaced-hidpi-scaling.desktop
    etc/xdg/autostart/spaced-nvidia-postboot.desktop
    etc/xdg/autostart/spaced-gpu-trial.desktop
    etc/xdg/autostart/spaced-panel-applet-repair.desktop
    etc/xdg/autostart/spaced-theme-monitor.desktop
    etc/xdg/autostart/spaced-window-decorator.desktop
    etc/xdg/QtProject/qtquickcontrols2.conf
    usr/lib/spaced-linux
    usr/local/bin
    usr/local/sbin
    usr/local/share/applications/mate-about.desktop
    usr/local/share/dbus-1/services/org.gtk.vfs.AfcVolumeMonitor.service
    usr/local/share/dbus-1/services/org.mate.panel.applet.NotificationAreaAppletFactory.service
    usr/local/share/applications/mate-system-info.desktop
    usr/local/share/applications/mate-user-admin.desktop
    usr/local/share/applications/mate-window-properties.desktop
    usr/local/share/applications/spaced-help.desktop
    usr/local/share/applications/steam.desktop
    usr/share/applications/mimeapps.list
    usr/share/applications/spaced-battery-settings.desktop
    usr/share/applications/spaced-gpu-driver-manager.desktop
    usr/share/applications/spaced-sound-manager.desktop
    usr/local/share/applications/mate-volume-control.desktop
    usr/share/applications/spaced-sharing-password.desktop
    usr/share/applications/spaced-update.desktop
    usr/share/applications/spaced-wine-run.desktop
    usr/share/applications/spaced-window-manager.desktop
    usr/share/caja-python/extensions/spaced-change-theme.py
    usr/share/caja-python/extensions/spaced-set-wallpaper.py
    usr/share/caja-python/extensions/spaced-open-terminal.py
    usr/share/caja-python/extensions/spaced-desktop-icon-repair.py
    usr/share/fastfetch/logos/spaced-linux.txt
    usr/share/flatpak/remotes.d/flathub.flatpakrepo
    usr/share/glib-2.0/schemas/90_spaced-linux.gschema.override
    usr/share/glib-2.0/schemas/org.gnome.metacity.gschema.xml
    usr/share/keyrings/spaced-archive-keyring.gpg
    usr/share/mate-panel/layouts
    usr/share/pixmaps
    usr/share/spaced-linux
    usr/share/spaced-gpu-manager
    usr/share/spaced-sound-manager
    # Issue #480: the Sound Manager test sound, played by paplay on a click.
    usr/share/sounds/spaced
    usr/share/spaced-xsessions
    usr/share/polkit-1/actions/com.spacedlinux.battery.policy
    usr/share/polkit-1/actions/com.spacedlinux.nvidia.policy
    usr/share/polkit-1/actions/com.spacedlinux.gpu.policy
    usr/share/polkit-1/actions/com.spacedlinux.sharing.policy
    usr/share/polkit-1/actions/com.spacedlinux.update.policy
    # Issue #440: a path here owned by a Debian package, not by Spaced.
    # spaced-mate-default-settings' DEBIAN/preinst dpkg-diverts the Debian
    # file to statereason.py.distrib so dpkg accepts the install and future
    # system-config-printer-common upgrades land on the .distrib name;
    # DEBIAN/postrm removes the diversion again on removal.
    usr/share/system-config-printer/statereason.py
    # Issue #495: the same mechanism for the printer-dialog module: its thin
    # override starts /usr/lib/spaced-linux/spaced-print-stall when the
    # "Print Test Page" button is pressed, so a stalled dnssd:// job is
    # reported and a working fallback offered rather than silently left.
    usr/share/system-config-printer/printerproperties.py
    # Issue #441: the Spaced test page replaces cups-filters' file at the
    # same path; DEBIAN/preinst dpkg-diverts the Debian copy to
    # default-testpage.pdf.distrib, DEBIAN/postrm removes the diversion.
    usr/share/cups/data/default-testpage.pdf
    # Issue #495: the Spaced test-print banner, a Template reference
    # with no Show line, replaces cups-filters' file at the same path;
    # DEBIAN/preinst dpkg-diverts the Debian copy to testprint.distrib,
    # DEBIAN/postrm removes the diversion.
    usr/share/cups/data/testprint
    usr/share/spaced-linux/print-test
    # 12.26: a wrapper over Devuan's network-manager init script that waits
    # for the system bus to free NetworkManager's name before starting it;
    # DEBIAN/preinst diverts the Devuan script to
    # /usr/lib/spaced-linux/network-manager.init.distrib, DEBIAN/postrm undoes it.
    etc/init.d/network-manager
)

build() {
    local pkg="$1" dir="${2:-$ROOT/packages/$1}"
    local control="$dir/DEBIAN/control"
    # Use the version from debrelease/VERSION unless the control file pins one.
    local ver="$VERSION"
    if grep -q '^Version:' "$control"; then
        ver="$(awk -F': ' '/^Version:/{print $2; exit}' "$control")"
    fi
    local arch
    arch="$(awk -F': ' '/^Architecture:/{print $2; exit}' "$control")"
    local out="$OUTPUT/${pkg}_${ver}_${arch}.deb"
    # prepare copies every .deb in this directory into live-build. Remove only
    # stale versions of the package being rebuilt so an old release cannot be
    # staged beside the current one after an incremental build.
    find "$OUTPUT" -maxdepth 1 -type f -name "${pkg}_*_${arch}.deb" \
        ! -name "${pkg}_${ver}_${arch}.deb" -delete
    rm -f "$out"
    # dpkg-deb only clamps timestamps newer than SOURCE_DATE_EPOCH, so older
    # checkout times would otherwise leak into the archive and a rebuild from
    # another checkout would change the bytes of an unchanged version.
    find "$dir" -exec touch --no-dereference --date="@$SOURCE_DATE_EPOCH" {} +
    dpkg-deb --root-owner-group --build "$dir" "$out"
    dpkg-deb --info "$out" | sed -n '1,12p'
    echo "    -> $out"
}

# Shared staging helpers so the three desktop packages keep the same
# permissions, reproducibility, and live-only exclusion behaviour.
new_stage() {
    local pkg="$1"
    local stage
    stage=$(mktemp -d)
    cp -a "$ROOT/packages/$pkg/." "$stage/"
    printf '%s' "$stage"
}

copy_overlay_paths() {
    local stage="$1"
    shift
    local path
    for path in "$@"; do
        (cd "$ROOT/overlays" && cp -a --parents "$path" "$stage")
    done
}

# Repository placeholders keep the empty skel directories in git; they must
# never be installed into a home directory. The settings package stages
# etc/skel, and `make lb-config` also copies overlays/ 1:1 into the live-build
# rootfs, whose /etc/skel feeds the live user's home (01-configure.chroot).
prune_skel_placeholders() {
    local skel
    for skel in "$1/etc/skel" \
        "${SPACED_IMAGE_ROOT:-$ROOT/build/live-build/config/includes.chroot}/etc/skel"; do
        if [[ -d $skel ]]; then
            find "$skel" -name .gitkeep -delete
        fi
    done
}

fix_perms() {
    local stage="$1"
    # Do not let a developer checkout's umask leak group-writable modes into
    # an installed system.
    find "$stage" -type d -exec chmod 0755 {} +
    find "$stage" -type f -perm /111 -exec chmod 0755 {} +
    find "$stage" -type f ! -perm /111 -exec chmod 0644 {} +
}

# Brisk asks the active icon theme for start-here-symbolic. Put the exact
# issue-provided raster mark directly in each selectable theme so its
# compiled cache cannot fall through to an old Papirus or Adwaita icon.
inject_brisk_icons() {
    local stage="$1"
    local icon_theme menu_theme
    for icon_theme in "$stage"/usr/share/icons/Spaced-Icons-*; do
        [ -d "$icon_theme" ] || continue
        case $(sed -n 's/^Inherits=\(.*,\)\{0,1\}\(Spaced-Menu-On-[^,]*\).*/\2/p' "$icon_theme/index.theme") in
            Spaced-Menu-On-Dark) menu_theme=Spaced-Menu-On-Dark ;;
            Spaced-Menu-On-Light) menu_theme=Spaced-Menu-On-Light ;;
            *) echo "Cannot determine Brisk icon surface for $icon_theme" >&2; exit 1 ;;
        esac
        if ! grep -q '^\[48x48/places\]$' "$icon_theme/index.theme"; then
        sed -i 's|^Directories=|Directories=48x48/places,|' "$icon_theme/index.theme"
        cat >> "$icon_theme/index.theme" <<'ICON_DIRECTORY'

[48x48/places]
Size=48
Context=Places
Type=Fixed
ICON_DIRECTORY
        fi
        install -d "$icon_theme/48x48/places"
        install -m 0644 \
            "$stage/usr/share/icons/$menu_theme/48x48/places/start-here.png" \
            "$stage/usr/share/icons/$menu_theme/48x48/places/start-here-symbolic.png" \
            "$icon_theme/48x48/places/"
    done
}

stage_wallpapers() {
    local stage
    stage=$(new_stage spaced-wallpapers)
    copy_overlay_paths "$stage" "${WALLPAPER_PATHS[@]}"
    fix_perms "$stage"
    SOURCE_DATE_EPOCH=$WALLPAPERS_SOURCE_DATE_EPOCH build spaced-wallpapers "$stage"
    rm -rf -- "$stage"
}

stage_themes() {
    local stage path link
    stage=$(new_stage spaced-themes)
    copy_overlay_paths "$stage" "${THEME_PATHS[@]}"

    # This entrypoint is removed by Calamares. An update must not put the
    # live installer back on an installed system.
    rm -f "$stage/usr/share/spaced-themes/cairo-dock/launchers/04-install.desktop"

    for path in "$ROOT"/overlays/usr/share/themes/Spaced-*; do
        (cd "$ROOT/overlays" && cp -a --parents "${path#"$ROOT/overlays/"}" "$stage")
        # Flatpak gives its apps every theme it finds here: a link, no copy.
        link="$stage/var/lib/flatpak/extension/org.gtk.Gtk3theme.${path##*/}/x86_64/3.22"
        mkdir -p "${link%/*}"
        ln -s "/usr/share/themes/${path##*/}/gtk-3.0" "$link"
    done

    inject_brisk_icons "$stage"

    fix_perms "$stage"
    build spaced-themes "$stage"
    rm -rf -- "$stage"
}

stage_desktop_defaults() {
    local stage
    stage=$(new_stage spaced-mate-default-settings)

    # Only Spaced-owned paths belong in the update package. Package-owned
    # LightDM, MATE Media, GRUB, and Calamares files remain image-build policy
    # and are migrated narrowly from postinst where necessary.
    copy_overlay_paths "$stage" "${SETTINGS_PATHS[@]}"
    prune_skel_placeholders "$stage"

    # These entrypoints are removed by Calamares. An update must not put the
    # live installer back on an installed system or in a new user's Desktop.
    rm -f "$stage/usr/local/bin/install-spaced-linux" \
        "$stage/usr/local/bin/spaced-live-session" \
        "$stage/etc/skel/Desktop/install-spaced-linux.desktop"

    # The signed first-party Flatpak descriptor is fetched and verified before
    # packaging. Keeping it in the settings package lets installed systems get
    # the same stable remote definition through normal APT updates.
    local external_stage=${SPACED_EXTERNAL_STAGE_DIR:-$ROOT/build/external-artifacts}
    local github_remote="$external_stage/spaced-github.flatpakrepo"
    if [[ ! -f $github_remote ]]; then
        echo "Missing verified spaced-github descriptor; run stage-external-artifacts.sh first" >&2
        exit 1
    fi
    install -Dm0644 "$github_remote" \
        "$stage/usr/share/flatpak/remotes.d/spaced-github.flatpakrepo"

    fix_perms "$stage"

    # Files in /etc belong to the administrator: declare all of them, so dpkg
    # keeps an edited one (issue #526). Not the templates for new home folders,
    # and not what must never be missing or outdated: dpkg puts a conffile in
    # place only when it configures the package, so start scripts, the kernel hook,
    # the APT guard and the pins against another init system stay ordinary files.
    # The patched-package pin (issue #601) is the exception: it arrives with an
    # update and an administrator's edit of it must survive that update, so it
    # is declared as a conffile while the init-system pins stay ordinary files.
    (cd "$stage" && find etc -type f ! -path 'etc/skel/*' \
        ! -path 'etc/init.d/*' ! -path 'etc/kernel/*' \
        ! -path 'etc/apt/apt.conf.d/*' \
        ! -path 'etc/apt/preferences.d/spaced-init' \
        ! -path 'etc/apt/preferences.d/spaced-xorg-abi' \
        -printf '/%p\n' | LC_ALL=C sort) > "$stage/DEBIAN/conffiles"

    build spaced-mate-default-settings "$stage"
    rm -rf -- "$stage"
}

# The module is compiled by `make marco` in the isolated Ceres chroot, so a
# rebuild of the same version reuses the same bytes (issue #234).
stage_nm_focus() {
    local stage module=${SPACED_NM_FOCUS_MODULE:-$ROOT/build/nm-focus/libspaced-nm-focus.so}
    [[ -f $module ]] || { echo "Missing nm-applet focus module: $module. Run make marco first." >&2; exit 1; }
    stage=$(new_stage spaced-nm-focus)
    install -Dm0644 "$module" "$stage/usr/lib/x86_64-linux-gnu/gtk-3.0/modules/libspaced-nm-focus.so"
    fix_perms "$stage"
    build spaced-nm-focus "$stage"
    rm -rf -- "$stage"
}

# wsdd2 is compiled by `make marco` in the isolated Ceres chroot from the
# pinned Devuan source plus patches/wsdd2 (#650).
stage_wsdd2() {
    local stage dir=${SPACED_WSDD2_DIR:-$ROOT/build/wsdd2}
    [[ -x $dir/wsdd2 ]] || { echo "Missing wsdd2: $dir/wsdd2. Run make marco first." >&2; exit 1; }
    stage=$(new_stage spaced-wsdd2)
    install -Dm0755 "$dir/wsdd2" "$stage/usr/lib/spaced-linux/wsdd2"
    install -Dm0644 "$dir/LICENSE" "$stage/usr/share/doc/spaced-wsdd2/LICENSE.wsdd2"
    fix_perms "$stage"
    build spaced-wsdd2 "$stage"
    rm -rf -- "$stage"
}

# The spacedthemer component (per-workspace wallpaper and Conky theming) is
# vendored under packages/spaced-themer and is self-contained, so there are no
# overlay paths to stage. It installs but stays OFF by default: the package
# writes no autostart entry, which "spaced-themer enable" creates on demand.
stage_spaced_themer() {
    local stage
    stage=$(new_stage spaced-themer)
    fix_perms "$stage"
    SOURCE_DATE_EPOCH=$THEMER_SOURCE_DATE_EPOCH build spaced-themer "$stage"
    rm -rf -- "$stage"
}

stage_meta() {
    local stage
    stage=$(mktemp -d)
    cp -a "$ROOT/packages/spaced-meta/." "$stage/"
    # The same runtime package groups feed both the ISO and upgrades. A new
    # driver, firmware, desktop tool or kernel must not be fresh-install-only.
    python3 - "$ROOT" "$stage/DEBIAN/control" <<'PY'
import re
import sys
from pathlib import Path
import yaml

root, control = map(Path, sys.argv[1:])
groups = yaml.safe_load((root / 'config/packages.yaml').read_text())
runtime = {package for group, packages in groups.items()
           if group not in {'installer', 'live', 'rescue'} for package in packages}
runtime.update({'linux-image-amd64', 'linux-headers-amd64', 'sysvinit-core',
                'devuan-keyring', 'mate-session-manager'})
# Apps a user may want to replace are only recommended: removing one must not take
# spaced-meta with it (issue #525). APT installs a recommendation that is new in
# a release once, and never brings back one that the user has removed.
replaceable = {'eom', 'pluma', 'engrampa', 'unrar-free', 'atril', 'mate-calc', 'mozo', 'blueman', 'yelp',
               'mate-user-guide', 'mate-user-admin', 'mintstick', 'gdebi', 'gdebi-core', 'gigolo', 'btop', 'nvtop',
               'fastfetch', 'amdgpu-top', 'hplip', 'system-config-printer', 'cairo-dock-core'}
unknown = replaceable - runtime
assert not unknown, f'not in config/packages.yaml: {sorted(unknown)}'
runtime -= replaceable
text = control.read_text()
original = re.search(r'^Depends: (.+)$', text, re.M).group(1)
existing = {item.strip().split()[0] for item in original.split(',')}
depends = original + ', ' + ', '.join(sorted(runtime - existing))
text = re.sub(r'^Depends: .+$', 'Depends: ' + depends, text, flags=re.M)
text, found = re.subn(r'^(Recommends: .+)$',
                      r'\1, ' + ', '.join(sorted(replaceable - existing)), text, flags=re.M)
assert found == 1, 'spaced-meta has no Recommends field'
control.write_text(text)
PY
    build spaced-meta "$stage"
    rm -rf -- "$stage"
}

stage_wallpapers
stage_themes
stage_desktop_defaults
stage_nm_focus
stage_wsdd2
stage_spaced_themer
stage_meta
"$ROOT/scripts/iso/stage-amdgpu-top.sh"
"$ROOT/scripts/iso/stage-marco.sh"
"$ROOT/scripts/iso/stage-compiz.sh"
"$ROOT/scripts/iso/stage-compiz-plugins-main.sh"
"$ROOT/scripts/iso/stage-xorg-server.sh"
"$ROOT/scripts/iso/stage-caja.sh"
"$ROOT/scripts/iso/stage-elogind.sh"
"$ROOT/scripts/iso/stage-brisk-menu.sh"
"$ROOT/scripts/iso/stage-mate-control-center.sh"
"$ROOT/scripts/iso/stage-mate-panel.sh"
"$ROOT/scripts/iso/stage-glycin.sh"
"$ROOT/scripts/iso/stage-libmatekbd.sh"
"$ROOT/scripts/iso/stage-mate-media.sh"
"$ROOT/scripts/iso/stage-mate-user-admin.sh"
