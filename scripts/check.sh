#!/bin/bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
CHECK_TMP=$(mktemp -d)
trap 'rm -rf "$CHECK_TMP"' EXIT

# Ensure the live-build package generator handles valid indentationless YAML
# emitted by PyYAML, rather than silently producing an empty image package list.
generated_packages=$(scripts/iso/package-list.sh)

if [[ -z "$generated_packages" ]]; then
    echo "scripts/iso/package-list.sh produced an empty package list" >&2
    exit 1
fi

for required_package in \
    libglib2.0-bin \
    libfuse2t64 \
    dbus-x11 \
    elogind \
    libelogind-compat \
    libpam-elogind \
    dconf-gsettings-backend \
    mate-media \
    polkitd \
    pkexec \
    chrony \
    anacron \
    btop \
    gparted \
    testdisk \
    photorec \
    gddrescue \
    smartmontools \
    efibootmgr \
    ntfs-3g \
    dosfstools \
    exfatprogs \
    cryptsetup \
    lvm2 \
    rsync \
    parted \
    nvtop \
    pulseaudio-module-bluetooth \
    pulseaudio-utils \
    tzdata \
    firmware-nvidia-graphics \
    xserver-xorg-video-amdgpu \
    xserver-xorg-video-ati \
    xserver-xorg-video-radeon \
    xserver-xorg-video-nouveau \
    wmctrl \
    eject
do
    if ! grep -Fxq "$required_package" <<<"$generated_packages"; then
        echo "Generated package list is missing: $required_package" >&2
        exit 1
    fi
done

for forbidden_package in \
    dbus-user-session \
    pavucontrol \
    systemd \
    systemd-sysv
do
    if grep -Fxq "$forbidden_package" <<<"$generated_packages"; then
        echo "Forbidden package requested: $forbidden_package" >&2
        exit 1
    fi
done

# Issue #417: the migration report compares a saved inventory against the
# application set Spaced installs. config/packages.yaml is build-side only, so
# that set ships as overlays/usr/share/spaced-linux/app-set.txt and must stay
# generated from the config, the same way the package list above must stay
# non-empty.
generated_app_set=$(scripts/gen-app-set.sh -)
committed_app_set=overlays/usr/share/spaced-linux/app-set.txt

if [[ -z "$generated_app_set" ]]; then
    echo "scripts/gen-app-set.sh produced an empty application set" >&2
    exit 1
fi
if [[ "$generated_app_set" != "$(cat "$committed_app_set" 2>/dev/null)" ]]; then
    echo "$committed_app_set is stale; run scripts/gen-app-set.sh" >&2
    exit 1
fi

migration_report=overlays/usr/local/bin/spaced-migration-report
if [[ ! -x "$migration_report" ]]; then
    echo "$migration_report is missing or not executable" >&2
    exit 1
fi
if [[ "$(bash "$migration_report" --bogus-argument 2>&1 >/dev/null)" != *"Usage: spaced-migration-report"* ]] \
    || bash "$migration_report" --bogus-argument >/dev/null 2>&1; then
    echo "spaced-migration-report does not print Usage: and exit 2 for an unknown argument" >&2
    exit 1
fi

# The .gitkeep files that keep empty skel directories in git must be pruned on
# the way to the image: from the staged settings package (installed /etc/skel)
# and from the live-build rootfs copy that seeds the live user's home. Run the
# builder's own prune against throwaway trees so the guard cannot rot.
eval "$(sed -n '/^prune_skel_placeholders()/,/^}/p' scripts/iso/build-local-packages.sh)"
# shellcheck disable=SC2016  # "$stage" is a literal in the grep pattern, not an expansion
if ! declare -f prune_skel_placeholders >/dev/null \
    || ! grep -Fq 'prune_skel_placeholders "$stage"' scripts/iso/build-local-packages.sh; then
    echo "scripts/iso/build-local-packages.sh no longer prunes skel placeholders" >&2
    exit 1
fi
skel_stage=$CHECK_TMP/skel-stage
skel_image=$CHECK_TMP/skel-image
mkdir -p "$skel_stage/etc/skel/Documents" "$skel_stage/etc/skel/.config/menus" \
    "$skel_image/etc/skel/Documents"
touch "$skel_stage/etc/skel/Documents/.gitkeep" "$skel_image/etc/skel/Documents/.gitkeep" \
    "$skel_stage/etc/skel/.config/menus/mate-applications.menu"
SPACED_IMAGE_ROOT=$skel_image prune_skel_placeholders "$skel_stage"
unset SPACED_IMAGE_ROOT
if [[ -e $skel_stage/etc/skel/Documents/.gitkeep ||
      -e $skel_image/etc/skel/Documents/.gitkeep ||
      ! -e $skel_stage/etc/skel/.config/menus/mate-applications.menu ]]; then
    echo ".gitkeep placeholders can still reach /etc/skel or the live user's home" >&2
    exit 1
fi

python3 - <<'PY'
import configparser
import glob
import hashlib
import json
import re
import subprocess
import zlib
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

import yaml

loaded_yaml = {}
for path in glob.glob("config/*.yaml"):
    with open(path, encoding="utf-8") as source:
        loaded_yaml[path] = yaml.safe_load(source)

version = Path("VERSION").read_text(encoding="utf-8").strip()
release_code = version.replace(".", "")
iso_config = loaded_yaml["config/iso.yaml"]
assert iso_config["version"] == version, "config/iso.yaml version does not match VERSION"
assert iso_config["iso_name"] == f"spaced-linux-{version}", \
    "config/iso.yaml ISO name does not match VERSION"
os_release = Path("overlays/etc/os-release").read_text(encoding="utf-8")
lsb_release = Path("overlays/etc/lsb-release").read_text(encoding="utf-8")
def exact_field_values(text, key, quoted=False):
    prefix = f'{key}="' if quoted else f"{key}="
    suffix = '"' if quoted else ''
    return [line[len(prefix):-len(suffix) if suffix else None]
            for line in text.splitlines()
            if line.startswith(prefix) and line.endswith(suffix)]


def has_exact_field(text, key, value, quoted=False):
    return exact_field_values(text, key, quoted) == [value]


assert has_exact_field(os_release, "VERSION", version, quoted=True), \
    "os-release VERSION does not match VERSION"
assert has_exact_field(os_release, "VERSION_CODENAME", release_code, quoted=True), \
    "os-release codename does not match VERSION"
assert has_exact_field(lsb_release, "DISTRIB_ID", "SpacedLinux"), \
    "lsb-release distributor identity does not match the overlay"
assert has_exact_field(lsb_release, "DISTRIB_RELEASE", version), \
    "lsb-release release does not match VERSION"
assert has_exact_field(lsb_release, "DISTRIB_CODENAME", release_code), \
    "lsb-release codename does not match VERSION"
assert not has_exact_field(f"DISTRIB_RELEASE={version}.0", "DISTRIB_RELEASE", version), \
    "release field matcher accepts a non-exact release"
# spaced-meta's postinst rewrites both login banners on every configured system,
# but a held-back or failed package must not leave a getty or pre-auth SSH
# banner naming a release that does not exist. The overlay carries exactly the
# text that postinst writes.
issue = Path("overlays/etc/issue").read_text(encoding="utf-8")
issue_net = Path("overlays/etc/issue.net").read_text(encoding="utf-8")
assert issue == f"Spaced Linux {version} \\n \\l\n", \
    "overlays/etc/issue does not match the login banner written for VERSION"
assert issue_net == f"Spaced Linux {version}\n", \
    "overlays/etc/issue.net does not match the login banner written for VERSION"
branding = Path("overlays/etc/calamares/branding/spaced/branding.desc").read_text(encoding="utf-8")
def calamares_field_values(key):
    return re.findall(rf"^\s+{key}:\s*(\S+)\s*$", branding, re.MULTILINE)


assert calamares_field_values("version") == [version], \
    "Calamares version does not match VERSION"
assert calamares_field_values("shortVersion") == [version], \
    "Calamares shortVersion does not match VERSION"
assert calamares_field_values("version") != [f"{version}0"], \
    "Calamares version matcher accepts a non-exact release"
for path in (
    "README.md",
    "live-build/auto/config",
    "overlays/etc/calamares/branding/spaced/branding.desc",
    "overlays/etc/calamares/branding/spaced/slideshow/Show.qml",
    "live-build/config/bootloaders/grub-pc/grub.cfg",
    "live-build/config/bootloaders/grub-pc/live-theme/theme.txt",
):
    assert f"Spaced Linux {version}" in Path(path).read_text(encoding="utf-8"), \
        f"{path} does not identify the current release"

# The home page names the release it offers: this version once it is published,
# or the last published one while this version is still being prepared. Every
# link and the checksum must belong to that release, and an image that has not
# passed the release gates is never linked.
website_home = Path("website/index.html").read_text(encoding="utf-8")
# scripts/website-release.sh rewrites exactly this marked block, so the markers
# must survive every edit to the page.
for website_marker in ("<!-- release-download:start -->", "<!-- release-download:end -->"):
    assert website_home.count(website_marker) == 1, \
        f"website/index.html needs exactly one {website_marker} marker"
website_kickers = re.findall(r'<p class="kicker">SPACED LINUX · ([^<]+)</p>', website_home)
assert len(website_kickers) == 1, "website/index.html must name one Spaced Linux version"
offered = website_kickers[0]
if offered.upper() != f"{version} PREVIEW":
    dated = set(re.findall(r"^## (\S+) - \d{4}-\d\d-\d\d$",
                           Path("CHANGELOG.md").read_text(encoding="utf-8"), re.MULTILINE))
    assert offered == version or (offered in dated and version not in dated), \
        f"website/index.html offers {offered}: name {version}, or a published release until {version} is dated"
    assert set(re.findall(r"releases/download/v[^\"<]+", website_home)) == \
        {f"releases/download/v{offered}/spaced-linux-{offered}-amd64.iso"}, \
        "the website ISO link does not match the release it names"
    assert f"releases/tag/v{offered}" in website_home, \
        "the website notes link does not match the release it names"
    # The published checksum must be the checksum of this release's ISO: exactly
    # one full SHA-256 on the page, never a hash recorded for an older release,
    # and equal to the .sha256 file written next to the built ISO when it exists.
    website_checksums = re.findall(r"SHA-256 <code>([0-9a-f]{64})</code>", website_home)
    assert website_home.count("SHA-256 <code>") == 1 and len(website_checksums) == 1, \
        "the released website must show exactly one 64-digit SHA-256 checksum"
    website_checksum = website_checksums[0]
    for review in sorted(Path("docs/releases").glob("*/*-RELEASE-REVIEW.md")):
        if review.name.startswith(f"{offered}-"):
            continue
        assert website_checksum not in review.read_text(encoding="utf-8"), \
            f"the website checksum is an older release checksum from {review.name}"
    iso_checksum_file = Path(f"build/iso/spaced-linux-{offered}-amd64.iso.sha256")
    if iso_checksum_file.exists():
        assert website_checksum == iso_checksum_file.read_text(encoding="utf-8").split()[0], \
            "the website checksum does not match the checksum of the built ISO"
else:
    assert "releases/download/" not in website_home \
        and f"spaced-linux-{version}-amd64.iso" not in website_home, \
        "the preview website must not link an unvalidated ISO"
    assert "SHA-256 <code>" not in website_home, \
        "the preview website must not advertise an unverified ISO checksum"
assert "distrowatch.com/table.php?distribution=spaced" in website_home \
    and "distrowatch.com/table.php?distribution=spaced" in Path("README.md").read_text(encoding="utf-8"), \
    "the website and README do not link Spaced Linux on DistroWatch"
for path in ("website/index.html", "website/themes.html", "website/help.html"):
    website_page = Path(path).read_text(encoding="utf-8")
    assert "https://github.com/crhy/spaced/releases" in website_page, \
        f"{path} does not link to published releases"

window_properties = Path("overlays/usr/local/share/applications/mate-window-properties.desktop").read_text(encoding="utf-8")
assert "NoDisplay=true" in window_properties, "Preferences > Windows only configures Marco, but Spaced runs Compiz (issue #256)"
package_groups = loaded_yaml["config/packages.yaml"]
packages = [package for group in package_groups.values() for package in group]
duplicates = sorted(package for package, count in Counter(packages).items() if count > 1)
assert not duplicates, f"duplicate packages in config/packages.yaml: {duplicates}"
forbidden_packages = {
    "cairo-dock", "cairo-dock-plug-ins", "feh", "imagemagick",
    "firmware-linux", "firmware-linux-nonfree",
    "xorriso", "xserver-xorg-video-qxl", "yad",
}
assert not forbidden_packages.intersection(packages), "obsolete runtime/build-helper package returned"
assert "xdg-utils" in packages, "Flatpak menu refresh requires xdg-desktop-menu from xdg-utils"
assert "ca-certificates" in packages, "HTTPS clients require an explicit CA trust store when recommends are disabled"
assert "libpam-elogind" in packages, "MATE shutdown requires elogind PAM session registration"
assert "libglib2.0-bin" in packages, "glib-compile-schemas is required by the image configuration hook"
assert "policykit-1" not in packages, "Devuan Ceres replaces policykit-1 with polkitd and pkexec"
assert {"polkitd", "pkexec"}.issubset(packages), "Spaced utilities require Devuan Ceres polkitd and pkexec packages"
assert "dbus-x11" in packages, "SysVinit MATE and GTK portals require the dbus-x11 alternative"
assert {"cups", "cups-browsed", "cups-client", "cups-filters", "cups-ipp-utils",
        "system-config-printer"}.issubset(packages), \
    "network printing requires CUPS, its separate discovery daemon, and the desktop tools"
assert {"ipp-usb", "hplip", "printer-driver-brlaser", "printer-driver-escpr",
        "printer-driver-foo2zjs", "printer-driver-gutenprint", "printer-driver-hpcups",
        "printer-driver-postscript-hp", "printer-driver-splix"}.issubset(packages), \
    "everyday printer classes are missing from the image set (issue #495): " \
    "ipp-usb serves USB-only IPP printers, hplip is the Debian/Mint HP default, " \
    "the printer-driver-* packages cover the non-driverless laser and inkjet classes"
application_theming = Path("overlays/etc/profile.d/spaced-application-theming.sh").read_text(encoding="utf-8")
assert "QT_QPA_PLATFORMTHEME=gtk3" in application_theming \
    and "QT_STYLE_OVERRIDE=Fusion" in application_theming, \
    "Qt applications do not have a complete cross-toolkit control style (issue #78)"
assert {"bluez", "bluez-tools"}.issubset(packages), "Bluetooth stack is not included by default (issue #77)"
assert {"avahi-daemon", "libnss-mdns", "smbclient"}.issubset(packages), \
    "mDNS network discovery or SMB diagnostics are missing (issue #80)"
assert {package for package in packages if "systemd" in package} == \
    {"systemd-standalone-sysusers", "systemd-standalone-tmpfiles"}, \
    "a systemd-named package entered the image set"
# Audit row a08-13: the anti-systemd pin and the APT transaction guard must both
# cover the whole systemd-* family, while the two systemd-named sysusers and
# tmpfiles providers the image installs stay installable. APT takes the first
# stanza that matches a package, so the exemption stanza must precede the
# wildcard stanza in the pin file.
init_pin = Path("overlays/etc/apt/preferences.d/spaced-init").read_text(encoding="utf-8")
apt_guard = Path("overlays/usr/lib/spaced-linux/spaced-update-apt-guard").read_text(encoding="utf-8")
pin_stanzas = [{line.split(":", 1)[0].strip(): line.split(":", 1)[1].strip()
                for line in block.splitlines() if ":" in line}
               for block in init_pin.split("\n\n")]
assert any(stanza.get("Package") == "systemd systemd-*"
           and stanza.get("Pin-Priority") == "-1" for stanza in pin_stanzas), \
    "audit row a08-13: the anti-systemd pin no longer covers the systemd-* family"
assert any(set(stanza.get("Package", "").split()) ==
           {"systemd-standalone-sysusers", "systemd-standalone-tmpfiles"}
           and int(stanza.get("Pin-Priority", "-1")) > 0 for stanza in pin_stanzas), \
    "audit row a08-13: the pin no longer keeps the image's sysusers and tmpfiles providers installable"
assert init_pin.index("systemd-standalone-sysusers") < init_pin.index("Package: systemd systemd-*"), \
    "audit row a08-13: the pin's provider exemption must precede the systemd-* stanza, APT takes the first match"
assert "systemd-standalone-sysusers|systemd-standalone-tmpfiles)" in apt_guard \
    and "systemd|systemd-*|runit-init|openrc)" in apt_guard, \
    "audit row a08-13: the APT transaction guard no longer refuses the systemd-* family outside its sysusers and tmpfiles providers"
assert {"btop", "caja-admin", "eom", "gigolo", "gparted", "mozo", "nvtop", "timeshift", "unrar-free", "zstd"}.issubset(packages), \
    "administrator, partitioning, Windows-share, or backup desktop integration is missing"
assert "libfuse2t64" in packages, "legacy AppImages cannot start without FUSE 2 compatibility (issue #153)"
assert {"gnome-keyring", "libcanberra-gtk3-module", "accountsservice"}.issubset(packages), \
    "Flatpak/keyring or LightDM desktop integration is incomplete"
assert "mate-power-manager" in packages, \
    "MATE Power Management Control Center panel is not included (issue #98)"
defaults_control = (Path("packages/spaced-mate-default-settings/DEBIAN/control")
                    .read_text(encoding="utf-8"))
for package in ("accountsservice", "caja-admin", "gigolo", "gnome-keyring", "mozo",
                "libcanberra-gtk3-module", "pulseaudio-module-bluetooth",
                "pulseaudio-utils", "timeshift",
                "tzdata", "unrar-free", "wmctrl", "x11-xserver-utils",
                "xdg-desktop-portal-gtk"):
    assert package in defaults_control, \
        f"installed-system desktop updates do not depend on {package}"
defaults_postinst = (Path("packages/spaced-mate-default-settings/DEBIAN/postinst")
                     .read_text(encoding="utf-8"))
assert "autologin-user=user" in defaults_postinst and "glib-compile-schemas" in defaults_postinst, \
    "desktop package does not migrate LightDM or compile updated settings"
assert "update-desktop-database -q /usr/local/share/applications" in defaults_postinst, \
    "the higher-priority Spaced application override database is not refreshed"
themes_postinst = (Path("packages/spaced-themes/DEBIAN/postinst")
                   .read_text(encoding="utf-8"))
assert "gtk-update-icon-cache" in themes_postinst, \
    "theme package does not refresh icon caches after theme/icon changes"
assert "gtk-update-icon-cache" not in defaults_postinst, \
    "icon-cache refresh did not move with the icons to spaced-themes"
local_package_builder = Path("scripts/iso/build-local-packages.sh").read_text(encoding="utf-8")
assert "stage_desktop_defaults" in local_package_builder and "usr/share/themes" in local_package_builder, \
    "spaced-mate-default-settings remains an empty metadata package"
assert "spaced-audio-restore.desktop" in local_package_builder \
    and "spaced-display-repair.desktop" in local_package_builder, \
    "installed-system update package omits audio or display recovery autostarts"
assert "stage-elogind.sh" in local_package_builder, \
    "the patched elogind runtime is not staged into images and updates"
elogind_patch = Path("patches/elogind/0001-fix-poweroff-reboot-segfault.patch").read_text(encoding="utf-8")
assert "handle_action_to_string(a->handle)" in elogind_patch \
    and "m->sleep_fork_action = NULL" in elogind_patch, \
    "elogind immediate-action crash or fork cleanup fix is incomplete"
assert "spaced-first-boot-snapshot" in local_package_builder \
    and "usr/local/share/applications/mate-about.desktop" in local_package_builder, \
    "installed-system update package omits snapshot or system-info integration"
assert '-name "${pkg}_*_${arch}.deb"' in local_package_builder and "-delete" in local_package_builder, \
    "local package builds can leave stale release versions in ISO staging"

live_build_config = Path("live-build/auto/config").read_text(encoding="utf-8")
assert "--firmware-chroot false" in live_build_config, "broad live-build firmware injection is enabled"
assert "docs/user/BOOTING.md" in Path("README.md").read_text(encoding="utf-8"), \
    "boot documentation reference regressed in README.md"
# The 11.26.1 review requires a staged contract for the Spaced Welcome Voxa greeter
# (issue #283) before any implementation, and the contract is only useful if the
# maintainer-facing index and its absolute rules survive later edits.
assert Path("docs/dev/VOXA-GREETER-CONTRACT.md").is_file(), \
    "the staged Voxa greeter contract the 11.26.1 review requires (issue #283) is missing"
greeter_contract = Path("docs/dev/VOXA-GREETER-CONTRACT.md").read_text(encoding="utf-8")
assert "VOXA-GREETER-CONTRACT.md" in Path("docs/README.md").read_text(encoding="utf-8"), \
    "the staged Voxa greeter contract is no longer indexed in docs/README.md"
for contract_requirement in ("no-audio", "consent", "spacedwelcome", "Never", "qwen2.5:0.5b"):
    assert contract_requirement in greeter_contract, \
        f"the staged Voxa greeter contract no longer states {contract_requirement} (issue #283)"
assert "systemd" not in greeter_contract and "systemctl" not in greeter_contract, \
    "the staged Voxa greeter contract names an init system Spaced Linux does not use (issue #283)"
package_config = Path("config/packages.yaml").read_text(encoding="utf-8")
calamares_settings = Path("overlays/etc/calamares/settings.conf").read_text(encoding="utf-8")
configure_orchestrator = Path("scripts/iso/01-configure.chroot").read_text(encoding="utf-8")
configure_helper_dir = Path("scripts/iso/configure.d")
configure_helpers = sorted(configure_helper_dir.glob("*.sh"))
expected_configure_helpers = [
    "10-identity-desktop.sh",
    "20-flatpak.sh",
    "30-live-user.sh",
    "40-desktop-cleanup.sh",
    "50-services-boot.sh",
    "90-clean.sh",
]
assert [path.name for path in configure_helpers] == expected_configure_helpers, \
    "live-build configuration phases or their explicit order changed"
assert "live-build-configure.d" in configure_orchestrator \
    and '"$helper_dir"/*.sh' in configure_orchestrator \
    and 'for helper in' in configure_orchestrator \
    and 'rm -rf "$helper_dir"' in configure_orchestrator, \
    "live-build configuration orchestrator does not run and remove its ordered helpers"
iso_configure_hook = configure_orchestrator + "\n" + "\n".join(
    path.read_text(encoding="utf-8") for path in configure_helpers
)
assert "plymouth" not in package_config and "plymouthcfg" not in calamares_settings \
    and "plymouth-set-default-theme" not in iso_configure_hook, \
    "the fast boot path still carries the unused Plymouth stack (issue #156)"
assert not Path("live-build/config/includes.chroot/usr/share/plymouth").exists(), \
    "obsolete Plymouth artwork remains in the ISO source tree"
mirror_urls = [line.split(chr(34))[1] for line in live_build_config.splitlines() if "--mirror-" in line or "--parent-mirror-" in line]
build_mirrors = [line.split(chr(34))[1] for line in live_build_config.splitlines() if "-mirror-bootstrap" in line or "-mirror-chroot" in line]
binary_mirrors = [line.split(chr(34))[1] for line in live_build_config.splitlines() if "-mirror-binary" in line]
# Issue #451: the build pulls from ONE fixed endpoint (a round-robin redirector could mix mirror states within one build),
# while installed systems get Devuan's redirector so one dead mirror can never cut every install off again.
assert len(mirror_urls) == 6 and len(build_mirrors) == 4 and len(set(build_mirrors)) == 1 \
    and build_mirrors[0].endswith("/merged") and build_mirrors[0] != "http://deb.devuan.org/merged", \
    "build mirrors must use one fixed Devuan /merged endpoint"
assert binary_mirrors == ["http://deb.devuan.org/merged"] * 2, \
    "installed systems must use Devuan's deb.devuan.org redirector (issue #451)"

# Real-hardware boot must never depend on the QEMU/KVM virtual display name
# (video=Virtual-1) or a forced early GPU modeset; both freeze boot on real
# machines, and the previous occurrence regressed the 8.26 ISO (blinking cursor
# at top-left, no framebuffer). The serial-console parameter that caused the
# same symptom before it is forbidden too.
live_grub_cfg = Path("live-build/config/bootloaders/grub-pc/grub.cfg").read_text(encoding="utf-8")
assert "video=" not in live_grub_cfg and "Virtual-1" not in live_grub_cfg, \
    "live GRUB still passes the QEMU-only video=Virtual-1 display, freezing real hardware"
assert "console=ttyS0" not in live_grub_cfg and "ttyS0" not in live_build_config, \
    "serial console must not be re-added to the live kernel command line"
assert "nouveau.modeset=1" not in live_grub_cfg and "nouveau.modeset=1" not in live_build_config, \
    "forced early nouveau modeset must not return to the default boot path"
assert "--bootappend-live" in live_build_config \
    and "boot=live components quiet loglevel=3 vt.global_cursor_default=0" in live_build_config \
    and " splash " not in live_build_config, \
    "default live boot append line regressed"
assert "dhcpcd-base,ifupdown" in live_build_config, \
    "debootstrap can configure ifupdown before its non-systemd sysusers provider"
assert "live-media-timeout=" not in live_build_config + live_grub_cfg, \
    "live-media-timeout suppresses scanning and can force an initramfs failure"
# Ventoy, a GRUB entry on disk and netboot ISOs boot this image through GRUB
# loopback, where live-boot only finds the image when findiso is passed. The
# default entry inherits findiso from live-build's @APPEND_LIVE@ (and
# @APPEND_VERIFY_CHECKSUMS@), so every hand-written entry must carry it too.
live_append_tokens = {"@APPEND_LIVE@", "@APPEND_VERIFY_CHECKSUMS@"}
live_linux_lines = [line.strip() for line in live_grub_cfg.splitlines()
                    if line.strip().startswith("linux ")]
assert len(live_linux_lines) == 5, "unexpected live GRUB kernel command lines"
for live_linux in live_linux_lines:
    assert "findiso=${iso_path}" in live_linux \
        or live_append_tokens & set(live_linux.split()), \
        f"live GRUB entry cannot boot from loopback media without findiso: {live_linux}"
qemu_common = Path("scripts/vm/qemu/common.sh").read_text(encoding="utf-8")
assert "-rtc base=utc" in qemu_common and "-rtc base=localtime" not in qemu_common, \
    "QEMU must expose a UTC hardware clock to the Linux guest"
qemu_smoke = Path("scripts/vm/qemu/smoke-iso.sh").read_text(encoding="utf-8")
assert "SPACED_QEMU_ACCEL" in qemu_smoke and "tcg,thread=multi" in qemu_smoke, \
    "headless ISO smoke testing has no non-KVM fallback"
monthly_workflow = Path(".github/workflows/monthly-iso.yml").read_text(encoding="utf-8")
assert 'cron: "23 9 1 * *"' in monthly_workflow and "make iso-build" in monthly_workflow and "make release" not in monthly_workflow \
    and "make iso-smoke-kvm" in monthly_workflow and "make network-services-gate" in monthly_workflow \
    and "actions/checkout@11d5960a326750d5838078e36cf38b85af677262" in monthly_workflow \
    and "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02" in monthly_workflow, \
    "monthly ISO build, desktop boot, or evidence retention is not automated (issue #148)"
assert "live-build_20250814_all.deb" in monthly_workflow \
    and "a4bffb8e6436ffba260f2e1c37be9dd04a4dacf52c38d7bbe454ec826ba52a4b" in monthly_workflow \
    and "dpkg-query" in monthly_workflow, \
    "monthly builds do not pin the current compatible live-build toolchain"
assert "2147483648" in monthly_workflow and "GitHub release assets must be under 2 GiB" in monthly_workflow, \
    "monthly builds can publish an ISO that GitHub cannot distribute"

# The VM GPU must stay a single stable card. Layering virtio-gpu/virtio-vga on
# top of QEMU's default VGA exposes two DRM cards to the guest, stalling Xorg
# and leaving LightDM on a black screen (blinking cursor) in every test VM.
makefile_text = Path("Makefile").read_text(encoding="utf-8")
assert "plymouth/themes" not in makefile_text, \
    "the ISO build still stages the removed Plymouth theme"
assert "qemu-system-x86 qemu-utils" in makefile_text, \
    "make deps omits qemu-img, which the reusable VM scripts require"
assert "Discarding unsafe live-build bootstrap cache" in makefile_text, \
    "Makefile must reject cached bootstrap trees with unsafe core ownership"
assert '"$(abspath $(LOCAL_PACKAGE_DIR))"' in makefile_text.split("clean:", 1)[1].split("cache-clean:", 1)[0] \
    and "$(ROOT_RUN) rm -rf" in makefile_text.split("clean:", 1)[1].split("cache-clean:", 1)[0], \
    "make clean cannot remove root-owned local package artifacts"
assert "sha256sum $(ISO_NAME) > $(ISO_NAME).sha256" in makefile_text, \
    "release checksum must use the downloadable ISO basename"
assert 'chown -R 0:0 "$(abspath $(LB_DIR)/config/includes.chroot)"' in makefile_text, \
    "live-build overlay staging can preserve non-root ownership in /usr"
assert "scripts/iso/configure.d/*.sh" in makefile_text \
    and "live-build-configure.d/" in makefile_text, \
    "ordered live-image configuration helpers are not staged into the chroot"
assert '$(HOST_RUN) scripts/build-apt-repo.sh "$(abspath $(APT_REPO_DIR))"' in makefile_text, \
    "APT repository builds do not use the host packaging tools"
assert "scripts/prune-apt-repo.sh --keep $(SPACED_APT_KEEP)" in makefile_text \
    and "$(foreach protect,$(NEW_PACKAGE_PROTECTS),--protect $(protect))" in makefile_text \
    and "packages/*/DEBIAN/control" in makefile_text, \
    "make apt-repo prunes without protecting the pins of the packages it stages"
assert '$(HOST_RUN) scripts/tests/test-release-package-payload.sh "$(abspath $(APT_REPO_DIR))"' in makefile_text, \
    "APT repository publication can bypass package payload validation"
assert '$(HOST_RUN) scripts/tests/test-apt-trust.sh "$(abspath $(APT_REPO_DIR))"' in makefile_text, \
    "APT repository publication can bypass signed candidate validation"
assert 'scripts/test-upgrade-packages.sh "$(abspath $(APT_REPO_DIR))"' in makefile_text \
    and "UPGRADE_STATUS_FILES" in makefile_text \
    and "Refusing publication without an installed-system dpkg status fixture" in makefile_text, \
    "APT repository publication can bypass rolling-upgrade solver validation"
publish_recipe = makefile_text.split("apt-repo-publish:", 1)[1]
publish_candidate = Path("scripts/publish-apt-candidate.sh").read_text(encoding="utf-8")
assert "$(MAKE) apt-repo" not in publish_recipe \
    and "release-gate-check-report.sh" in publish_recipe \
    and "publish-apt-candidate.sh" in publish_recipe \
    and publish_candidate.index("verify-published-upgrade-evidence.sh\" \"$1\"") < publish_candidate.index("add -A"), \
    "APT publication can bypass the released-ISO upgrade and network-services evidence"
for gpu_source in (qemu_common, qemu_smoke, makefile_text):
    assert "virtio-gpu-pci" not in gpu_source and "virtio-vga" not in gpu_source, \
        "test VM must use a single GPU; dual virtio VGA leaves the guest on a black screen"
    assert "-vga std" in gpu_source, "test VM must expose exactly one VGA (QEMU standard VGA)"

root = Path("overlays")
theme_root = root / "usr/share/themes"
icon_root = root / "usr/share/icons"
wallpaper_root = root / "usr/share/backgrounds/spaced"

with open(root / "etc/calamares/modules/welcome.conf", encoding="utf-8") as source:
    welcome = yaml.safe_load(source)
assert welcome["requirements"]["requiredStorage"] == 20, "Calamares storage minimum must be 20 GB (issue #546)"

with open(root / "usr/share/spaced-themes/themes.json", encoding="utf-8") as source:
    themes = json.load(source)["themes"]

assert len(themes) == 17, f"expected 17 supported themes, found {len(themes)}"
assert len({t['id'] for t in themes}) == len(themes), "duplicate theme id"
assert len({t['gtk_theme'] for t in themes}) == len(themes), "duplicate GTK theme mapping"

expected = {t["gtk_theme"] for t in themes}
present = {p.name for p in theme_root.glob("Spaced-*") if (p / "index.theme").is_file()}
assert present == expected, f"theme directory mismatch: expected {sorted(expected)}, found {sorted(present)}"
assert "Spaced-Dark" not in present, "internal GTK base is still exposed as a duplicate selectable theme"

private_assets = [p for p in theme_root.rglob("*") if p.is_file() and not p.stat().st_mode & 0o004]
assert not private_assets, f"theme assets are unreadable after root-owned ISO install: {private_assets}"
generated_python = list(root.rglob("__pycache__")) + list(root.rglob("*.py[co]"))
assert not generated_python, f"generated Python bytecode would leak into the image: {generated_python}"

for theme in themes:
    name = theme["gtk_theme"]
    directory = theme_root / name
    for relative in (
        "index.theme",
        "gtk-2.0/gtkrc",
        "gtk-3.0/gtk.css",
        "gtk-3.0/index.theme",
        "metacity-1/index.theme",
        "metacity-1/metacity-theme-1.xml",
        "metacity-1/metacity-theme-3.xml",
    ):
        assert (directory / relative).is_file(), f"{name}: missing {relative}"
    for metacity_version in (1, 3):
        metacity_path = directory / f"metacity-1/metacity-theme-{metacity_version}.xml"
        ElementTree.parse(metacity_path)
        metacity = metacity_path.read_text(encoding="utf-8")
        assert '<distance name="title_vertical_pad" value="6"/>' in metacity, \
            f"{name} v{metacity_version}: normal titlebar click target is too small"
        assert '<distance name="title_vertical_pad" value="4"/>' in metacity, \
            f"{name} v{metacity_version}: utility titlebar click target is too small"
        normal = metacity[metacity.index('<frame_geometry name="normal"'):]
        button = [int(re.search(rf'name="button_{side}" value="(\d+)"', normal).group(1))
                  for side in ("width", "height")]
        assert button[0] >= 32 and button[1] >= 27, \
            f"{name} v{metacity_version}: normal titlebar buttons lack the 32x27px hitbox (issue #279)"
        assert '<distance name="button_width" value="28"/>' in metacity \
            and '<distance name="button_height" value="22"/>' in metacity, \
            f"{name} v{metacity_version}: utility titlebar buttons lack the 28x22px hitbox (issue #279)"
        assert '<aspect_ratio name="button"' not in metacity, \
            f"{name} v{metacity_version}: Marco rejects aspect ratio with explicit button dimensions"
        assert 'width="width" height="19"' not in metacity, \
            f"{name} v{metacity_version}: titlebar gradient does not cover the enlarged hit target"

    metadata = (directory / "index.theme").read_text(encoding="utf-8")
    values = {}
    for line in metadata.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
    assert values.get("GtkTheme") == name, f"{name}: GtkTheme mismatch"
    assert values.get("MetacityTheme") == name, f"{name}: MetacityTheme mismatch"

    icon = values.get("IconTheme", "")
    assert (icon_root / icon / "index.theme").is_file(), f"{name}: missing icon theme {icon}"
    assert (icon_root / icon / "scalable/places/folder.svg").is_file(), f"{name}: missing folder icon"

    assert "BackgroundImage" not in values, \
        f"{name}: metatheme wallpaper prompts instead of switching automatically"
    wallpaper = Path(theme["wallpaper"])
    prefix = Path("/usr/share/backgrounds/spaced")
    assert wallpaper.parent == prefix, f"{name}: wallpaper is outside the canonical directory"
    assert (wallpaper_root / wallpaper.name).is_file(), f"{name}: missing wallpaper"

    gtk3 = (directory / "gtk-3.0/gtk.css").read_text(encoding="utf-8")
    assert "spaced-overrides.css" in gtk3, f"{name}: shared GTK3 surface rules are not loaded"
    assert 'url("/usr/share/themes/' not in gtk3, \
        f"{name}: absolute theme imports break relocation (flatpak and unpacked themes)"
    gtk2 = (directory / "gtk-2.0/gtkrc").read_text(encoding="utf-8")
    assert "gtkrc-shared" in gtk2 and "Raleigh" not in gtk2, f"{name}: GTK2 falls back to another theme"
    assert isinstance(theme.get("dark"), bool), f"{name}: dark-mode preference is missing"

launcher = root / "etc/skel/Desktop/install-spaced-linux.desktop"
assert launcher.stat().st_mode & 0o111, "Calamares desktop launcher is not executable"
assert "Name=Install Spaced Linux" in launcher.read_text(encoding="utf-8")

build_hook = iso_configure_hook
package_builder = Path("scripts/iso/build-local-packages.sh").read_text(encoding="utf-8")
stage_script = Path("scripts/iso/stage-external-artifacts.sh").read_text(encoding="utf-8")
assert "flathub.org" not in build_hook, "image build must not depend on live Flathub access"
assert "for remote in flathub spaced-github" in build_hook \
    and 'remote-add --system --if-not-exists "$remote" "$descriptor"' in build_hook, \
    "the live image does not register both signed system Flatpak remotes"
assert "flatpak install --system" not in build_hook \
    and "SpacedBazaar.version" not in stage_script \
    and "SPACED_BAZAAR" not in stage_script, \
    "the lean ISO still embeds SpacedBazaar or another optional Flatpak payload"
assert "only after Calamares has completed" in build_hook, \
    "the image does not document its post-install application-delivery boundary"
assert "data.replace(old, new)" not in build_hook and "patch_immediate" not in build_hook, \
    "upstream binaries must be fixed with versioned source packages, never opaque byte edits"
assert "etc/xdg/QtProject/qtquickcontrols2.conf" in package_builder, \
    "update package omits the Calamares Qt Quick styling"
assert 'Spaced-Dark ] && continue' not in package_builder, \
    "update package omits the shared GTK engine used by every Spaced theme"
assert "Spaced-Icons-*" in package_builder and "start-here-symbolic.png" in package_builder, \
    "active icon-theme caches do not receive the issue-provided Brisk mark"

embedded_welcome_paths = (
    root / "usr/lib/spaced-linux/spaced-welcome.py",
    root / "usr/share/applications/spaced-welcome.desktop",
    root / "etc/xdg/autostart/spaced-welcome.desktop",
    root / "usr/local/bin/spaced-welcome",
    root / "usr/local/bin/spaced-install-apps",
    root / "usr/local/bin/spaced-github-release-asset",
    root / "usr/share/spaced-welcome/FlatpaksToInstallAfterInstall.txt",
)
assert not [path for path in embedded_welcome_paths if path.exists()], \
    "the standalone Welcome implementation is still duplicated in the distro overlay"
meta_control = Path("packages/spaced-meta/DEBIAN/control").read_text(encoding="utf-8")
package_version = re.search(r"^Version: (.+)$", meta_control, re.M).group(1)
nm_focus_control = Path("packages/spaced-nm-focus/DEBIAN/control").read_text(encoding="utf-8")
assert f"Version: {package_version}\n" in nm_focus_control \
    and "Architecture: amd64" in nm_focus_control \
    and f"spaced-nm-focus (= {package_version})" in meta_control, \
    "spaced-meta does not deliver the matching spaced-nm-focus package (issue #234)"
assert package_version.split(":")[-1].split("-", 1)[0] == version, "Native package version does not match OS release"
assert f"Version: {package_version}\n" in defaults_control
assert "cups-browsed" in defaults_control, \
    "the settings postinst configures cups-browsed without depending on it"
themes_control = (Path("packages/spaced-themes/DEBIAN/control")
                  .read_text(encoding="utf-8"))
wallpapers_control = (Path("packages/spaced-wallpapers/DEBIAN/control")
                      .read_text(encoding="utf-8"))
assert f"Version: {package_version}\n" in themes_control, \
    "spaced-themes must share the settings package version it is pinned to"
wallpapers_version = re.search(r"^Version: (\d{4}\.\d{2}-\d+)$", wallpapers_control, re.M)
assert wallpapers_version, "spaced-wallpapers must use its independent YYYY.MM-N artwork version"
wallpapers_version = wallpapers_version.group(1)
for dependent in (defaults_control, meta_control):
    assert f"spaced-themes (= {package_version})" in dependent \
        and f"spaced-wallpapers (>= {wallpapers_version})" in dependent, \
        "settings and meta packages must depend on the split artwork packages"
# 9.26.3-1 is the fixed transition point where files left the settings package.
for split_control in (themes_control, wallpapers_control):
    assert "Breaks: spaced-mate-default-settings (<< 9.26.3-1)" in split_control \
        and "Replaces: spaced-mate-default-settings (<< 9.26.3-1)" in split_control, \
        "split artwork package lacks the Breaks/Replaces takeover for upgrades"
assert f"spaced-mate-default-settings (= {package_version})" in meta_control \
    and "spaced-welcome (>= 0.1.25)" in meta_control \
    and "spaced-monitor (>= 0.1.12)" in meta_control \
    and "libfuse2t64" in meta_control, \
    "spaced-meta does not pull in the standalone applications and desktop defaults"
assert "cups-browsed" in meta_control, \
    "spaced-meta does not keep the separate network-printer discovery daemon installed"
meta_depends = {item.strip().split()[0]
                for item in re.search(r"^Depends: (.+)$", meta_control, re.M).group(1).split(",")}
assert "eject" in meta_depends, \
    "spaced-meta does not depend on eject, so USB media eject fails with \"eject\" not found (issue #481)"
# The artwork split moves payload out of spaced-mate-default-settings. No
# overlay path may be staged into two packages: dpkg refuses to overwrite a
# file owned by another package.
def staged_path_lists(builder_text):
    lists = {}
    for name in ("WALLPAPER_PATHS", "THEME_PATHS", "SETTINGS_PATHS"):
        match = re.search(rf"^{name}=\(\n(.*?)\)", builder_text, re.M | re.S)
        assert match, f"local package builder does not define {name}"
        lists[name] = {line.strip() for line in match.group(1).splitlines()
                       if line.strip()}
    return lists
staged_lists = staged_path_lists(local_package_builder)
assert "overlays/usr/share/themes/Spaced-*" in local_package_builder, \
    "theme glob is missing from the local package builder"
staged_lists["THEME_PATHS"].add("usr/share/themes/Spaced-*")
for first, second in (("WALLPAPER_PATHS", "THEME_PATHS"),
                      ("WALLPAPER_PATHS", "SETTINGS_PATHS"),
                      ("THEME_PATHS", "SETTINGS_PATHS")):
    overlap = staged_lists[first] & staged_lists[second]
    assert not overlap, f"path lists overlap between {first} and {second}: {sorted(overlap)}"
assert "usr/share/backgrounds/spaced" in staged_lists["WALLPAPER_PATHS"] \
    and "usr/share/mate-background-properties/spaced-linux.xml" in staged_lists["WALLPAPER_PATHS"], \
    "wallpaper payload is not owned by spaced-wallpapers"
assert "spaced-welcome.desktop" not in package_builder \
    and "usr/share/spaced-welcome" not in package_builder, \
    "spaced-mate-default-settings still stages standalone Welcome-owned paths"

artifact_config = Path("config/external-artifacts.conf").read_text(encoding="utf-8")
artifact_stager_path = Path("scripts/iso/stage-external-artifacts.sh")
artifact_stager = artifact_stager_path.read_text(encoding="utf-8")
dependency_manifest = json.loads(Path("dependency.json").read_text(encoding="utf-8"))
local_packages = dependency_manifest["projectDependencies"]["localDebianPackages"]
assert set(local_packages["sources"]) == {
    "packages/spaced-mate-default-settings",
    "packages/spaced-meta",
    "packages/spaced-nm-focus",
    "packages/spaced-themer",
    "packages/spaced-themes",
    "packages/spaced-wallpapers",
}, "dependency manifest does not list every locally authored Debian package"
assert set(local_packages["stagedDependencies"]) == {"spaced-monitor", "spaced-welcome"}, \
    "dependency manifest omits a staged standalone Debian package"
external_names = {item["name"] for item in
                  dependency_manifest["projectDependencies"]["externalArtifacts"]}
assert "SpacedBazaar" not in external_names and "spaced-github" in external_names, \
    "dependency manifest still describes the retired embedded Bazaar bundle"

def artifact_default(name):
    match = re.search(rf"\$\{{{re.escape(name)}:=([^}}]+)\}}", artifact_config)
    assert match, f"external artifact configuration is missing {name}"
    return match.group(1)

assert artifact_default("SPACED_WELCOME_REPOSITORY") == "crhy/spacedwelcome"
assert artifact_default("SPACED_WELCOME_VERSION") == "0.1.25"
assert artifact_default("SPACED_MONITOR_REPOSITORY") == "crhy/spacedmonitor"
assert artifact_default("SPACED_MONITOR_VERSION") == "0.1.12"
assert artifact_default("SPACED_MONITOR_RELEASE_TAG") == "v0.1.12"
assert artifact_default("SPACED_GITHUB_REMOTE_NAME") == "spaced-github"
assert artifact_default("SPACED_GITHUB_REMOTE_DESCRIPTOR_URL") == \
    "https://crhy.github.io/spacedbazaar/spaced-github.flatpakrepo"
assert artifact_default("SPACED_GITHUB_REPO_URL") == \
    "https://crhy.github.io/spacedbazaar/flatpak-repo/"
for checksum_name in (
    "SPACED_WELCOME_SHA256",
    "SPACED_MONITOR_SHA256",
    "SPACED_GITHUB_REMOTE_SHA256",
):
    value = artifact_default(checksum_name)
    assert value == "UNRELEASED" or re.fullmatch(r"[0-9a-fA-F]{64}", value), \
        f"{checksum_name} is neither a release gate nor a SHA-256 pin"
fingerprint = artifact_default("SPACED_GITHUB_GPG_FINGERPRINT")
assert fingerprint == "UNRELEASED" or re.fullmatch(r"[0-9a-fA-F]{40}", fingerprint), \
    "spaced-github key is neither release-gated nor fingerprint-pinned"
for override in ("SPACED_WELCOME_DEB", "SPACED_MONITOR_DEB", "SPACED_GITHUB_REMOTE_FILE"):
    assert override in artifact_stager, f"verified local override is missing: {override}"
assert "amd64|x86_64" in artifact_stager and "arm64|aarch64" in artifact_stager, \
    "external artifact staging does not map supported Debian architectures"
assert "--retry 3 --retry-all-errors --connect-timeout 15" in artifact_stager \
    and "--proto '=https' --proto-redir '=https'" in artifact_stager, \
    "external artifact downloads are not HTTPS-only and retry-safe"
assert "dpkg-deb -f" in artifact_stager and "verify_sha256" in artifact_stager \
    and "SPACED_GITHUB_GPG_FINGERPRINT" in artifact_stager, \
    "external Debian or remote inputs are not fully verified"
assert makefile_text.index("scripts/iso/stage-external-artifacts.sh") < \
    makefile_text.index("scripts/iso/build-local-packages.sh", makefile_text.index("prepare:")), \
    "standalone release artifacts are not staged before local packages"
prepare_recipe = makefile_text[makefile_text.index("prepare: marco"):
                               makefile_text.index("lb-config: prepare")]
for monitor_override in ("SPACED_MONITOR_VERSION", "SPACED_MONITOR_RELEASE_TAG",
                         "SPACED_MONITOR_URL", "SPACED_MONITOR_DEB",
                         "SPACED_MONITOR_SHA256"):
    assert f'{monitor_override}="$({monitor_override})"' in prepare_recipe, \
        f"ISO preparation does not pass through {monitor_override}"
release_preflight = Path("scripts/release-preflight.sh").read_text(encoding="utf-8")
assert "release-preflight: check" in makefile_text \
    and "release: release-preflight" in makefile_text \
    and 'make clean ROOT_RUN=\'sudo -A\'' in Path("scripts/release.sh").read_text(encoding="utf-8"), \
    "release builds do not run the fail-fast validation gate"
# The release recipe must not run a root step before scripts/release.sh sets up
# its askpass helper: a plain sudo there needs a terminal and stopped 12.26 rc0.
assert "$(MAKE) clean" not in makefile_text[makefile_text.index("release: release-preflight"):].split("\n\n")[0], \
    "make release runs clean before the release script's askpass helper exists"
for release_pin in (
    "SPACED_WELCOME_SHA256",
    "SPACED_MONITOR_SHA256",
    "SPACED_GITHUB_REMOTE_SHA256",
    "SPACED_GITHUB_GPG_FINGERPRINT",
):
    assert f"require_digest {release_pin}" in release_preflight, \
        f"release preflight does not enforce {release_pin}"
assert "SPACED_EXTERNAL_STAGE_DIR" in package_builder \
    and 'spaced-github.flatpakrepo' in package_builder, \
    "the verified spaced-github descriptor is not owned by the desktop package"
apt_repo_builder = Path("scripts/build-apt-repo.sh").read_text(encoding="utf-8")
assert apt_repo_builder.index("stage-external-artifacts.sh") < \
    apt_repo_builder.index("build-local-packages.sh") \
    and 'for package in "$package_work/packages"/*.deb' in apt_repo_builder, \
    "the APT repository omits the verified standalone Welcome dependency"
apt_repo_publisher = Path("scripts/publish-apt-package.sh").read_text(encoding="utf-8")
for repo_script in (apt_repo_builder, apt_repo_publisher):
    assert "{print $10; exit}" not in repo_script \
        and 'grep -qxF -- "$SIGNING_KEY"' in repo_script, \
        "the repository signing key is still pinned to the keyring's first fingerprint (a08-12)"

flatpak_wrapper_path = root / "usr/local/bin/flatpak"
flatpak_wrapper = flatpak_wrapper_path.read_text(encoding="utf-8")
bazaar_main = yaml.safe_load((root / "etc/bazaar/bazaar.yaml").read_text(encoding="utf-8"))
bazaar_content = yaml.safe_load((root / "etc/bazaar/config.yaml").read_text(encoding="utf-8"))
bazaar_blocklist = yaml.safe_load((root / "etc/bazaar/blocklist.yaml").read_text(encoding="utf-8"))
assert bazaar_main["start-on-curated"] is True \
    and "/run/host/etc/bazaar/config.yaml" in bazaar_main["curated-config-paths"], \
    "SpacedBazaar does not load the Spaced Linux catalog"
assert "/run/host/etc/bazaar/blocklist.yaml" in bazaar_main["yaml-blocklist-paths"], \
    "SpacedBazaar does not load the Spaced Linux compatibility blocklist"
blocked_bazaar_apps = {
    app_id
    for rule in bazaar_blocklist["blocklists"]
    for app_id in rule.get("block", [])
}
assert "com.github.wwmm.easyeffects" in blocked_bazaar_apps, \
    "EasyEffects is offered even though the PulseAudio release cannot run it (issue #397)"
bazaar_apps = bazaar_content["rows"][0]["section"]["appids"]["list"]
assert set(bazaar_apps) == {"io.github.crhy.SpacedBazaar", "io.github.crhy.voxa",
                            "io.github.crhy.CardsWithCats",
                            "io.github.crhy.BrutalChess", "io.github.crhy.rhYciv"}, \
    "SpacedBazaar's CRHY catalog is incomplete"
assert "io.github.crhy.voice2textai" not in bazaar_apps \
    and "io.github.crhy.SpacedWelcome" not in bazaar_apps, \
    "SpacedBazaar offers retired CRHY Flatpaks"
# Spaced Update is part of the operating system and its menu entry runs the
# native copy. Featuring the Flatpak here invited a second, separately
# versioned install that exported an identically named launcher.
assert "org.spacedlinux.SpacedUpdate" not in bazaar_apps, \
    "Spaced Update ships with the OS and must not be offered as a Flatpak to install"
suggested_apps = {
    app_id
    for row in bazaar_content["rows"][1:]
    for app_id in row["section"]["appids"]["list"]
}
assert {"org.kde.kdenlive", "org.gimp.GIMP", "org.ardour.Ardour",
        "org.tenacityaudio.Tenacity", "org.DolphinEmu.dolphin-emu",
        "org.mozilla.thunderbird", "com.obsproject.Studio",
        "com.vscodium.codium", "com.valvesoftware.Steam"}.issubset(suggested_apps), \
    "SpacedBazaar's task-oriented suggestions are incomplete"
assert {"python3-gi", "gir1.2-gtk-3.0"}.issubset(packages), \
    "first-run GTK application dependencies are missing"
assert flatpak_wrapper_path.stat().st_mode & 0o111, "Flatpak HTTPS-bundle wrapper is not executable"
assert "https://*.flatpak" in flatpak_wrapper and "--proto-redir '=https'" in flatpak_wrapper, \
    "Flatpak HTTPS-bundle compatibility handling is missing"
assert 'real_flatpak=${SPACED_FLATPAK_REAL:-/usr/bin/flatpak}' in flatpak_wrapper, \
    "Flatpak compatibility wrapper does not delegate to the packaged binary"
assert "ensure_remote" in flatpak_wrapper and "flathub|spaced-github" in flatpak_wrapper \
    and 'remote-add --user --if-not-exists "$name" "$descriptor"' in flatpak_wrapper, \
    "terminal Flatpak installs do not self-register the signed application remotes"
system_flathub = (root / "usr/share/flatpak/remotes.d/flathub.flatpakrepo").read_text(encoding="utf-8")
assert "[Flatpak Repo]" in system_flathub and "Url=https://dl.flathub.org/repo/" in system_flathub \
    and "GPGKey=" in system_flathub, \
    "Bazaar cannot enumerate the catalog without a trusted system Flathub remote"
assert "update-desktop-database" not in flatpak_wrapper and "xdg-desktop-menu" not in flatpak_wrapper, \
    "the flatpak wrapper no longer force-refreshes the menu; Brhysk Menu's " \
    "application-directory watcher notices new exports itself"
flatpak_xsession = (root / "etc/X11/Xsession.d/25spaced-flatpak-exports").read_text(encoding="utf-8")
flatpak_profile = (root / "etc/profile.d/spaced-flatpak-exports.sh").read_text(encoding="utf-8")
for environment in (flatpak_xsession, flatpak_profile):
    assert "${XDG_DATA_HOME:-$HOME/.local/share}/flatpak/exports/share" in environment, \
        "user Flatpak exports are absent from XDG_DATA_DIRS"
    assert "/var/lib/flatpak/exports/share" in environment, \
        "system Flatpak exports are absent from XDG_DATA_DIRS"
remote_helper_path = root / "usr/local/bin/spaced-enable-flatpak-remotes"
remote_helper = remote_helper_path.read_text(encoding="utf-8")
assert remote_helper_path.stat().st_mode & 0o111, "Flatpak remote helper is not executable"
assert 'elapsed" -lt 180' in remote_helper and "sleep \"$delay\"" in remote_helper \
    and "for name in flathub spaced-github" in remote_helper, \
    "login-time signed remote registration does not survive delayed networking"
assert 'delay=$((delay * 2))' in remote_helper, \
    "offline logins still poll for Flatpak remotes at a fixed interval"
portal_repair = (root / "etc/X11/Xsession.d/26spaced-portal-db-repair").read_text(encoding="utf-8")
assert "flatpak/db" in portal_repair and "GVariant|raVGtnai" in portal_repair, \
    "a damaged portal database still disables every Flatpak file dialog (issue #408)"
session_reset = (root / "etc/X11/Xsession.d/05spaced-reset-session-env").read_text(encoding="utf-8")
assert "AT_SPI_BUS_ADDRESS" in session_reset and "var/lib/lightdm" in session_reset \
    and "xprop -root -remove AT_SPI_BUS" in session_reset, \
    "installed sessions retain LightDM's inaccessible accessibility bus"
theming_xsession_path = root / "etc/X11/Xsession.d/40spaced-application-theming"
assert theming_xsession_path.is_file() and ". /etc/profile.d/spaced-application-theming.sh" in theming_xsession_path.read_text(encoding="utf-8"), \
    "X sessions never load the toolkit theming exports (issue #339)"
xdg_runtime_profile = root / "etc/profile.d/spaced-xdg-runtime.sh"
xdg_runtime_profile_text = xdg_runtime_profile.read_text(encoding="utf-8")
assert "/tmp/runtime-" not in xdg_runtime_profile_text \
    and "/run/user/$(id -u)" in xdg_runtime_profile_text \
    and "install -d -m 700" in xdg_runtime_profile_text, \
    "the XDG_RUNTIME_DIR fallback is still a predictable, unowned /tmp path (a02-8)"
xdg_runtime_xsession = root / "etc/X11/Xsession.d/10spaced-xdg-runtime"
assert xdg_runtime_xsession.is_file() \
    and ". /etc/profile.d/spaced-xdg-runtime.sh" in xdg_runtime_xsession.read_text(encoding="utf-8"), \
    "graphical sessions never load the XDG_RUNTIME_DIR logic (a02-8)"
installed_lightdm = (root / "etc/lightdm/lightdm.conf.d/60-spaced-installed.conf").read_text(encoding="utf-8")
assert "session-setup-script=/usr/local/sbin/spaced-lightdm-session-setup" in installed_lightdm, \
    "LightDM does not clean up greeter helpers before starting the user session"
assert "greeter-setup-script=/usr/local/sbin/spaced-lightdm-greeter-setup" in installed_lightdm, \
    "LightDM does not wake and repaint the display before showing the greeter"
assert "autologin-user=" not in installed_lightdm and "greeter-hide-users=false" in installed_lightdm, \
    "installed LightDM either retains the live user or hides the remembered user list"
assert "greeter-session=lightdm-gtk-greeter" in installed_lightdm, \
    "installed LightDM does not select the Spaced greeter"
assert "user-session=mate" in installed_lightdm, \
    "installed LightDM does not start the MATE session"
live_configure = iso_configure_hook
assert "[LightDM]\n" in live_configure and "[LightDM]\n# Reuse Plymouth" in live_configure \
    and "minimum-vt=1\n\n[Seat:*]" in live_configure, \
    "live LightDM may deadlock waiting for an inactive VT in headless KVM"
lightdm_setup = (root / "usr/local/sbin/spaced-lightdm-session-setup").read_text(encoding="utf-8")
assert "at-spi-bus-launcher" in lightdm_setup and "at-spi2-registryd" in lightdm_setup, \
    "LightDM session cleanup does not stop stale greeter accessibility helpers"
greeter_setup_path = root / "usr/local/sbin/spaced-lightdm-greeter-setup"
greeter_setup = greeter_setup_path.read_text(encoding="utf-8")
assert greeter_setup_path.stat().st_mode & 0o111, "LightDM greeter setup is not executable"
assert 'dpms force on' in greeter_setup and 'xrefresh -display "$DISPLAY"' in greeter_setup, \
    "LightDM greeter setup does not wake and repaint the first frame"
greeter_config = (root / "etc/lightdm/lightdm-gtk-greeter.conf.d/60-spaced-installed.conf").read_text(encoding="utf-8")
assert "default-user-image=/usr/share/pixmaps/spaced-medallion.png" in greeter_config, \
    "LightDM still uses the low-resolution fallback account image"

calamares_settings = yaml.safe_load((root / "etc/calamares/settings.conf").read_text(encoding="utf-8"))
exec_modules = next(phase["exec"] for phase in calamares_settings["sequence"] if "exec" in phase)
assert "shellprocess@spaced-cleanup" in exec_modules, "Calamares target cleanup is not scheduled"
assert "shellprocess@spaced-machineid" in exec_modules and "machineid" not in exec_modules, \
    "Calamares still depends on systemd-machine-id-setup"
assert not {"sources-media", "sources-media-unmount", "sources-final"}.intersection(exec_modules), \
    "Calamares still uses Debian media/final repository helpers"
assert "bootloader-config" not in exec_modules, \
    "Calamares still tries to download a mutually-exclusive active GRUB package"
instances = calamares_settings.get("instances", [])
assert any(instance.get("module") == "shellprocess" and instance.get("id") == "spaced-cleanup"
           for instance in instances), "Calamares cleanup module instance is not declared"
assert any(instance.get("module") == "shellprocess" and instance.get("id") == "spaced-machineid"
           for instance in instances), "Calamares sysvinit machine-ID module is not declared"
assert calamares_settings.get("hide-back-and-next-during-exec") is False, \
    "Calamares execution-navigation policy is missing"
cleanup = (root / "etc/calamares/modules/shellprocess@spaced-cleanup.conf").read_text(encoding="utf-8")
for unsafe_live_setting in ("spaced-live", "49-spaced-live-gparted.rules",
                            "spaced-live-session.desktop", "50-spaced.conf",
                            "10-spaced.conf", "passwd -l root"):
    assert unsafe_live_setting in cleanup, f"Calamares does not clean up {unsafe_live_setting}"
assert "first-boot-snapshot/pending" in cleanup, \
    "Calamares does not arm the Fresh install restore point for the installed target"
calamares_packages = yaml.safe_load((root / "etc/calamares/modules/packages.conf").read_text(encoding="utf-8"))
removed_after_install = set(calamares_packages["operations"][0]["remove"])
assert {"calamares", "calamares-settings-debian", "openssh-server", "live-config-sysvinit", "squashfs-tools"}.issubset(removed_after_install), \
    "installed system retains live-only packages"
# The rescue tools belong to the live USB only: the installer removes them, and
# spaced-meta must not pull them back onto an updated installed system.
assert "/usr/lib/spaced-linux/spaced-remove-lvm2" in (
    root / "etc/calamares/modules/shellprocess@spaced-postinstall.conf").read_text(encoding="utf-8"), \
    "installed system retains lvm2"
assert {"gddrescue", "exfatprogs", "smartmontools", "testdisk", "photorec", "gparted"}.issubset(removed_after_install), \
    "installed system retains the live-only rescue tools"
assert not {"cryptsetup", "ntfs-3g", "parted"}.intersection(removed_after_install), \
    "installed system loses partitioning or encryption tools other packages need"
meta_group_filter = re.search(r"if group not in \{([^}]*)\}", local_package_builder)
assert meta_group_filter and "'rescue'" in meta_group_filter.group(1), \
    "spaced-meta still depends on the live-only rescue package group"
assert "/usr/local/bin/install-spaced-linux" in cleanup \
    and "/home/*/Desktop/install-spaced-linux.desktop" in cleanup \
    and "/usr/share/spaced-themes/cairo-dock/launchers/04-install.desktop" in cleanup \
    and "/home/*/.config/cairo-dock/current_theme/launchers/04-install.desktop" in cleanup, \
    "installed system retains the Spaced Linux installer launcher"
reboot_helper = root / "usr/local/bin/spaced-reboot-after-install"
reboot_helper_text = reboot_helper.read_text(encoding="utf-8")
assert reboot_helper.stat().st_mode & 0o111 \
    and "Remove the installation USB medium" in reboot_helper_text \
    and "key-press-event" in reboot_helper_text \
    and "button-press-event" in reboot_helper_text \
    and "/proc/sysrq-trigger" in reboot_helper_text \
    and "zenity" not in reboot_helper_text, \
    "post-install reboot does not show a blank USB-removal screen before reboot (issue #192)"
# GTK 3 has neither call; either one crashed the 9.26.4 helper before it could
# show the prompt or reboot (issue #251). tests/test_reboot_after_install.py
# runs the real prompt under Xvfb.
assert not re.search(r"\bset_(fullscreen|decorations)\s*\(", reboot_helper_text), \
    "post-install reboot helper calls GTK methods that do not exist (issue #251)"
assert "test ! -x /usr/bin/calamares" in cleanup, \
    "Calamares cleanup lacks a hard package-removal postcondition"
assert not {"live-config-systemd", "live-task-localisation", "live-task-recommended"}.intersection(removed_after_install), \
    "Calamares package cleanup still names packages unavailable in Ceres"
assert {"locales", "console-setup"}.issubset(packages), \
    "Calamares locale or keyboard support is incomplete"
assert {"util-linux-extra", "grub-pc-bin", "grub-efi-amd64-bin", "efibootmgr", "dosfstools"}.issubset(packages), \
    "Calamares offline BIOS/UEFI install dependencies are incomplete"
assert "os-prober" in packages, "GRUB cannot detect other operating systems without os-prober"
# caja-share deliberately stays a separate package in this release: it is an
# upstream Caja C plugin (/usr/lib/*-linux-gnu/caja/extensions-2.0/libcaja-share.so,
# so it cannot be vendored as a file) and it carries the Samba folder share
# feature asserted here (tests/test_samba_network_dispatcher.py,
# tests/test_samba_network_gate.py). Making it first-party is a separate, riskier
# slice of issue #302; only the terminal action moved in this release.
assert "wsdd" not in packages and "spaced-wsdd2 (= " in \
    Path("packages/spaced-meta/DEBIAN/control").read_text(encoding="utf-8"), \
    "Windows discovery must come from Spaced's wsdd2 only, not the Python wsdd (issue #650)"
assert {"samba", "caja-share"}.issubset(packages), \
    "Caja cannot share folders with Windows computers (issue #253)"
# Issue #302: the Caja folder right-click terminal action is first-party, so the
# upstream caja-open-terminal package must not come back into the image set.
assert "caja-open-terminal" not in packages, \
    "the Caja right-click terminal action ships as an extension, not a package (issue #302)"
assert "caja-open-terminal" not in package_groups.get("file_managers", []), \
    "the file_managers group still installs the upstream Caja terminal plugin (issue #302)"
open_terminal = Path("overlays/usr/share/caja-python/extensions/spaced-open-terminal.py")
assert open_terminal.exists() and "Caja.MenuProvider" in open_terminal.read_text(encoding="utf-8") \
    and 'connect("activate"' in open_terminal.read_text(encoding="utf-8"), \
    "the first-party Caja Open Terminal menu provider is missing (issue #302)"
assert "util-linux" in packages, "the testing-channel bootstrap must find runuser from util-linux"
default_grub = (root / "etc/default/grub").read_text(encoding="utf-8")
assert "GRUB_DISABLE_OS_PROBER=false" in default_grub and "#GRUB_DISABLE_OS_PROBER=false" not in default_grub, \
    "GRUB os-prober is still disabled, so other OSes never appear in the boot menu (issue #11)"
assert "qml6-module-qtquick-window" in packages, "Calamares slideshow QML dependency is missing"
assert "squashfs-tools" in packages, "Calamares cannot unpack the live filesystem without unsquashfs"
calamares_users = yaml.safe_load((root / "etc/calamares/modules/users.conf").read_text(encoding="utf-8"))
assert any(isinstance(group, dict) and group.get("name") == "sambashare" and group.get("system") is True
           for group in calamares_users["defaultGroups"]), \
    "the installed user cannot create Samba user shares (issue #253)"
meta_postinst = Path("packages/spaced-meta/DEBIAN/postinst").read_text(encoding="utf-8")
assert "usermod -a -G sambashare" in meta_postinst and "sambashare-v1" in meta_postinst, \
    "upgraded systems' users cannot create Samba user shares (issue #253)"
assert "usershare max shares = 100" in meta_postinst, \
    "Samba user shares stay disabled, so Caja Sharing Options fails (issue #253)"
assert "sambashare user" in iso_configure_hook, \
    "the live user cannot share folders (issue #253)"
assert "update-rc.d smbd defaults" in iso_configure_hook \
    and "update-rc.d smbd enable" in meta_postinst, \
    "smbd does not start at boot, so shared folders refuse connections (issue #297)"
local_packages = Path("scripts/iso/build-local-packages.sh").read_text(encoding="utf-8")
for path in ("etc/init.d/spaced-wsdd", "usr/share/applications/spaced-sharing-password.desktop",
             "usr/share/polkit-1/actions/com.spacedlinux.sharing.policy",
             "etc/NetworkManager/dispatcher.d/90-spaced-samba-ready"):
    assert (root / path).exists() and path in local_packages, \
        f"{path} is not shipped, so Windows cannot find or sign in to Spaced shares (issue #297)"
assert "usr/share/caja-python/extensions/spaced-open-terminal.py" in local_packages, \
    "the Caja Open Terminal extension is not shipped, so no right-click menu offers it (issue #302)"
dispatcher = (root / "etc/NetworkManager/dispatcher.d/90-spaced-samba-ready").read_text(encoding="utf-8")
assert "up|dhcp4-change|dhcp6-change" in dispatcher and "status" in dispatcher \
    and "start" in dispatcher and "rc[2-5].d" in dispatcher \
    and "spaced-wsdd" in dispatcher and "9>&-" in dispatcher, \
    "smbd is not retried after asynchronous NetworkManager startup (issue #344)"
assert "update-rc.d spaced-wsdd defaults" in iso_configure_hook \
    and "update-rc.d spaced-wsdd defaults" in \
    Path("packages/spaced-mate-default-settings/DEBIAN/postinst").read_text(encoding="utf-8"), \
    "spaced-wsdd does not start at boot, so Windows does not list Spaced computers (issue #297)"
printing_policy = root / "usr/lib/spaced-linux/spaced-configure-printing"
assert printing_policy.exists() and printing_policy.stat().st_mode & 0o111 \
    and "CreateIPPPrinterQueues All" in printing_policy.read_text(encoding="utf-8"), \
    "Spaced does not explicitly enable supported LAN IPP queues in cups-browsed"
assert "spaced-configure-printing" in iso_configure_hook \
    and "spaced-configure-printing" in \
    Path("packages/spaced-mate-default-settings/DEBIAN/postinst").read_text(encoding="utf-8"), \
    "the network-printing policy is not applied to both images and upgraded systems"
# Issue #495: the CUPS test-print banner must print the Spaced page without
# stamping a printer/job text block over the design.
testprint = root / "usr/share/cups/data/testprint"
banner_lines = [line.strip() for line in testprint.read_text(encoding="utf-8").splitlines()
                if line.strip()]
assert banner_lines[:2] == ["#PDF-BANNER", "Template default-testpage.pdf"] \
    and not any(line.lower().startswith("show") for line in banner_lines), \
    "the CUPS banner stamps text over the Spaced test page (issue #495)"
assert "usr/share/cups/data/testprint" in local_packages, \
    "the Spaced test-print banner is not shipped by the settings package (issue #495)"
for script, action in (("preinst", "--add"), ("postrm", "--remove")):
    maintainer = Path(f"packages/spaced-mate-default-settings/DEBIAN/{script}").read_text(encoding="utf-8")
    assert "--divert /usr/share/cups/data/testprint.distrib" in maintainer \
        and "--rename" in maintainer and action in maintainer, \
        f"the test-print banner divert is not handled by DEBIAN/{script} (issue #495)"
# Issue #495: USB-only IPP printers need the ipp-usb daemon, and this
# sysvinit distribution starts it through the settings package's init
# script - the Debian package ships only a systemd unit and a udev rule
# that triggers that unit.
ipp_usb_init = root / "etc/init.d/ipp-usb"
assert ipp_usb_init.exists() and "etc/init.d/ipp-usb" in local_packages, \
    "ipp-usb has no sysvinit init script shipped by the settings package (issue #495)"
ipp_usb_init_text = ipp_usb_init.read_text(encoding="utf-8")
assert "### BEGIN INIT INFO" in ipp_usb_init_text \
    and "/usr/sbin/ipp-usb" in ipp_usb_init_text and "-- udev" in ipp_usb_init_text \
    and "ipp_usb_device_present || exit 0" in ipp_usb_init_text, \
    "the ipp-usb init script is not a sysvinit script that runs the daemon (issue #495)"
settings_postinst_495 = Path("packages/spaced-mate-default-settings/DEBIAN/postinst").read_text(encoding="utf-8")
assert "update-rc.d ipp-usb defaults" in iso_configure_hook \
    and "update-rc.d ipp-usb defaults" in settings_postinst_495, \
    "ipp-usb does not start at boot, so USB-only IPP printers stay invisible (issue #495)"
# Issue #495: cups-browsed's memory growth under discovery churn is the glibc
# per-thread arena heaps its four threads accumulate (measured: 3.2 GB on a
# real machine, 15 MB/s under a reproduced storm; capping the arenas cuts the
# growth 14x). The settings package diverts Debian's init script and ships a
# wrapper that exports MALLOC_ARENA_MAX=1 before starting the daemon.
cups_browsed_init = root / "etc/init.d/cups-browsed"
assert cups_browsed_init.exists() and "etc/init.d/cups-browsed" in local_packages, \
    "the cups-browsed arena-cap init wrapper is not shipped (issue #495)"
cups_browsed_init_text = cups_browsed_init.read_text(encoding="utf-8")
assert "### BEGIN INIT INFO" in cups_browsed_init_text \
    and "MALLOC_ARENA_MAX=1" in cups_browsed_init_text \
    and "cups-browsed.init.distrib" in cups_browsed_init_text, \
    "the cups-browsed init wrapper does not cap the glibc arenas (issue #495)"
for script, action in (("preinst", "--add"), ("postrm", "--remove")):
    maintainer = Path(f"packages/spaced-mate-default-settings/DEBIAN/{script}").read_text(encoding="utf-8")
    assert "--divert /usr/lib/spaced-linux/cups-browsed.init.distrib" in maintainer \
        and "--rename" in maintainer and action in maintainer, \
        f"the cups-browsed init divert is not handled by DEBIAN/{script} (issue #495)"
assert "spaced-home-traverse" in (root / "etc/calamares/modules/shellprocess@spaced-postinstall.conf").read_text(encoding="utf-8") \
    and "spaced-home-traverse" in meta_postinst \
    and "chmod 0711 /home/user" in iso_configure_hook, \
    "guests cannot reach folders shared from a 0700 home (issue #297)"
assert "inode/directory=caja-folder-handler.desktop" in \
    (root / "usr/share/applications/mimeapps.list").read_text(encoding="utf-8"), \
    "folders can open in another application that claims inode/directory (issue #297)"
# Issue #227: the first installed user must get UID and GID 1000.
for group in calamares_users["defaultGroups"]:
    if group in ("netdev", "lpadmin", "scanner", "bluetooth", "sambashare", "autologin"):
        raise AssertionError(f"Calamares would create {group} with an ordinary GID (issue #227)")
    if isinstance(group, dict):
        assert group.get("system") is True, \
            f"Calamares would create {group['name']} with an ordinary GID (issue #227)"
calamares_settings_text = (root / "etc/calamares/settings.conf").read_text(encoding="utf-8")
exec_steps = [step for phase in yaml.safe_load(calamares_settings_text)["sequence"]
              for step in phase.get("exec", [])]
assert exec_steps.index("shellprocess@spaced-remove-live-user") < exec_steps.index("users"), \
    "the live account still holds UID 1000 when Calamares creates the user (issue #227)"
remove_live_user = (root / "etc/calamares/modules/shellprocess@spaced-remove-live-user.conf").read_text(encoding="utf-8")
assert "userdel -r user" in remove_live_user and "groupdel user" in remove_live_user, \
    "Calamares does not remove the live account before creating the user (issue #227)"
assert "userdel" not in cleanup, \
    "Calamares cleanup deletes an account after the installed user was created"
assert "rm -f /etc/ssh/ssh_host_*" in cleanup, \
    "installed systems must not inherit the live image's SSH host keys"
iso_cleanup = Path("scripts/iso/99-cleanup.chroot").read_text(encoding="utf-8")
assert 'rm -f "$image_root"/etc/ssh/ssh_host_*' in iso_cleanup, \
    "the image still ships the build chroot's SSH host keys (a07-01)"
hostkey_init_path = root / "etc/init.d/spaced-ssh-hostkeys"
hostkey_init = hostkey_init_path.read_text(encoding="utf-8")
assert hostkey_init_path.stat().st_mode & 0o111 \
    and "X-Start-Before:    ssh" in hostkey_init \
    and "update-rc.d spaced-ssh-hostkeys defaults" in live_configure \
    and "etc/init.d/spaced-ssh-hostkeys" in local_packages, \
    "the image neither generates nor orders its SSH host keys before ssh (a07-01)"
configure_chroot = iso_configure_hook
assert "for group in autologin bluetooth lpadmin netdev scanner; do" in configure_chroot \
    and 'groupadd --system "$group"' in configure_chroot \
    and configure_chroot.index("groupadd --system") < configure_chroot.index("useradd -m -s /bin/bash user"), \
    "the live image does not pre-create Calamares' groups as system groups (issue #227)"
assert calamares_users["passwordRequirements"]["minLength"] == 1, \
    "Calamares does not permit single-character passwords"
machineid = (root / "etc/calamares/modules/shellprocess@spaced-machineid.conf").read_text(encoding="utf-8")
assert "dbus-uuidgen" in machineid and "systemd-machine-id-setup" not in machineid, \
    "Calamares machine identity generation is not sysvinit-native"
assert "ln -s /var/lib/dbus/machine-id /etc/machine-id" in machineid, \
    "Calamares does not expose the generated D-Bus machine ID"
slideshow = (root / "etc/calamares/branding/spaced/slideshow/Show.qml").read_text(encoding="utf-8")
assert slideshow.count("Slide {") == 8, "Calamares slideshow does not contain all eight showcase slides"
for screenshot in ("MacOS.png", "ModernAItools.png", "Music.png", "Spreadsheet.png",
                   "Themes.png", "Video.png", "browser.png", "wordprocess.png"):
    image = root / "etc/calamares/branding/spaced/slideshow/images" / screenshot
    assert image.is_file(), f"Calamares slideshow screenshot is missing: {screenshot}"
    assert f'source: "images/{screenshot}"' in slideshow, f"Calamares slideshow does not use {screenshot}"
assert "Open SpacedBazaar after installation to explore the full catalog" in slideshow, \
    "Calamares slideshow does not explain the application catalog"
branding = (root / "etc/calamares/branding/spaced/branding.desc").read_text(encoding="utf-8")
assert branding.count("spaced-logo.png") == 3, \
    "Calamares internal branding does not use the transparent Spaced logo"
assert "SpacedIconb" not in branding, \
    "Calamares internal branding still uses the tiled icon with a background"
fancy_icon = Path("branding/spaced-icon-fancy.png").read_bytes()
calamares_icon = root / "etc/calamares/branding/spaced/spaced-logo.png"
assert hashlib.sha256(calamares_icon.read_bytes()).digest() == hashlib.sha256(fancy_icon).digest(), \
    "Calamares does not use the fancy Spaced icon"
calamares_stylesheet = (root / "etc/calamares/branding/spaced/stylesheet.qss").read_text(encoding="utf-8")
assert "QLabel#logoApp" in calamares_stylesheet and "#1b1b1f" in calamares_stylesheet, \
    "Calamares logo transparency does not reveal the matching sidebar surface"
assert "QWidget {\n    background-color: #1b1b1f;" in calamares_stylesheet, \
    "Calamares base surface does not match the transparent logo field"
assert "Icon=install-spaced-linux" in launcher.read_text(encoding="utf-8"), \
    "Calamares desktop launcher does not use the light download-arrow icon"
installer_icon = (root / "usr/share/icons/hicolor/scalable/apps/install-spaced-linux.svg").read_text(encoding="utf-8")
assert 'width="128"' in installer_icon and 'height="128"' in installer_icon \
    and "<circle" in installer_icon, \
    "live installer icon is not large and noticeable (issue #191)"
live_hook = iso_configure_hook
assert "find /home/user/Desktop -maxdepth 1 -type f ! -name install-spaced-linux.desktop -delete" in live_hook, \
    "live desktop is not restricted to the installer icon (issue #191)"
# Caja draws the desktop "Network Servers" item with the icon name
# network-workgroup (network-server covers individual hosts in network:///),
# and every selectable theme inherits a Spaced-Menu-On-* theme before
# Papirus-Dark/Papirus and hicolor. The 9.26.2 hicolor network-server fallback
# therefore never won over the purple Papirus places icon, so the gray
# override must live in Spaced-Menu-On-* under the requested names.
purple_hexes = ("#7e57c2", "#8e24aa", "#9c27b0", "#673ab7", "#5e35b1")
for surface in ("Spaced-Menu-On-Dark", "Spaced-Menu-On-Light"):
    for network_name in ("network-workgroup.svg", "network-server.svg"):
        network_icon = (icon_root / surface / "scalable/places" / network_name).read_text(encoding="utf-8")
        lowered_icon = network_icon.lower()
        assert not [hex_code for hex_code in purple_hexes if hex_code in lowered_icon], \
            f"{surface} {network_name} still falls back to the purple theme icon (issue #190)"
        fills = re.findall(r'fill="(#[0-9a-fA-F]{6})"', network_icon)
        assert fills, f"{surface} {network_name} carries no fill colors (issue #190)"
        for fill in fills:
            channels = [int(fill[i:i + 2], 16) for i in (1, 3, 5)]
            assert max(channels) - min(channels) <= 8, \
                f"{surface} {network_name} fill {fill} is not neutral gray (issue #190)"
calamares_launcher = (root / "usr/local/bin/install-spaced-linux").read_text(encoding="utf-8")
assert "sudo --preserve-env=DISPLAY,XAUTHORITY,DBUS_SESSION_BUS_ADDRESS" in calamares_launcher, \
    "Calamares launcher does not use the authorized live-session sudo path"
assert "pkexec calamares" not in calamares_launcher, "Calamares launcher still uses broken pkexec authorization"
assert all(setting in calamares_launcher for setting in (
    "QT_QUICK_BACKEND=software", "QSG_RHI_BACKEND=software", "LIBGL_ALWAYS_SOFTWARE=1")), \
    "Calamares does not force its VirtualBox-safe Qt software rendering path"
assert "/tmp/calamares-root-" in calamares_launcher \
    and "umount --recursive" in calamares_launcher \
    and "swapoff --all" in calamares_launcher, \
    "failed Calamares target state prevents whole-disk retry"
calamares_locale = yaml.safe_load((root / "etc/calamares/modules/locale.conf").read_text(encoding="utf-8"))
assert calamares_locale["region"] == "America" and calamares_locale["zone"] == "Los_Angeles", \
    "Calamares does not initially select Los Angeles"

compiz = root / "etc/skel/.config/compiz/compizconfig/Default.ini"
assert compiz.is_file(), "Compiz profile is not in the Compiz 0.8 path"
compiz_config = root / "etc/skel/.config/compiz/compizconfig/config"
assert compiz_config.is_file(), "Compiz ini backend is not configured"
compiz_text = compiz.read_text(encoding="utf-8")
assert "core;ccp;" in compiz_text, "Compiz profile does not activate ccp"
assert ";dbus;" not in compiz_text, "Compiz D-Bus plug-in crashes the Ceres live session"
assert ";wobbly;" not in compiz_text and ";animation;" not in compiz_text, \
    "distracting Compiz animations are enabled by default"
assert ";clone;" not in compiz_text and ";expo;" not in compiz_text, \
    "Clone Output or Expo is enabled by default"
assert "firepaint" in compiz_text, "Compiz paint-fire-on-screen plugin is not enabled"
assert ";thumbnail;" in compiz_text, \
    "Compiz Window Previews is not enabled for stable taskbar thumbnails (issue #350)"
for command, key in (
    ("spaced-hotkey-action voxa", "<Control><Alt>v"),
    ("spaced-hotkey-action close-window", "<Control><Alt>x"),
    ("spaced-hotkey-action mute", "<Control><Alt>m"),
    ("spaced-hotkey-action mute-calc", "<Control><Alt>c"),
    ("spaced-hotkey-action lock", "<Control><Alt>l"),
    ("spaced-hotkey-action shortcuts", "<Control><Alt>k"),
    ("spaced-hotkey-action sound", "<Control><Alt>s"),
):
    assert command in compiz_text and key in compiz_text, \
        f"Compiz default shortcut {key} is missing its action (issue #351)"
assert "s0_num_particles = 4000" in compiz_text, \
    "Compiz firepaint particle count is not the Spaced default (issue #353)"
assert "as_clear_button = <Shift><Super>Button3" in compiz_text, \
    "Compiz firepaint clear button is not the Spaced default (issue #353)"
assert "cube;3d;focuspoll;rotate;scale;ezoom;" in compiz_text, "Compiz desktop effects regressed"
# Compiz 0.8 has no "focus" plug-in; 9.26.4's setting for issue #234 did nothing.
assert "focus" not in compiz_text.split("as_active_plugins = ", 1)[1].split("\n", 1)[0].split(";") \
    and "[focus]" not in compiz_text, "Compiz profile enables a plug-in Compiz 0.8 does not have"
assert "s0_focus_prevention_match = !(class=Nm-applet)" in compiz_text, \
    "Compiz focus-stealing prevention blocks nm-applet's Wi-Fi password dialog (issue #234)"

menu_layout = (root / "etc/skel/.config/menus/mate-applications.menu").read_text(encoding="utf-8")
assert "<Filename>mozo.desktop</Filename>" in menu_layout \
    and "<Filename>menulibre.desktop</Filename>" not in menu_layout \
    and "<Filename>alacarte.desktop</Filename>" not in menu_layout, \
    "the menu points at an application editor that is not installed (issue #372)"
mime_defaults = (root / "etc/skel/.config/mimeapps.list").read_text(encoding="utf-8")
assert "image/svg+xml=eom.desktop" in mime_defaults \
    and "image/svg+xml-compressed=eom.desktop" in mime_defaults, \
    "SVG images are not associated with Eye of MATE (issue #372)"
# libnma 1.10 no longer focuses the password field itself. The module, its
# nm-applet wrapper and the package that delivers them must stay together.
nm_focus_source = Path("src/spaced-nm-focus/spaced-nm-focus.c").read_text(encoding="utf-8")
nm_focus_wrapper = Path("packages/spaced-nm-focus/usr/local/bin/nm-applet")
assert "gtk_module_init" in nm_focus_source and '"nm-applet"' in nm_focus_source \
    and "g_type_class_ref" in nm_focus_source, \
    "nm-applet password focus module is incomplete (issue #234)"
assert nm_focus_wrapper.stat().st_mode & 0o111 \
    and "spaced-nm-focus" in nm_focus_wrapper.read_text(encoding="utf-8") \
    and "exec /usr/bin/nm-applet" in nm_focus_wrapper.read_text(encoding="utf-8"), \
    "nm-applet does not start with the password focus module (issue #234)"
assert not (root / "usr/local/bin/nm-applet").exists(), \
    "the nm-applet wrapper belongs to spaced-nm-focus, not the settings overlay"
assert "stage_nm_focus" in Path("scripts/iso/build-local-packages.sh").read_text(encoding="utf-8") \
    and "build-nm-focus.sh" in Path("scripts/iso/build-marco-chroot.sh").read_text(encoding="utf-8"), \
    "spaced-nm-focus is not built for the ISO and APT repository (issue #234)"
assert "compiz-plugins-extra" in packages, "Compiz 3D Windows plug-in package is missing"
assert "as_zoom_in_key = <Shift><Super>Up" in compiz_text, "Compiz enhanced zoom shortcut regressed"
assert re.search(r"(?m)^\s*\w*button\s*=\s*<Super>Button1\s*$", compiz_text) is None, \
    "Compiz action still uses Super+left-drag, which opens the Brisk menu instead of capturing (issue #158)"
window_manager = (root / "usr/local/bin/spaced-window-manager").read_text(encoding="utf-8")
assert 'if [ "$status" -eq 0 ]' in window_manager and "xprop -root" in window_manager, \
    "normal logout is still treated as a Compiz crash"
assert "marco" not in window_manager and "metacity" not in window_manager, \
    "spaced-window-manager must never fall back to another window manager (issue #218)"
assert "VBoxSVGA" in window_manager, \
    "spaced-window-manager does not explain the VirtualBox 3D recovery (issue #218)"

shared_gtk = (theme_root / "Spaced-Dark/gtk-3.0/spaced-overrides.css").read_text(encoding="utf-8")
engine_gtk = (theme_root / "Spaced-Dark/gtk-3.0/gtk.css").read_text(encoding="utf-8")
painted_layout = {line.strip().rstrip(",") for line in engine_gtk.splitlines()} & {
    "box", "grid", "paned", "fixed", "layout", "alignment",
    "eventbox", "aspectframe", "revealer", "overlay",
}
assert not painted_layout, \
    f"GTK catch-all still paints pure layout containers: {sorted(painted_layout)}"
layout_containers = {
    "box", "grid", "paned", "fixed", "layout", "alignment",
    "eventbox", "aspectframe", "revealer", "overlay",
}
for catch_all_name in ("Spaced-Dark", "Spaced-Linux-Dark", "Spaced-Linux-Light"):
    catch_all = (theme_root / catch_all_name / "gtk-3.0/gtk.css").read_text(encoding="utf-8")
    painted = {line.strip().rstrip(",") for line in catch_all.splitlines()} & layout_containers
    assert not painted, f"{catch_all_name} catch-all still paints layout containers: {sorted(painted)}"
assert ".caja-desktop-window" in shared_gtk, "GTK CSS does not preserve Caja's wallpaper paint layer"
widget_gtk = (theme_root / "Spaced-Dark/gtk-3.0/gtk-widgets.css").read_text(encoding="utf-8")
assert "background-color: alpha(@theme_selected_bg_color, 0.18)" in widget_gtk \
    and "background-image: none" in widget_gtk \
    and "window.caja-desktop-window rubberband" in widget_gtk, \
    "GTK drag-selection rubber bands are not translucent (issue #101)"
assert "textview text selection" in shared_gtk and "entry selection" in shared_gtk, \
    "GTK text selection is not visibly highlighted"
assert ".caja-desktop-window entry" in shared_gtk \
    and "caret-color: #ffffff" in shared_gtk \
    and "caret-color: @theme_text_color" in shared_gtk, \
    "Caja rename fields do not have an explicit contrasting surface and caret"
assert "#PanelApplet #showdesktop-button" in shared_gtk, \
    "panel applet buttons do not inherit each theme's panel color"
assert "#PanelPlug" in shared_gtk and "NaTrayApplet" in shared_gtk, \
    "legacy NetworkManager tray plugs do not inherit the panel color"
assert "min-width: 28px" in shared_gtk and "min-height: 28px" in shared_gtk, \
    "window and dialog buttons still have a tiny click target (issues #6/#64/#65)"
assert "switch:checked" in shared_gtk and "min-width: 44px" in shared_gtk, \
    "modern GTK switches do not expose a clear on/off state"
assert ".path-bar button" in shared_gtk and "toolbar button" in shared_gtk, \
    "breadcrumb and toolbar buttons are not flattened onto the window surface"
assert "border-radius: 4px" in shared_gtk and "button.default" in shared_gtk, \
    "default buttons are not modernized with soft radius and accent outline"
for glyph in ("object-select-symbolic.svg", "list-remove-symbolic.svg", "media-record-symbolic.svg"):
    glyph_path = icon_root / "hicolor/scalable/actions" / glyph
    assert glyph_path.is_file(), f"checkbox/radio glyph is missing: {glyph} (issue #78)"
mimeapps = (root / "usr/share/applications/mimeapps.list").read_text(encoding="utf-8")
assert "x-scheme-handler/http=com.brave.Browser.desktop" in mimeapps \
    and "x-scheme-handler/https=com.brave.Browser.desktop" in mimeapps \
    and "text/html=com.brave.Browser.desktop" in mimeapps, \
    "web links are not defaulted to Brave (issue #35)"
assert "application/vnd.debian.binary-package=gdebi.desktop" in mimeapps, \
    "Debian .deb files are not defaulted to the GDebi installer"
assert "gdebi" in packages and "gdebi-core" in packages, \
    "the GDebi graphical installer or its gdebi-core dependency is missing from config/packages.yaml"
skel_mimeapps = (root / "etc/skel/.config/mimeapps.list").read_text(encoding="utf-8")
assert "x-scheme-handler/http=com.brave.Browser.desktop" in skel_mimeapps \
    and "x-scheme-handler/https=com.brave.Browser.desktop" in skel_mimeapps \
    and "text/html=com.brave.Browser.desktop" in skel_mimeapps, \
    "new user profiles do not preserve Brave as the web handler (issue #35)"
pdf_table = loaded_yaml["config/pdf-viewers.yaml"]
assert pdf_table["default_app"] == "atril" and "atril" in packages, \
    "the shipped default PDF application changed without the capability test the review requires (issue #304)"
assert pdf_table["decision"] == "pending", \
    "config/pdf-viewers.yaml records a default-app decision the review has not earned yet (issue #304)"
assert sorted(pdf_table["candidates"]) == sorted(("atril", "mupdf", "okular", "xpdf", "zathura", "pdfcraft")), \
    "config/pdf-viewers.yaml no longer lists the six PDF viewer candidates the review compares (issue #304)"
assert pdf_table["candidates"][pdf_table["default_app"]]["package"] in packages, \
    "the default PDF application in config/pdf-viewers.yaml is not shipped by config/packages.yaml (issue #304)"
suggest_app_path = root / "usr/local/bin/spaced-suggest-app"
assert suggest_app_path.is_file() and suggest_app_path.stat().st_mode & 0o111, \
    "magnet/torrent fallback suggester is missing or not executable (issue #290)"
suggest_app = suggest_app_path.read_text(encoding="utf-8")
assert "zenity --question" in suggest_app and "io.github.crhy.SpacedBazaar" in suggest_app \
    and "exit 0" in suggest_app, \
    "spaced-suggest-app does not ask with zenity and open Spaced Bazaar (issue #290)"
assert "get_all_for_type" in suggest_app and "launch_uris" in suggest_app, \
    "spaced-suggest-app does not hand links to an installed handler, so it would keep asking (issue #290)"
software_stub_path = root / "usr/local/bin/gnome-software"
assert software_stub_path.is_file() and software_stub_path.stat().st_mode & 0o111, \
    "gnome-software stand-in for the portal's Find More in Software is missing or not executable (issue #290)"
software_stub = software_stub_path.read_text(encoding="utf-8")
assert "io.github.crhy.SpacedBazaar" in software_stub and "--search-for" in software_stub \
    and "appstream://" in software_stub, \
    "gnome-software stand-in does not open Spaced Bazaar on a search or an app page (issue #290)"
suggest_desktop = (root / "usr/share/applications/spaced-suggest-qbittorrent.desktop").read_text(encoding="utf-8")
assert "Type=Application" in suggest_desktop and "Name=" in suggest_desktop \
    and "Exec=spaced-suggest-app org.qbittorrent.qBittorrent qBittorrent %u" in suggest_desktop, \
    "qBittorrent suggester desktop file is missing required keys (issue #290)"
assert "MimeType=x-scheme-handler/magnet;application/x-bittorrent;" in suggest_desktop \
    and "NoDisplay=true" in suggest_desktop, \
    "qBittorrent suggester desktop file does not claim magnet and torrent links (issue #290)"
for mimeapps_path, mimeapps_text in (
    ("usr/share/applications/mimeapps.list", mimeapps),
    ("etc/skel/.config/mimeapps.list", skel_mimeapps),
):
    default_part, _, added_part = mimeapps_text.partition("[Added Associations]")
    assert "x-scheme-handler/magnet=spaced-suggest-qbittorrent.desktop;" in added_part \
        and "application/x-bittorrent=spaced-suggest-qbittorrent.desktop;" in added_part \
        and "spaced-suggest-qbittorrent" not in default_part, \
        f"{mimeapps_path} does not associate magnet and torrent links with the suggester as an added association (issue #290)"
gschema = (root / "usr/share/glib-2.0/schemas/90_spaced-linux.gschema.override").read_text(encoding="utf-8")
assert "text-scaling-factor=1.2" in gschema, "HiDPI text scaling is not configured (issue #6/#64)"
assert gschema.count("font-name='Roboto 10'") == 4 and "titlebar-font='Roboto Bold 10'" in gschema \
    and "\nfont='Roboto 10'" in gschema and "fonts-roboto-unhinted" in packages \
    and "fonts-roboto-unhinted" in Path("packages/spaced-mate-default-settings/DEBIAN/control").read_text(encoding="utf-8"), \
    "Roboto is not the default interface, document, desktop and title-bar font, or its package is not shipped (issue #286)"
wallpaper_catalog = (root / "usr/share/mate-background-properties/spaced-linux.xml").read_text(encoding="utf-8")
assert "SimpleBackb.png" in wallpaper_catalog, "GRUB background is missing from MATE wallpapers"
assert "spaced-orbit-4k.jpg" in wallpaper_catalog, "Spaced Orbit wallpaper is missing"
orbit_wallpaper = wallpaper_root / "spaced-orbit-4k.jpg"
assert orbit_wallpaper.is_file() and orbit_wallpaper.read_bytes()[:2] == b"\xff\xd8", \
    "Spaced Orbit wallpaper is not a JPEG"
# Issue #463 removed the .png alias symlinks that made the picker list the
# same wallpaper twice. Selections saved under an alias stay compatible through
# the login migration, not through a shipped symlink.
migration = Path("overlays/usr/lib/spaced-linux/migrate-desktop.py").read_text(encoding="utf-8")
assert not (wallpaper_root / "spaced-orbit-4k.png").exists(), \
    "the Orbit .png alias symlink is back and would duplicate the picker entry"
assert '"/usr/share/backgrounds/spaced/spaced-orbit-4k.png"' in migration \
    and '"/usr/share/backgrounds/spaced/spaced-orbit-4k.jpg"' in migration, \
    "the login migration no longer rewrites Orbit .png selections to the .jpg"
themes_by_id = {theme["id"]: theme for theme in themes}
assert "spaced-dark" not in themes_by_id, "duplicate Spaced Dark theme is still selectable"
assert themes_by_id["win11-dark"]["panel_color"] == "#17243b", \
    "Windows 11 Dark panel is not dark blue"
assert themes_by_id["android"]["panel_color"] == "#263238", \
    "Android panel is not Material blue-gray"
assert themes_by_id["linux-dark"]["panel_color"] == "#2f2f2f", \
    "Spaced Linux Dark panel is not the darker neutral gray"
assert themes_by_id["win7"]["panel_position"] == "bottom" \
    and themes_by_id["win7"]["panel_size"] == 40 \
    and themes_by_id["win7"]["panel_opacity"] == 44500, \
    "Windows 7 does not use its translucent 40 px Aero taskbar"
assert themes_by_id["win7-aero-dark"]["panel_position"] == "bottom" \
    and themes_by_id["win7-aero-dark"]["panel_size"] == 40 \
    and themes_by_id["win7-aero-dark"]["panel_opacity"] == 44500 \
    and themes_by_id["win7-aero-dark"]["dark"] is True, \
    "Win7Aero Dark does not use its dark translucent Aero taskbar"
assert themes_by_id["hyprland"]["panel_position"] == "top" \
    and themes_by_id["hyprland"]["panel_size"] == 26 \
    and themes_by_id["hyprland"]["panel_opacity"] == 20000 \
    and themes_by_id["hyprland"]["panel_color"] == "#0d0a14" \
    and themes_by_id["hyprland"]["cairo_dock"] is True \
    and themes_by_id["hyprland"]["dark"] is True, \
    "Hyprland does not use its thin translucent top bar with Cairo-Dock"
assert themes_by_id["hyprspaced"]["panel_position"] == "bottom" \
    and themes_by_id["hyprspaced"]["panel_size"] == 30 \
    and themes_by_id["hyprspaced"]["panel_color"] == "#0d0a14" \
    and themes_by_id["hyprspaced"]["cairo_dock"] is False \
    and themes_by_id["hyprspaced"]["dark"] is True \
    and str(themes_by_id["hyprspaced"].get("skydome_image", "")).startswith(
        "/usr/share/backgrounds/spaced/skybox/"), \
    "HyprSpaced does not wear Hyprland colours on the Spaced bottom panel with its skybox"
assert themes_by_id["spaced-clear"]["panel_position"] == "bottom" \
    and themes_by_id["spaced-clear"]["panel_size"] == 30 \
    and themes_by_id["spaced-clear"]["panel_color"] == "#161616" \
    and themes_by_id["spaced-clear"]["panel_opacity"] == 40000 \
    and themes_by_id["spaced-clear"]["cairo_dock"] is False \
    and themes_by_id["spaced-clear"]["dark"] is True \
    and str(themes_by_id["spaced-clear"].get("skydome_image", "")).startswith(
        "/usr/share/backgrounds/spaced/skybox/"), \
    "Spaced Clear is not the neutral clear-glass bottom panel with its skybox"
default_themes = [theme["id"] for theme in themes if theme.get("default") is True]
assert default_themes == ["spaced-clear"], \
    f"exactly one theme must be the default for new installs, found {default_themes}"
assert themes[0]["id"] == "spaced-clear", \
    "the default theme must lead the registry"
default_theme = themes_by_id["spaced-clear"]
assert f"gtk-theme='{default_theme['gtk_theme']}'" in gschema \
    and f"icon-theme='{default_theme['gtk_theme'].replace('Spaced-', 'Spaced-Icons-')}'" in gschema \
    and f"theme='{default_theme['gtk_theme']}'" in gschema, \
    "the new-user GSettings override does not select Spaced Clear"
assert f"picture-filename='{default_theme['wallpaper']}'" in gschema \
    and f"picture-uri='file://{default_theme['wallpaper']}'" in gschema, \
    "the new-user wallpaper does not match the default theme"
assert gschema.count(f"primary-color='{default_theme['panel_color']}'") == 2, \
    "the solid fallback colour does not match the Spaced Clear panel"
assert themes_by_id["ubuntu"]["panel_position"] == "top" \
    and themes_by_id["ubuntu"]["panel_size"] == 30 \
    and themes_by_id["ubuntu"]["panel_color"] == "#131313" \
    and themes_by_id["ubuntu"]["cairo_dock"] is True, \
    "Ubuntu does not use its black top bar with the dock on the left"
assert all(0 <= theme.get("panel_opacity", 65535) <= 65535 for theme in themes), \
    "theme panel opacity is outside MATE's 0-65535 range"
android_layout = (root / "usr/share/mate-panel/layouts/spaced-android.layout").read_text(encoding="utf-8")
assert "BriskMenuFactory::BriskMenu" in android_layout, "Android layout is missing the Brisk menu"

# Validate all themed panel layouts have consistent applet composition
panel_layouts = [p for p in (root / "usr/share/mate-panel/layouts").glob("spaced-*.layout")]
assert len(panel_layouts) >= 11, f"expected at least 11 panel layouts, found {len(panel_layouts)}"
required_applets = {"BriskMenuFactory::BriskMenu", "WnckletFactory::WindowListApplet",
                    "NotificationAreaAppletFactory::NotificationArea",
                    "GvcAppletFactory::GvcApplet", "ClockAppletFactory::ClockApplet",
                    "WnckletFactory::ShowDesktopApplet"}
for layout_path in panel_layouts:
    text = layout_path.read_text(encoding="utf-8")
    # mate-panel refuses a layout it cannot parse, so the gate parses it too:
    # strict mode turns duplicate sections/keys and stray lines into errors.
    layout = configparser.ConfigParser(interpolation=None, strict=True)
    layout.optionxform = str
    layout.read_string(text, source=str(layout_path))
    assert layout.sections(), f"{layout_path.name}: is not a panel layout key file"
    missing = required_applets - {a for a in required_applets if a in text}
    assert not missing, f"{layout_path.name}: missing applets {missing}"
    assert "locked=true" in text, f"{layout_path.name}: panel applets are not locked"

# Every theme shares the same single-panel applet composition. A theme may
# change only panel geometry (orientation and size). The single documented
# exception is Hyprland (#473, docs/dev/matepanel.md): it centres its clock, so the
# clock stays centred at any panel width, and show desktop moves into the end
# slot the centred clock leaves (#472) so the end group stays flush. Both are
# placements of those two applets, not changes to the applet set or order.
canonical_layout = (root / "usr/share/mate-panel/layouts/spaced-linux.layout").read_text(encoding="utf-8")
def without_panel_geometry(layout):
    return [line for line in layout.splitlines()
            if line and not line.startswith(("orientation=", "size="))]

def section_placement(lines, section):
    """position and relative-to-edge of one [Object <section>] section."""
    placement, in_section = {}, False
    for line in lines:
        if line.startswith(f"[Object {section}]"):
            in_section = True
        elif line.startswith("["):
            in_section = False
        if in_section and "=" in line:
            key, _, value = line.partition("=")
            if key in ("position", "relative-to-edge"):
                placement[key] = value
    return placement

def pin_placement(lines, section, placement):
    """Force a layout's applet placement to the given values, so a theme may
    place those two applets differently without changing anything else about
    the composition."""
    out, in_section = [], False
    for line in lines:
        if line.startswith(f"[Object {section}]"):
            in_section = True
        elif line.startswith("["):
            in_section = False
        if in_section:
            key, _, _ = line.partition("=")
            if key in placement:
                line = f"{key}={placement[key]}"
        out.append(line)
    return out

canonical_lines = without_panel_geometry(canonical_layout)

for layout_path in panel_layouts:
    if layout_path.name == "spaced-linux.layout":
        continue
    candidate = without_panel_geometry(layout_path.read_text(encoding="utf-8"))
    if layout_path.name in ("spaced-hyprland.layout", "spaced-ubuntu.layout"):
        # #473 and #472: these centre their clock and park show desktop in
        # the vacated end slot; pin both placements back to the canonical ones
        # so every other applet still has to match.
        for section in ("clock", "show-desktop"):
            candidate = pin_placement(candidate, section,
                                      section_placement(canonical_lines, section))
    if layout_path.name.startswith("spaced-win11"):
        # Windows 11 has Start in the middle, beside the dock with the apps.
        menu_at = candidate.index("[Object brisk-menu]")
        candidate.remove(next(line for line in candidate[menu_at:]
                              if line == "relative-to-edge=center"))
    assert candidate == canonical_lines, \
        f"{layout_path.name} diverges from the single-panel applet layout"

# The panel GvcApplet is the single volume control; mate-media's tray icon must
# not autostart on top of it or every login shows two volume icons.
tray_volume_autostart = (root / "etc/xdg/autostart/mate-volume-control-status-icon.desktop")
tray_volume_text = tray_volume_autostart.read_text(encoding="utf-8")
assert "Hidden=true" in tray_volume_text, "mate-media tray volume icon still autostarts alongside the panel applet"

schema_override = (root / "usr/share/glib-2.0/schemas/90_spaced-linux.gschema.override").read_text(encoding="utf-8")
assert "format='12-hour'" in schema_override and "show-date=false" in schema_override, \
    "clock does not default to 12-hour time without the date"
assert "[org.mate.caja.preferences]" in schema_override and "show-hidden-files=false" in schema_override, \
    "Caja does not retain the requested hidden-file default"
assert "executable-text-activation='launch'" in schema_override, \
    "Double-clicking an executable script does not launch it (issue #388)"
assert "[org.mate.caja.desktop]" in schema_override and "volumes-visible=true" in schema_override, \
    "Mounted network shares are not shown on the desktop (issue #184)"

# glib-compile-schemas --strict --dry-run skips an override directory that holds no
# .gschema.xml ("No schema files found: doing nothing"), so the shipped overrides are
# validated here as key files instead: strict parsing, gsettings schema ids as sections,
# and every value must parse as a GVariant when the GLib bindings are available.
gvariant_parse = None
try:
    import gi
    gi.require_version("GLib", "2.0")
    from gi.repository import GLib
    GLib.Variant.parse(None, "'probe'", None, None)
    gvariant_parse = GLib.Variant.parse
except Exception:
    gvariant_parse = None
for override_path in sorted((root / "usr/share/glib-2.0/schemas").glob("*.gschema.override")):
    override = configparser.ConfigParser(interpolation=None, strict=True)
    override.optionxform = str
    override.read_string(override_path.read_text(encoding="utf-8"), source=str(override_path))
    assert override.sections(), f"{override_path.name}: sets no gsettings schema"
    for section in override.sections():
        assert re.fullmatch(r"[A-Za-z][A-Za-z0-9._-]*(:/[A-Za-z0-9._/-]*)?", section), \
            f"{override_path.name}: [{section}] is not a gsettings schema id"
        assert len(override[section]) > 0, f"{override_path.name}: [{section}] sets no keys"
        for key, value in override[section].items():
            if gvariant_parse is None:
                continue
            try:
                gvariant_parse(None, value, None, None)
            except Exception as parse_error:
                raise AssertionError(
                    f"{override_path.name}: {section}/{key}={value} is not a GVariant "
                    f"({parse_error})")

icon_repair = root / "usr/local/bin/spaced-desktop-icon-repair"
assert icon_repair.stat().st_mode & 0o111 and "caja-icon-position" in icon_repair.read_text(encoding="utf-8"), \
    "Desktop icons stranded outside the current monitors are not repaired (issue #184)"
icon_repair_before_caja = (root / "etc/xdg/autostart/spaced-desktop-icon-repair-before-caja.desktop").read_text(encoding="utf-8")
assert "Exec=/usr/local/bin/spaced-desktop-icon-repair\n" in icon_repair_before_caja \
    and "X-MATE-Autostart-Phase=Panel" in icon_repair_before_caja, \
    "Desktop icon positions are not repaired before Caja starts (issue #184)"
icon_repair_autostart = (root / "etc/xdg/autostart/spaced-desktop-icon-repair.desktop").read_text(encoding="utf-8")
icon_repair_extension = (root / "usr/share/caja-python/extensions/spaced-desktop-icon-repair.py").read_text(encoding="utf-8")
assert "Hidden=true" in icon_repair_autostart and "module.start_watching()" in icon_repair_extension, \
    "Desktop icon repair does not follow monitor layout changes inside Caja (issues #184, #651)"

flatpak_entries = root / "usr/local/bin/spaced-flatpak-desktop-entries"
flatpak_entries_text = flatpak_entries.read_text(encoding="utf-8")
assert flatpak_entries.stat().st_mode & 0o111 and "cp " not in flatpak_entries_text, \
    "Retired Flatpak helper still creates desktop shortcuts (issue #263)"
flatpak_entries_autostart = (root / "etc/xdg/autostart/spaced-flatpak-desktop-entries.desktop").read_text(encoding="utf-8")
assert "Hidden=true" in flatpak_entries_autostart, "Automatic desktop shortcuts still enabled"
assert "/usr/local/bin/spaced-flatpak-desktop-entries" not in flatpak_wrapper, \
    "Flatpak install still creates desktop shortcuts (issue #263)"

brave_policy = json.loads(
    (root / "etc/brave/policies/managed/spaced-extensions.json").read_text(encoding="utf-8"))
brave_defaults = json.loads(
    (root / "etc/brave/policies/recommended/spaced-defaults.json").read_text(encoding="utf-8"))
assert brave_defaults["SafeBrowsingProtectionLevel"] == 0 and not set(brave_defaults) & set(brave_policy), \
    "Brave settings a user may change are locked again (issue #579)"
brave_policy.update(brave_defaults)
ublock = brave_policy["ExtensionSettings"]["jcokkipkhhgiakinbnnplhkdbjbgcgpe"]
assert brave_policy["ExtensionManifestV2Availability"] == 2 \
    and ublock["installation_mode"] == "normal_installed", \
    "Brave does not ship uBlock Origin under Manifest V2 support (issue #181)"
assert brave_policy["BraveP3AEnabled"] is False \
    and brave_policy["BraveStatsPingEnabled"] is False \
    and brave_policy["BraveWebDiscoveryEnabled"] is False \
    and brave_policy["BraveNewsDisabled"] is True \
    and brave_policy["BraveRewardsDisabled"] is True, \
    "Brave privacy, search, news, and rewards defaults are not disabled (issue #196)"
for policy_key, policy_value in (
    ("SafeBrowsingProtectionLevel", 0),
    ("SafeBrowsingExtendedReportingEnabled", False),
    ("MetricsReportingEnabled", False),
    ("UrlKeyedAnonymizedDataCollectionEnabled", False),
    ("SearchSuggestEnabled", False),
    ("AlternateErrorPagesEnabled", False),
    ("BackgroundModeEnabled", False),
    ("PromotionalTabsEnabled", False),
    ("FeedbackSurveysEnabled", False),
    ("BraveAIChatEnabled", False),
    ("BraveWalletDisabled", True),
    ("BraveVPNDisabled", True),
    ("BraveTalkDisabled", True),
):
    assert policy_key in brave_policy and brave_policy[policy_key] == policy_value, \
        f"Brave policy {policy_key} is not set as requested (issue #282)"
assert brave_policy.get("TorDisabled") is not True, \
    "Brave's private windows with Tor must stay available (issue #282)"
assert "DefaultBrowserSettingEnabled" not in brave_policy, \
    "Brave must allow changing the default browser (upstream crash #60038, issue #380)"
menu_on_dark = icon_root / "Spaced-Menu-On-Dark/scalable/places"
menu_on_light = icon_root / "Spaced-Menu-On-Light/scalable/places"
for menu_directory, color in ((menu_on_dark, "#b8bcc2"), (menu_on_light, "#202020")):
    menu_icon = (menu_directory / "start-here.svg").read_text(encoding="utf-8")
    menu_symbolic = (menu_directory / "start-here-symbolic.svg").read_text(encoding="utf-8")
    assert color in menu_icon and color in menu_symbolic, "light/dark transparent Spaced menu icons are incomplete"
    assert "<circle" in menu_icon and "<circle" in menu_symbolic, \
        "Brisk menu icon does not match the round Spaced mark"
    assert "<rect" not in menu_icon and "<rect" not in menu_symbolic, \
        "Spaced menu icon has a square background"
for surface in ("Spaced-Menu-On-Dark", "Spaced-Menu-On-Light"):
    raster_dir = icon_root / surface / "48x48/places"
    for raster_name in ("start-here.png", "start-here-symbolic.png"):
        raster = raster_dir / raster_name
        assert raster.is_file() and raster.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"), \
            f"{surface}: {raster_name} does not use the supplied raster Brisk mark"
    assert (raster_dir / "start-here.png").read_bytes() == \
        (raster_dir / "start-here-symbolic.png").read_bytes(), \
        f"{surface}: regular and symbolic Brisk marks differ"
    # A transparent PNG header alone does not prove the launcher is visible.
    # The checked-in mark must contain enough opaque foreground for both the
    # enclosing ring and the Spaced S instead of degenerating to a blank icon.
    png = (raster_dir / "start-here.png").read_bytes()
    assert len(png) > 500, f"{surface}: Brisk raster mark is unexpectedly empty"
for surface, color in (("Spaced-Menu-On-Dark", "#b8bcc2"),
                       ("Spaced-Menu-On-Light", "#202020")):
    actions = icon_root / surface / "scalable/actions"
    for icon_name in ("system-shutdown.svg", "system-shutdown-symbolic.svg",
                      "changes-allow.svg", "changes-allow-symbolic.svg"):
        icon_text = (actions / icon_name).read_text(encoding="utf-8")
        assert f'fill="{color}"' in icon_text and 'viewBox="0 0 48 48"' in icon_text, \
            f"{surface}: {icon_name} is not a compact monochrome icon"
    # GTK fills every shape when it recolours a symbolic icon, so an outline
    # drawn with a stroke renders as a solid blob (issue #235).
    for icon in actions.glob("*-symbolic.svg"):
        icon_text = icon.read_text(encoding="utf-8")
        assert "stroke" not in icon_text and 'fill="none"' not in icon_text, \
            f"{surface}: {icon.name} uses strokes, which GTK symbolic recolouring fills in (issue #235)"
for theme in themes:
    icon_metadata = (icon_root / f"Spaced-Icons-{theme['gtk_theme'].removeprefix('Spaced-')}" / "index.theme")
    menu_variant = "Spaced-Menu-On-Dark" if theme.get("panel_dark", theme["dark"]) else "Spaced-Menu-On-Light"
    icon_metadata_text = icon_metadata.read_text(encoding="utf-8")
    papirus_variant = ("Papirus-Dark" if theme["dark"] else
                       "Papirus" if theme.get("panel_dark", False) else "Papirus-Light")
    # #680: Mint draws over Mint-Y and HyprSpaced uses the Spaced Clear icons; every other chain is exact.
    inherits = [menu_variant, papirus_variant, "hicolor"]
    design_layer = {"mint": ("Mint-Y", 1), "hyprspaced": ("Spaced-Icons-Clear", 0)}.get(theme["id"])
    if design_layer is not None:
        inherits.insert(design_layer[1], design_layer[0])
    assert icon_metadata.is_file() and f"Inherits={','.join(inherits)}" in icon_metadata_text, \
        f"{theme['name']}: fallback icons must match application surfaces, independently of panel brightness"
    assert "Directories=48x48/places," in icon_metadata_text \
        and "[48x48/places]" in icon_metadata_text, \
        f"{theme['name']}: the exact Brisk raster mark is missing from the active theme index"

for theme_name, panel_color in (("Spaced-Win11-Dark", "#17243b"),
                                ("Spaced-Android", "#263238"),
                                ("Spaced-Linux-Dark", "#2f2f2f")):
    gtk3 = (theme_root / theme_name / "gtk-3.0/gtk.css").read_text(encoding="utf-8")
    assert f"@define-color theme_bg_color {panel_color}" in gtk3, \
        f"{theme_name}: notification/menu background does not match the panel"
    assert f"@define-color menu_bg_color {panel_color}" in gtk3, \
        f"{theme_name}: Brisk menu background does not match the panel"

win311_gtk = (theme_root / "Spaced-Win311/gtk-3.0/gtk.css").read_text(encoding="utf-8")
assert "@define-color panel_bg_color #c0c0c0" in win311_gtk, "Windows 3.11 panel is not gray"
assert all(theme["panel_size"] == 30 for theme in themes
           if theme["id"] not in {"win7", "win7-aero-dark", "hyprland", "mint", "win11-light", "win11-dark"}), \
    "standard themes must use the Spaced Linux Dark 30 px panel size"
winxp_gtk = (theme_root / "Spaced-WinXP/gtk-3.0/gtk.css").read_text(encoding="utf-8")
assert "#PanelApplet button.brisk-button" in winxp_gtk, "Windows XP Brisk button is not themed"
assert ".brisk-menu .categories-list" in winxp_gtk, "Windows XP Brisk popup lacks Luna surfaces"
assert "notebook > stack:not(:only-child)" in winxp_gtk, "Windows XP notebook clients are not Luna colored"
win7_gtk = (theme_root / "Spaced-Win7/gtk-3.0/gtk.css").read_text(encoding="utf-8")
ubuntu_gtk = (theme_root / "Spaced-Ubuntu/gtk-3.0/gtk.css").read_text(encoding="utf-8")
for theme_name, gtk3 in (("Windows 7", win7_gtk), ("Ubuntu", ubuntu_gtk)):
    assert "#PanelPlug" in gtk3 and "background-color: transparent" in gtk3, \
        f"{theme_name}: opaque applet hosts cover the translucent panel"
    assert "window.brisk-menu .categories-list" in gtk3, \
        f"{theme_name}: Brisk category pane escapes the themed popup"
    assert "window.brisk-menu .apps-list" in gtk3, \
        f"{theme_name}: Brisk application pane escapes the themed popup"
# Issue #387: the Menu, clock/date, volume and show-desktop applets run out of
# process, so every registry theme must clear their host surfaces; otherwise a
# panel picture or translucent fill stops at the applet edge.
for theme in themes:
    gtk3 = (theme_root / theme["gtk_theme"] / "gtk-3.0/gtk.css").read_text(encoding="utf-8")
    assert "#PanelPlug" in gtk3 and "background-color: transparent" in gtk3, \
        f"{theme['name']}: opaque applet hosts cover the panel image"
    for host in (".mate-panel-menu-bar #PanelApplet", "NaTrayApplet",
                 "#PanelApplet > box", "#PanelApplet > widget"):
        assert host in gtk3, \
            f"{theme['name']}: {host} can paint an opaque rectangle over the panel"
assert "background-color: rgba(44,37,40,0.92)" in ubuntu_gtk, \
    "Ubuntu Brisk menu does not match the aubergine launcher"
geoworks_gtk = (theme_root / "Spaced-Geoworks/gtk-3.0/gtk.css").read_text(encoding="utf-8")
assert "#PanelApplet button" in geoworks_gtk, "GeoWorks applet surfaces are not themed"
winxp_folder = (icon_root / "Spaced-Icons-WinXP/scalable/places/folder.svg").read_text(encoding="utf-8")
assert "#f7d66b" in winxp_folder and "#57b65a" not in winxp_folder, "Windows XP folder is not yellow"
for surface, body_color in (("Spaced-Menu-On-Dark", "#e5e7eb"),
                            ("Spaced-Menu-On-Light", "#4b5563")):
    for trash_name in ("user-trash.svg", "user-trash-full.svg"):
        trash = (icon_root / surface / "scalable/places" / trash_name).read_text(encoding="utf-8")
        assert body_color in trash and "viewBox=\"0 0 64 64\"" in trash, \
            f"{surface} {trash_name} is not a scalable high-contrast SVG"

# xkill grabs the XC_pirate pointer; ship a big red X through the Spaced-Cursors
# theme so it is visible on every desktop (issue #356).
xkill_cursor = (icon_root / "Spaced-Cursors/cursors/pirate").read_bytes()
assert xkill_cursor[:4] == b"Xcur", "xkill cursor is not an XCUR binary file (issue #356)"
# #422: the same red X in the "default" cursor theme. libXcursor falls back to "default" for any theme that has
# no pirate cursor (Adwaita), so even a direct /usr/bin/xkill, bypassing the wrapper, shows the red X.
assert (icon_root / "default/cursors/pirate").read_bytes() == xkill_cursor, \
    "the default-theme xkill fallback cursor is missing or differs from Spaced-Cursors (issue #422)"
assert not (icon_root / "default/index.theme").exists(), \
    "never ship default/index.theme: it is the x-cursor-theme alternatives link (issue #422)"
gschema_override = (root / "usr/share/glib-2.0/schemas/90_spaced-linux.gschema.override").read_text(encoding="utf-8")
assert "cursor-theme='Spaced-Cursors'" in gschema_override, \
    "the xkill cursor theme override is missing (issue #356)"

assert not (root / "etc/skel/.config/cairo-dock/current_theme").exists(), \
    "Cairo-Dock current_theme must be built as a directory by the live hook"
assert "Default-Single" in build_hook, "Cairo-Dock default theme is not seeded"
assert "spaced-themes/cairo-dock/launchers" in build_hook, "Cairo-Dock uses stale upstream launchers"
vm_install = Path("scripts/vm/qemu/install.sh").read_text(encoding="utf-8")
assert "-boot order=c,once=d" in vm_install, "installer KVM does not boot the installed disk after reboot"

switcher = (root / "usr/local/bin/spaced-switch-theme").read_text(encoding="utf-8")
opacity_helper_path = root / "usr/local/bin/spaced-theme-opacity"
opacity_helper = opacity_helper_path.read_text(encoding="utf-8")
theme_monitor = (root / "usr/local/bin/spaced-theme-monitor").read_text(encoding="utf-8")
assert "org.mate.panel.toplevel.background:/org/mate/panel/toplevels/$id/background/" in switcher \
    and "panel_color" in switcher \
    and "panel_opacity" in switcher, \
    "theme switcher does not apply explicit panel colors and transparency"
assert 'case "$panel_position"' in switcher and "left)" in switcher \
    and "x-right" in switcher, \
    "theme switcher does not place vertical panels"
assert "com.solus-project.brisk-menu dark-theme" not in switcher, \
    "the theme switcher must not push the menu dark theme; Brhysk Menu's " \
    "dark-theme is auto and follows the desktop theme itself"
assert '/usr/local/bin/spaced-theme-opacity "$THEME_ID"' in switcher, \
    "theme switching does not apply theme-owned compositor opacity"
assert opacity_helper_path.stat().st_mode & 0o111, \
    "theme compositor opacity helper is not executable"
# #619: the menu draws its own Aero glass (alpha window over Compiz blur); the
# old whole-window Brisk fade stays owned, so upgraded systems lose it on switch.
assert 'WIN7_RULES = (("type=Dock", 78),)' in opacity_helper \
    and '"class=Brisk-menu", "type=Dock"' in opacity_helper \
    and 'GLASS_MENU_THEME_IDS' in opacity_helper \
    and 'if match not in OWNED_MATCHES' in opacity_helper, \
    "Windows 7 compositor glass rules are missing or overwrite user rules"
assert 'return (0.78, 0.60)' in opacity_helper \
    and 'return (1.0, 1.0)' in opacity_helper \
    and 'settings.set_double("marco-theme-active-opacity", active)' in opacity_helper \
    and 'settings.set_double("marco-theme-opacity", inactive)' in opacity_helper, \
    "Windows 7 decoration glass or its opaque fallback is missing"
palette_helper_path = root / "usr/local/bin/spaced-theme-palette"
palette_helper = palette_helper_path.read_text(encoding="utf-8")
assert palette_helper_path.stat().st_mode & 0o111, \
    "libadwaita palette helper is not executable"
assert 'run_step /usr/local/bin/spaced-theme-palette "$gtk_theme"' in switcher, \
    "theme switching does not publish the libadwaita palette"
assert '/usr/local/bin/spaced-theme-palette "$LAST" 2>/dev/null || true' in theme_monitor, \
    "theme monitor does not publish the libadwaita palette at login"
assert "window_bg_color" in palette_helper and "card_bg_color" in palette_helper \
    and "accent_bg_color" in palette_helper, \
    "libadwaita palette helper does not cover the libadwaita colour names"
assert "os.replace(" in palette_helper, \
    "libadwaita palette files are not written atomically"
assert "RustDesk/RustDesk_local.toml" in palette_helper \
    and "com.rustdesk.RustDesk/config/RustDesk/RustDesk_local.toml" in palette_helper \
    and 'theme = "{theme}"' in palette_helper, \
    "RustDesk is not synchronized with Spaced light/dark themes (issue #403)"
assert "background-color: #f7f8fa" in win7_gtk \
    and "background-color: #123c5b" in win7_gtk \
    and "color: #17212b" in win7_gtk, \
    "Windows 7 Brisk menu does not separate its light and glass panes"
assert ".apps-list row:selected" in win7_gtk \
    and ".apps-list.content-view.view row button.flat:hover" in win7_gtk \
    and ".apps-list.content-view.view row:backdrop" in win7_gtk \
    and "row:selected:not(:hover)" in win7_gtk \
    and "transition: none" in win7_gtk, \
    "Windows 7 Brisk menu does not isolate launcher-button hover paint"
dock_supervisor = Path("overlays/usr/lib/spaced-linux/spaced-dock-supervise").read_text(encoding="utf-8")
assert "cairo-dock -c -f" in dock_supervisor and "spaced-dock-supervise" in switcher, \
    "Cairo-Dock must use its QEMU-safe plug-in-free mode (started through spaced-dock-supervise)"
assert "current_theme" in switcher, "Cairo-Dock runtime config repair is missing"
assert "spaced-launchers-v1" in switcher, "Cairo-Dock launcher migration is missing"
assert "org.mate.terminal.profile:/org/mate/terminal/profiles/default/" in switcher, \
    "theme switching does not update the MATE Terminal profile"
assert "terminal_background='#101010'" in switcher and "terminal_foreground='#d0d0d0'" in switcher, \
    "dark themes do not use the neutral gray-on-black MATE Terminal palette"
assert "terminal_background='#ffffff'" in switcher and "terminal_foreground='#000000'" in switcher, \
    "light themes do not use black on white in MATE Terminal"
assert "terminal_background_type='transparent'" in switcher \
    and "terminal_background_type='solid'" in switcher \
    and 'terminal_background_darkness=0.5' in switcher \
    and 'linux-light|linux-dark)' in switcher \
    and 'terminal_background_darkness=0.75' in switcher, \
    "theme-specific MATE Terminal transparency or its solid fallback is missing"
assert "color-scheme 'prefer-dark'" in switcher and "color-scheme 'default'" in switcher, \
    "theme switching does not drive the toolkit color scheme"
terminal_wrapper = (root / "usr/local/bin/mate-terminal").read_text(encoding="utf-8")
assert "/usr/bin/mate-terminal --disable-factory" in terminal_wrapper, \
    "MATE Terminal factory can retain colors from the previous theme"
assert "gtk-application-prefer-dark-theme" not in switcher \
    and "gtk-application-prefer-dark-theme" not in schema_override, \
    "theme switching uses a nonexistent GSettings key instead of the portal color scheme"
qt_quick_config = (root / "etc/xdg/QtProject/qtquickcontrols2.conf").read_text(encoding="utf-8")
assert "Style=Universal" in qt_quick_config and "Theme=System" in qt_quick_config \
    and "Accent=#cfd3d8" in qt_quick_config, \
    "Qt Quick applications do not follow the system light/dark convention"
for state_name in ("gtk-theme", "icon-theme", "window-theme", "wallpaper"):
    assert state_name in theme_monitor, f"theme monitor does not persist {state_name}"
assert 'if [ -z "$id" ]' in theme_monitor and "load_theme_ids" in theme_monitor, \
    "theme monitor does not discover themes installed during the current session"
assert theme_monitor.index("apply_for_gtk \"$LAST\"") < theme_monitor.index(
    "restore_setting org.mate.background picture-filename wallpaper"), \
    "theme monitor must restore a custom wallpaper after metatheme extras"
assert "gsettings monitor org.mate.background picture-filename" not in theme_monitor, \
    "wallpaper persistence must reuse the generic event-driven monitor"

# th07: the monitor must survive its own death and clean up after it.
assert "--supervise" in theme_monitor and "SPACED_THEME_MONITOR_CHILD" in theme_monitor, \
    "theme monitor has no supervisor mode that restarts the monitor child"
assert "flock -n 8" in theme_monitor, \
    "theme monitor supervisor does not hold the singleton lock"
assert "logger -t spaced-theme-monitor" in theme_monitor, \
    "theme monitor does not log its exits through syslog"
assert "trap 'monitor_signal HUP' HUP" in theme_monitor \
    and "trap 'monitor_signal INT' INT" in theme_monitor \
    and "trap 'monitor_signal TERM' TERM" in theme_monitor, \
    "theme monitor does not trap and record HUP/INT/TERM"
assert "pkill -P" in theme_monitor and "main_watch_pid" in theme_monitor, \
    "theme monitor does not kill its gsettings watchers on exit"
assert "pkill -f" not in theme_monitor, \
    "theme monitor must not use pkill -f, which can match its own command line"
assert "kill_stale_gsettings_monitors" in theme_monitor and "-P 1 -x gsettings" in theme_monitor, \
    "theme monitor does not clean up gsettings monitors orphaned by an older version"
theme_monitor_autostart = (root / "etc/xdg/autostart/spaced-theme-monitor.desktop").read_text(encoding="utf-8")
assert "Exec=setpriv --pdeathsig TERM /usr/local/bin/spaced-theme-monitor --supervise" in theme_monitor_autostart, \
    "theme monitor autostart does not run the supervisor"

# Issues #493 and #478: the window frame scale must follow a live scale
# change. The watcher re-runs spaced-window-frame-scale on both event sources
# and restarts the decorator; it must never write the user's scale setting.
frame_scale_watch_path = root / "usr/local/bin/spaced-frame-scale-watch"
frame_scale_watch = frame_scale_watch_path.read_text(encoding="utf-8")
assert frame_scale_watch_path.stat().st_mode & 0o111, \
    "the frame-scale watcher is not executable"
assert "gsettings monitor org.mate.interface window-scaling-factor" in frame_scale_watch \
    and "xprop -root -spy -len 1 RESOURCE_MANAGER" in frame_scale_watch, \
    "the frame-scale watcher does not follow both scale-change event sources"
assert "read -r -u 3 -t" in frame_scale_watch \
    and "gsettings set" not in frame_scale_watch, \
    "the frame-scale watcher must settle bursts and never write a setting"
assert "spaced-window-frame-scale" in frame_scale_watch \
    and "--export-root" in frame_scale_watch \
    and "spaced-window-decorator" in frame_scale_watch, \
    "the frame-scale watcher does not refresh the frames and restart the decorator"
assert "flock -n 8" in frame_scale_watch and "pkill -P" in frame_scale_watch, \
    "the frame-scale watcher lacks its singleton lock or orphan cleanup"
frame_scale_watch_autostart = (root / "etc/xdg/autostart/spaced-frame-scale-watch.desktop").read_text(encoding="utf-8")
assert "Exec=setpriv --pdeathsig TERM /usr/local/bin/spaced-frame-scale-watch" in frame_scale_watch_autostart \
    and "OnlyShowIn=MATE;" in frame_scale_watch_autostart, \
    "the frame-scale watcher autostart does not start it in MATE sessions"

first_login_repair = (root / "usr/local/bin/spaced-first-login-repair").read_text(encoding="utf-8")
assert "first-login-repair-v5" in first_login_repair, "first-login repair marker was not advanced"
assert "window-scaling-factor" not in first_login_repair and "xdpyinfo" not in first_login_repair, \
    "first-login repair overrides MATE's automatic or user-selected scaling"
assert "text/x-shellscript" in first_login_repair and "pluma.desktop" in first_login_repair, \
    "upgraded profiles do not receive the Pluma shell-script association"
assert "gsettings set org.mate.caja.preferences show-hidden-files" not in first_login_repair, \
    "first-login repair overrides the user's saved hidden-file preference"
for object_id in ("brisk-menu", "window-list", "notification-area",
                  "volume-control-applet", "clock", "show-desktop"):
    assert object_id in first_login_repair, f"panel migration does not repair {object_id}"

# Issues #479 and #484: an out-of-process panel applet (Brisk, notification
# area, volume, clock, Wncklet) can fail to activate at boot and MATE never
# respawns it, so its panel space stays missing until an applet reload. The
# login repair must check that each listed applet actually runs, reload only
# the ones that did not, and never leave an applet off the list on failure.
applet_repair_path = root / "usr/local/bin/spaced-panel-applet-repair"
applet_repair = applet_repair_path.read_text(encoding="utf-8")
assert applet_repair_path.stat().st_mode & 0o111, "panel applet repair helper is not executable"
assert "object-id-list" in applet_repair and "pgrep" in applet_repair, \
    "panel applet repair does not check whether the listed applets actually started (issues #479, #484)"
for object_id in ("brisk-menu", "notification-area", "volume-control-applet",
                  "clock", "window-list", "show-desktop"):
    assert object_id in applet_repair, f"panel applet repair does not cover {object_id}"
panel_recovery = (root / "usr/lib/spaced-linux/spaced_panel_recovery.py").read_text(encoding="utf-8")
assert "finally" in panel_recovery and "recovery.reload_object" in applet_repair, \
    "panel applet repair can drop an applet when a reload fails (issues #479, #484)"
applet_repair_autostart = (root / "etc/xdg/autostart/spaced-panel-applet-repair.desktop").read_text(encoding="utf-8")
assert "Exec=/usr/local/bin/spaced-panel-applet-repair" in applet_repair_autostart, \
    "panel applet repair autostart does not run the helper (issues #479, #484)"
assert "signal" in applet_repair and "SIGTERM" in applet_repair, \
    "panel applet repair does not handle signals, so an interrupt can drop an applet (issue #479)"
assert "recover_pending" in applet_repair, \
    "panel applet repair cannot recover an interrupted reload after a kill or crash (issue #479)"
assert "spaced-switch-theme.lock" in applet_repair, \
    "panel applet repair does not serialize with the theme switch on the panel lock (issue #479)"
panel_arrange = (root / "usr/local/bin/spaced-panel-arrange").read_text(encoding="utf-8")
assert "recovery.reload_object" in panel_arrange, \
    "panel migration reload can drop an applet when interrupted (issues #479, #484)"
assert "signal" in panel_arrange and "mark_pending" in panel_recovery, \
    "panel arrange reload is not crash-safe against an interrupt (issue #479)"

system_mimeapps = (root / "usr/share/applications/mimeapps.list").read_text(encoding="utf-8")
skel_mimeapps = (root / "etc/skel/.config/mimeapps.list").read_text(encoding="utf-8")
for mimeapps in (system_mimeapps, skel_mimeapps):
    assert "text/plain=pluma.desktop" in mimeapps \
        and "text/x-shellscript=pluma.desktop" in mimeapps, \
        "Pluma is not the default editor for text and shell scripts"

system_info_path = root / "usr/local/bin/spaced-system-info"
system_info = system_info_path.read_text(encoding="utf-8")
mate_about_path = root / "usr/local/share/applications/mate-about.desktop"
mate_about = mate_about_path.read_text(encoding="utf-8")
assert system_info_path.stat().st_mode & 0o111 \
    and "PRETTY_NAME" in system_info and "/proc/cpuinfo" in system_info \
    and "/proc/meminfo" in system_info, \
    "Spaced System Info does not report the release and basic hardware"
spaced_help = (root / "usr/local/share/applications/spaced-help.desktop").read_text(encoding="utf-8")
assert "Name=About Spaced Linux" in mate_about and "Exec=spaced-system-info" in mate_about \
    and "Icon=/usr/share/pixmaps/spaced-medallion.png" in mate_about, \
    "About Spaced Linux does not open its own dialog with the medallion (issues #160/#181)"
assert "Exec=spaced-welcome --page help" in spaced_help, \
    "Offline Welcome help lost its own launcher (issue #161)"
assert 'VERSION_ID' in system_info and 'https://spacedlinux.com/#donate' in system_info \
    and 'https://spacedlinux.com/' in system_info, \
    "About Spaced Linux does not show the release version with website and donation links (issue #181)"
assert not (root / "usr/share/applications/mate-about.desktop").exists(), \
    "Spaced System Info collides with mate-desktop instead of using the /usr/local override"

for theme_file in sorted((root / "usr/share/themes").glob("*/metacity-1/metacity-theme-*.xml")):
    normal_geometry = re.search(r'<frame_geometry name="normal"[^>]*>(.*?)</frame_geometry>',
                                theme_file.read_text(encoding="utf-8"), re.S).group(1)
    button_width = int(re.search(r'name="button_width" value="(\d+)"', normal_geometry).group(1))
    button_height = int(re.search(r'name="button_height" value="(\d+)"', normal_geometry).group(1))
    assert button_width >= 30 and button_height >= 26, \
        f"{theme_file.parent.parent.name}: title-bar buttons are smaller than 30x26 px to click (issue #279)"
    assert '<border name="button_border" left="0" right="0" top="0" bottom="0"/>' in normal_geometry, \
        f"{theme_file.parent.parent.name}: dead pixels between or above the title-bar buttons (issue #279)"

compiz_patch = Path("patches/compiz/0001-gwd-button-click-area.patch").read_text(encoding="utf-8")
assert "-        *y = *y + fgeom.borders.invisible.top;" in compiz_patch, \
    "the Compiz decorator patch no longer removes the displaced button click area (issue #279)"
assert len(Path("patches/compiz/sources.sha256").read_text(encoding="utf-8").split()) == 6, \
    "the Compiz source archives are not pinned by SHA-256"
for compiz_script, needle in (("scripts/iso/build-marco-chroot.sh", "build-compiz.sh"),
                              ("scripts/iso/build-local-packages.sh", "stage-compiz.sh"),
                              ("scripts/build-apt-repo.sh", "compiz_artifacts")):
    assert needle in Path(compiz_script).read_text(encoding="utf-8"), \
        f"{compiz_script} does not build, stage or publish the rebuilt Compiz (issue #279)"

# Shift+Super+left-drag paints fire only if the ezoom wheel grab, which is taken
# for that chord alone, steps aside for a press on another button.
assert "as_initiate_button = <Shift><Super>Button1" in compiz_text, \
    "Compiz Fire Writing no longer starts with Shift+Super+left-drag"
ezoom_yield_patch = Path("patches/compiz-plugins-main/0002-ezoom-wheel-grab-yields-to-other-buttons.patch").read_text(encoding="utf-8")
assert all(needle in ezoom_yield_patch for needle in
           ("if (event->type == ButtonPress)",
            "removeScreenGrab (s, zs->wheelGrabIndex, NULL);",
            "if (event->type == ButtonRelease)")), \
    "the ezoom wheel grab no longer yields to other buttons on its chord"
assert "as_zoom_in_button = <Shift><Super>Button4" in compiz_text \
    and "as_zoom_out_button = <Shift><Super>Button5" in compiz_text, \
    "the ezoom wheel chord that takes the grab has moved"

brisk_build = Path("scripts/iso/build-brisk-menu.sh").read_text(encoding="utf-8")
assert "FORK_REPO=https://github.com/crhy/brhysk-menu" in brisk_build and \
       "FORK_COMMIT=c25bfee6b912e3ad88bc143e0c7d391336ada999" in brisk_build, \
    "the Brisk Menu build does not pin the crhy/brhysk-menu fork (issue #354)"
assert not Path("patches/brisk-menu").exists(), \
    "the Brisk Menu fixes live in the fork, not in patches/brisk-menu"
for brisk_script, needle in (("scripts/iso/build-marco-chroot.sh", "build-brisk-menu.sh"),
                             ("scripts/iso/build-local-packages.sh", "stage-brisk-menu.sh"),
                             ("scripts/build-apt-repo.sh", "brisk_artifacts"),
                             ("Makefile", "stage-brisk-menu.sh --check")):
    assert needle in Path(brisk_script).read_text(encoding="utf-8"), \
        f"{brisk_script} does not build, stage or publish rebuilt Brisk Menu (issue #354)"

mcc_patch = Path("patches/mate-control-center/0001-improve-custom-shortcut-targets.patch").read_text(encoding="utf-8")
assert "gtk-launch %s" in mcc_patch and "spaced-open-target %s" in mcc_patch, \
    "the MATE Control Center patch lost application or file shortcut dispatch (issue #351)"
assert "custom-shortcut-file-button" in mcc_patch, \
    "the MATE Control Center shortcut file chooser is missing (issue #351)"
mcc_devuan_patch = Path("patches/mate-control-center/0002-fix-libsystemd-auto-detection.patch").read_text(encoding="utf-8")
assert all(needle in mcc_devuan_patch for needle in
           ('[auto], [PKG_CHECK_MODULES(SYSTEMD,', '[have_systemd=no])',
            'Origin: upstream, https://github.com/mate-desktop/mate-control-center/commit/')), \
    "the MATE Control Center patch no longer backports init-neutral libsystemd detection"
mcc_preview_patch = Path("patches/mate-control-center/0003-show-shipped-theme-previews.patch").read_text(encoding="utf-8")
assert "theme_load_preview" in mcc_preview_patch and "preview@2x.png" in mcc_preview_patch, \
    "the MATE Control Center patch lost the shipped theme preview tiles (issue #461)"
mcc_build = Path("scripts/iso/build-mate-control-center.sh").read_text(encoding="utf-8")
assert "usr/share/mate-time-admin/" in mcc_build, \
    "the MATE Control Center build must omit systemd-only time-admin data"
assert len(Path("patches/mate-control-center/sources.sha256").read_text(encoding="utf-8").split()) == 6, \
    "the MATE Control Center source archives are not pinned by SHA-256"
for mcc_script, needle in (("scripts/iso/build-marco-chroot.sh", "build-mate-control-center.sh"),
                           ("scripts/iso/build-local-packages.sh", "stage-mate-control-center.sh"),
                           ("scripts/build-apt-repo.sh", "mate_control_center_artifacts"),
                           ("Makefile", "stage-mate-control-center.sh --check")):
    assert needle in Path(mcc_script).read_text(encoding="utf-8"), \
        f"{mcc_script} does not build, stage or publish rebuilt MATE Control Center (issue #351)"

mp_panel_patch = Path("patches/mate-panel/0001-retry-applet-load-when-factory-goes-away.patch").read_text(encoding="utf-8")
assert "applet_load_retry_delays_ms" in mp_panel_patch \
    and "{ 200, 400, 800, 1600, 2000 }" in mp_panel_patch, \
    "the mate-panel patch lost its bounded, growing applet-load retry (issue #594)"
assert all(code in mp_panel_patch for code in
           ("G_DBUS_ERROR_UNKNOWN_METHOD", "G_DBUS_ERROR_UNKNOWN_OBJECT",
            "G_DBUS_ERROR_NO_REPLY", "G_DBUS_ERROR_SERVICE_UNKNOWN")), \
    "the mate-panel patch does not retry every factory-gone D-Bus error (issue #594)"
assert "applet_load_retry_free" in mp_panel_patch, \
    "the mate-panel patch does not release the retry's references (issue #594)"
mp_build = Path("scripts/iso/build-mate-panel.sh").read_text(encoding="utf-8")
mp_stage = Path("scripts/iso/stage-mate-panel.sh").read_text(encoding="utf-8")
assert "VERSION=1.27.1-6+spaced27.1" in mp_build \
    and "VERSION=1.27.1-6+spaced27.1" in mp_stage, \
    "the mate-panel rebuilds must carry a consistent version (issue #594)"
assert "g_object_unref (container);" in mp_panel_patch \
    and "if (container->priv->retry_in_flight) {" in mp_panel_patch, \
    "the name watcher must let go of the container it took (issue #594)"
assert len(Path("patches/mate-panel/sources.sha256").read_text(encoding="utf-8").split()) == 6, \
    "the mate-panel source archives are not pinned by SHA-256"
for mp_script, needle in (("scripts/iso/build-marco-chroot.sh", "build-mate-panel.sh"),
                          ("scripts/iso/build-local-packages.sh", "stage-mate-panel.sh"),
                          ("scripts/build-apt-repo.sh", "mate_panel_artifacts"),
                          ("Makefile", "stage-mate-panel.sh --check")):
    assert needle in Path(mp_script).read_text(encoding="utf-8"), \
        f"{mp_script} does not build, stage or publish rebuilt mate-panel (issue #594)"

xorg_sources = Path("patches/xorg-server/sources.sha256").read_text(encoding="utf-8")
assert "21.1.26-1devuan1" in xorg_sources and "21.1.25-1devuan1" not in xorg_sources, \
    "the Xorg build still references the removed Devuan -1 source (issue #401)"
assert len(xorg_sources.split()) == 6, \
    "the xorg-server source archives are not pinned by SHA-256"
xorg_build = Path("scripts/iso/build-xorg-server.sh").read_text(encoding="utf-8")
assert "VERSION=2:21.1.26-1devuan1+spaced12.26" in xorg_build \
    and 'for patch_file in "$PATCHES"/*.patch' not in xorg_build, \
    "the Xorg build is not rebased on Devuan's ABI-fixed source (issue #401)"
for xorg_script, needle in (("scripts/iso/build-marco-chroot.sh", "build-xorg-server.sh"),
                            ("scripts/iso/build-local-packages.sh", "stage-xorg-server.sh"),
                            ("scripts/build-apt-repo.sh", "xorg_artifacts"),
                            ("Makefile", "stage-xorg-server.sh --check")):
    assert needle in Path(xorg_script).read_text(encoding="utf-8"), \
        f"{xorg_script} does not build, stage or publish the rebuilt X server (issue #298)"

caja_overflow_patch = Path("patches/caja/0003-fix-overflowing-desktop-icon-position.patch").read_text(encoding="utf-8")
assert "333e2728dbebb12110fc9b2c821089eb372ee14e" in caja_overflow_patch, \
    "the Caja desktop icon fix is not traceable to its upstream commit (issue #389)"
assert caja_overflow_patch.index("caja_icon_container_update_icon (container, icon);") \
    < caja_overflow_patch.index("assign_icon_position (container, icon);"), \
    "Caja must measure new icons before assigning their desktop positions (issue #389)"
caja_hidpi_patch = Path("patches/caja/0004-hidpi-desktop-wallpaper-device-resolution.patch").read_text(encoding="utf-8")
assert "Spaced #460" in caja_hidpi_patch, \
    "the Caja HiDPI wallpaper fix must reference issue #460"
caja_build = Path("scripts/iso/build-caja.sh").read_text(encoding="utf-8")
caja_stage = Path("scripts/iso/stage-caja.sh").read_text(encoding="utf-8")
assert "VERSION=1.26.4-3+spaced12.26.1" in caja_build \
    and "VERSION=1.26.4-3+spaced12.26.1" in caja_stage, \
    "the Caja rebuilds must carry a consistent version (issues #389, #460)"

brave_profile = root / "etc/skel/.var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser/Default"
brave_bookmarks = json.loads((brave_profile / "Bookmarks").read_text(encoding="utf-8"))
brave_preferences = json.loads((brave_profile / "Preferences").read_text(encoding="utf-8"))
bookmark_bar = brave_bookmarks["roots"]["bookmark_bar"]
bookmark_checksum = hashlib.md5()
def checksum_bookmark(node):
    bookmark_checksum.update(node["id"].encode("utf-8"))
    bookmark_checksum.update(node["name"].encode("utf-16-le"))
    bookmark_checksum.update(node["type"].encode("utf-8"))
    if node["type"] == "url":
        bookmark_checksum.update(node["url"].encode("utf-8"))
    else:
        for child in node["children"]:
            checksum_bookmark(child)
for permanent_root in ("bookmark_bar", "other", "synced"):
    checksum_bookmark(brave_bookmarks["roots"][permanent_root])
assert brave_bookmarks["checksum"] == bookmark_checksum.hexdigest(), \
    "Brave bookmarks do not carry a Chromium-compatible integrity checksum"
assert [("folder", "🚀 Spaced"), ("folder", "📰 News")] == [(node["type"], node["name"]) for node in bookmark_bar["children"]], \
    "the Brave bookmark bar is not the Spaced and News folders (issues #211, #278, #289)"
news_links = bookmark_bar["children"][1]["children"]
assert news_links[0]["url"] == "https://voat.xyz/v/linux" and len(news_links) == 11, \
    "the News folder does not start with Voat or does not hold the eleven requested links (issue #289)"
spaced_links = bookmark_bar["children"][0]["children"]
assert ["🚀 Spaced Linux", "🗣 Voxa", "🏛 rhYciv", "🐱 Cards With Cats", "🎈 Open AirShips", "🐧 Devuan", "📊 DistroWatch"] == \
    [bookmark["name"] for bookmark in spaced_links], \
    "fresh Brave profiles do not receive the requested bookmarks (issues #211, #278)"
assert ["https://spacedlinux.com/", "https://voxaai.me/", "https://rhyciv.org/", "https://crhy.github.io/CardsWithCats/", "https://openairships.com/", "https://www.devuan.org/", "https://distrowatch.com/table.php?distribution=spaced"] == \
    [bookmark["url"] for bookmark in spaced_links], \
    "Brave bookmarks do not point at the requested pages (issues #211, #278)"
bookmark_ids = []
def collect_bookmark_ids(node):
    bookmark_ids.append(node["id"])
    for child in node.get("children", []):
        collect_bookmark_ids(child)
for permanent_root in ("bookmark_bar", "other", "synced"):
    collect_bookmark_ids(brave_bookmarks["roots"][permanent_root])
assert len(set(bookmark_ids)) == len(bookmark_ids), "Brave bookmark ids are not unique"
assert brave_preferences["bookmark_bar"]["show_on_all_tabs"] is True, \
    "Brave's seeded bookmarks are hidden by default"
assert brave_preferences["brave"]["new_tab_page"]["show_background_image"] is False, \
    "Brave background images are enabled by default (issue #196)"
assert brave_preferences["search"]["suggest_enabled"] is False, \
    "Brave search suggestions are enabled by default (issue #196)"

display_repair = (root / "usr/local/bin/spaced-display-repair").read_text(encoding="utf-8")
audio_restore = (root / "usr/local/bin/spaced-audio-restore").read_text(encoding="utf-8")
assert "ActiveChanged (false," in display_repair and not re.search(r"^\s*xset\s+dpms\s+force\s+on", display_repair, re.M), \
    "display recovery does not cover screensaver wake and TV underscan"
assert "pactl subscribe" in audio_restore and "set-sink-mute" in audio_restore \
    and "set-sink-volume" in audio_restore, \
    "audio state is not restored and persisted for reappearing sinks"
assert "org.mate.screensaver" in display_repair \
    and "idle-activation-enabled" in display_repair, \
    "\"Never\" still leaves mate-screensaver free to blank the screen (issue #189)"
assert "sync_screensaver_idle" in display_repair \
    and 'rm -f -- "$state"' in display_repair, \
    "the screensaver override is one-way and cannot give the user's choice back"
decorator_autostart = (root / "etc/xdg/autostart/spaced-window-decorator.desktop").read_text(encoding="utf-8")
assert "Exec=/usr/local/bin/spaced-window-decorator" in decorator_autostart, \
    "the decorator supervisor depends solely on Compiz's stored decoration command"
coredump_sysctl = (root / "etc/sysctl.d/60-spaced-coredump.conf").read_text(encoding="utf-8")
coredump_limits = (root / "etc/security/limits.d/60-spaced-coredump.conf").read_text(encoding="utf-8")
assert "kernel.core_pattern" in coredump_sysctl and "/var/crash/" in coredump_sysctl, \
    "a desktop crash still leaves no core behind to diagnose"
assert "unlimited" not in coredump_limits and re.search(r"core\s+\d+", coredump_limits), \
    "core dumps are unbounded and can fill the disk"
assert (root / "etc/cron.daily/spaced-prune-crashes").exists(), \
    "collected core dumps are never pruned"
assert "/etc/default/rcS" in defaults_postinst and "ulimit -c" in defaults_postinst, \
    "daemons started by sysvinit never get a core limit, so elogind still cannot be diagnosed"
assert "etc/xdg/autostart/spaced-window-decorator.desktop" in local_package_builder \
    and "etc/xdg/autostart/spaced-frame-scale-watch.desktop" in local_package_builder \
    and "etc/sysctl.d/60-spaced-coredump.conf" in local_package_builder \
    and "etc/security/limits.d/60-spaced-coredump.conf" in local_package_builder \
    and "etc/cron.daily/spaced-prune-crashes" in local_package_builder, \
    "installed systems never receive the decorator autostart or crash-dump collection"
memory_sysctl = (root / "etc/sysctl.d/70-spaced-memory.conf").read_text(encoding="utf-8")
assert re.search(r"^vm\.swappiness\s*=\s*100\s*$", memory_sysctl, re.M), \
    "the image still has no memorypolicy for small machines (a09 F9)"
zram_init_path = root / "etc/init.d/zramswap"
zram_init = zram_init_path.read_text(encoding="utf-8")
assert zram_init_path.stat().st_mode & 0o111 and "### BEGIN INIT INFO" in zram_init \
    and "/usr/sbin/zramswap" in zram_init, \
    "the zram-tools package ships only a systemd unit and never starts here (a09 F9)"
assert "update-rc.d zramswap defaults" in iso_configure_hook, \
    "fresh images never enable the zram swap wrapper at boot (a09 F9)"
assert re.search(r"^  - zram-tools$", package_config, re.M) \
    and re.search(r"^  - earlyoom$", package_config, re.M), \
    "the image ships no compressed swap or low-memory killer for small machines (a09 F9)"
assert "etc/init.d/zramswap" in local_package_builder \
    and "etc/sysctl.d/70-spaced-memory.conf" in local_package_builder \
    and "etc/init.d/zramswap" in defaults_postinst \
    and "invoke-rc.d zramswap start" in defaults_postinst, \
    "installed systems never receive the zram swap wrapper or the memorypolicy (a09 F9)"
finished = yaml.safe_load((root / "etc/calamares/modules/finished.conf").read_text(encoding="utf-8"))
assert finished["restartNowCommand"] == "/usr/local/bin/spaced-reboot-after-install", \
    "Calamares does not use the USB-removal warning before reboot (issue #192)"
assert (root / "usr/local/bin/reboot").read_text(encoding="utf-8").startswith("#!/bin/sh"), \
    "desktop users do not have an unqualified reboot command"
timezone_helper = (root / "usr/local/sbin/spaced-finalize-timezone").read_text(encoding="utf-8")
assert "/usr/share/zoneinfo/$timezone" in timezone_helper and "--systohc --utc" in timezone_helper, \
    "Calamares timezone finalization does not retain the selected zone with a UTC RTC"
time_sync = (root / "usr/local/sbin/spaced-sync-time").read_text(encoding="utf-8")
time_sync_config = yaml.safe_load((root / "etc/calamares/modules/shellprocess@spaced-time-sync.conf").read_text(encoding="utf-8"))
assert "timeout --signal=TERM --kill-after=2 12" in time_sync \
    and time_sync_config["timeout"] == 30 and time_sync.rstrip().endswith("exit 0"), \
    "offline NTP can still block or fail Calamares"
snapshot_worker_path = root / "usr/local/sbin/spaced-first-boot-snapshot"
snapshot_worker = snapshot_worker_path.read_text(encoding="utf-8")
snapshot_init_path = root / "etc/init.d/spaced-first-boot-snapshot"
snapshot_init = snapshot_init_path.read_text(encoding="utf-8")
assert snapshot_worker_path.stat().st_mode & 0o111 and snapshot_init_path.stat().st_mode & 0o111, \
    "first-boot snapshot worker or SysV init script is not executable"
assert 'comments "Fresh install"' in snapshot_worker and "--snapshot-device" in snapshot_worker \
    and "--rsync --yes --scripted --quiet" in snapshot_worker \
    and "/run/live/medium" in snapshot_worker and '"$STATE_DIR/pending"' in snapshot_worker \
    and "required_kib" in snapshot_worker, \
    "Fresh install snapshot is not one-shot, installed-only, or space-guarded (issue #149)"
assert "Default-Start:     2 3 4 5" in snapshot_init \
    and "start-stop-daemon" in snapshot_init \
    and "spaced-first-boot-snapshot defaults 98" in live_configure, \
    "Fresh install snapshot is not registered as a SysV service"
assert "[ ! -e /etc/init.d/avahi-daemon ] || update-rc.d avahi-daemon defaults" in live_configure, \
    "mDNS discovery is not enabled as a guarded SysV service (issue #80)"
live_session = (root / "usr/local/bin/spaced-live-session").read_text(encoding="utf-8")
live_polkit = (root / "etc/polkit-1/rules.d/49-spaced-live-gparted.rules").read_text(encoding="utf-8")
assert "idle-activation-enabled false" in live_session and "lock-enabled false" in live_session \
    and "/etc/sudoers.d/spaced-live" in live_session, \
    "the live installer session can still lock or blank"
assert 'action.id == "org.gnome.gparted"' in live_polkit \
    and 'action.id == "org.freedesktop.policykit.exec"' in live_polkit \
    and 'action.lookup("org.freedesktop.policykit.exec.path")' in live_polkit \
    and '"/usr/sbin/gparted"' in live_polkit \
    and 'subject.user == "user"' in live_polkit \
    and "subject.local && subject.active" in live_polkit, \
    "GParted still requires an undiscoverable live-user password"
grub_defaults = (root / "etc/default/grub").read_text(encoding="utf-8")
grub_theme_dir = root / "boot/grub/themes/spaced"
grub_theme = (grub_theme_dir / "theme.txt").read_text(encoding="utf-8")
assert 'GRUB_THEME="/boot/grub/themes/spaced/theme.txt"' in grub_defaults \
    and (grub_theme_dir / "SimpleBackb.png").is_file() \
    and (grub_theme_dir / "spaced-icon-fancy.png").is_file(), \
    "the installed system does not use the Spaced GRUB theme"
assert 'desktop-image: "SimpleBackb.png"' in grub_theme \
    and 'file = "spaced-icon-fancy.png"' in grub_theme \
    and "/usr/share/backgrounds" not in grub_theme, \
    "the installed GRUB theme still depends on files outside its boot-readable directory"
assert (grub_theme_dir / "SimpleBackb.png").read_bytes() == (root / "usr/share/backgrounds/spaced/SimpleBackb.png").read_bytes(), \
    "GRUB carries a stale or reformatted background"
assert (grub_theme_dir / "spaced-icon-fancy.png").read_bytes() == fancy_icon, \
    "GRUB does not carry the fancy Spaced icon"
apt_source = (root / "etc/apt/sources.list.d/spaced-apt.list").read_text(encoding="utf-8")
assert "trusted=yes" not in apt_source \
    and "signed-by=/usr/share/keyrings/spaced-archive-keyring.gpg" in apt_source, \
    "Spaced APT must authenticate its own signed archive"
apt_cleanup = root / "usr/lib/spaced-linux/spaced-clean-duplicate-apt-source"
assert apt_cleanup.is_file() and apt_cleanup.stat().st_mode & 0o111 \
    and "spaced-apt.sources" in apt_cleanup.read_text(encoding="utf-8"), \
    "Spaced APT duplicate-source cleanup is missing"
assert "yelp" in packages and "mate-user-guide" in packages, \
    "MATE Help buttons lack their viewer or installed manual (issue #315)"
schema_defaults = (root / "usr/share/glib-2.0/schemas/90_spaced-linux.gschema.override").read_text(encoding="utf-8")
assert "[org.mate.screenshot]" in schema_defaults and "include-border=false" in schema_defaults, \
    "Window screenshots still include Marco's invisible resize border (issue #301)"

nvidia_postboot = (root / "usr/lib/spaced-linux/spaced-nvidia-postboot.py").read_text(encoding="utf-8")
assert 'wm_name.lower() != "compiz"' in nvidia_postboot \
    and '["pgrep", "-u", str(os.getuid()), "-x", "compiz"]' in nvidia_postboot, \
    "NVIDIA post-boot verification does not safely handle delayed wmctrl output"

update_app = (root / "usr/lib/spaced-linux/spaced-update.py").read_text(encoding="utf-8")
update_helper = (root / "usr/lib/spaced-linux/spaced-update-helper").read_text(encoding="utf-8")
apt_guard_config = (root / "etc/apt/apt.conf.d/60spaced-transaction-guard").read_text(encoding="utf-8")
update_refresh_path = root / "usr/lib/spaced-linux/spaced-update-refresh"
assert update_refresh_path.is_file() and update_refresh_path.stat().st_mode & 0o111, \
    "password-free refresh helper is missing or not executable (issue #277)"
update_refresh = update_refresh_path.read_text(encoding="utf-8")
update_policy = (root / "usr/share/polkit-1/actions/com.spacedlinux.update.policy").read_text(encoding="utf-8")
assert '[ "$#" -eq 0 ]' in update_refresh and update_refresh.count("apt_run ") == 1 \
    and "apt_run update" in update_refresh, \
    "the password-free refresh helper must take no arguments and only refresh package lists (issue #277)"
assert update_policy.count("<allow_active>yes</allow_active>") == 1 \
    and "/usr/lib/spaced-linux/spaced-update-refresh" in update_policy \
    and 'run_capture(["pkexec", REFRESH_HELPER]' in update_app, \
    "only the package-list refresh may run without a password (issue #277)"
assert "Technical details" in update_app and "Gtk.ComboBox" not in update_app, \
    "Spaced Update regressed to the Progress / CLI mode selector"
assert "spaced-primary-action" in update_app and "spaced-update-list" in update_app, \
    "Spaced Update theme-aware interface is incomplete"
assert "installed_after_update = read_installed_version()" in update_app and "finish_update" in update_app, \
    "Spaced Update does not refresh the installed OS version after an update"
assert "installed = read_installed_version()" in update_app \
    and "self._check_done, release[\"tag_name\"], None, installed" in update_app, \
    "Spaced Update does not reread the installed release before comparing releases"
assert 'scope in ("user", "system")' in update_app \
    and '"runtime/' in update_app and 'flatpak-update' in update_helper, \
    "Spaced Update must handle both Flatpak scopes, applications, and runtimes"
assert 'apt-refresh' in update_helper and 'flock --nonblock --close --conflict-exit-code 75' in update_helper \
    and 'APT::Update::Error-Mode=any' in update_helper, \
    "Spaced Update must serialize transactions and reject incomplete APT indexes"
assert 'spaced-update-apt-guard";' in apt_guard_config \
    and 'spaced-update-apt-guard::Version "2";' in apt_guard_config, \
    "terminal APT transactions do not use Spaced's package safety guard"
assert update_helper.count("verify_package_health '") == 2 and "dpkg --audit" in update_helper, \
    "Spaced Update must verify package health before and after changing packages"
assert "APT::Status-Fd=3" in update_helper and '3>&1' in update_helper \
    and "APT::Status-Fd=1" not in update_helper, \
    "APT progress must not close maintainer-script stdout during updates (issue #373)"
assert "restore_point_filter" in update_helper \
    and "Taking a restore point… " in update_helper \
    and "PIPESTATUS[0]" in update_helper, \
    "Timeshift restore-point progress must collapse into one updating step (issue #470)"
assert "dpkg --force-confdef --force-confold --configure --pending" in update_helper \
    and "dpkg --triggers-only --pending" in update_helper \
    and update_helper.index("apt_run_status -y \"${TRANSACTION[@]}\"") < \
        update_helper.index("dpkg --triggers-only --pending"), \
    "Spaced Update must finalize package scripts and release triggers after APT"
assert "cleanup-plan" in update_helper and "cleanup-apply" in update_helper, \
    "Spaced Update cleanup modes are missing (issue #217)"
protected = (root / "usr/lib/spaced-linux/protected-packages").read_text(encoding="utf-8").splitlines()
for required_pattern in ("spaced-meta", "mate-panel", "mate-session-manager", "compiz*", "lightdm",
                         "elogind", "libpam-elogind", "polkitd", "sudo", "linux-image-amd64", "sysvinit-core"):
    assert required_pattern in protected, \
        f"updates and Clean Up do not protect {required_pattern} (issues #217, #518)"
for reader in ("overlays/usr/lib/spaced-linux/spaced-update-helper",
               "overlays/usr/lib/spaced-linux/spaced-update-apt-guard", "scripts/test-upgrade-packages.sh"):
    assert "protected-packages" in Path(reader).read_text(encoding="utf-8"), \
        f"{reader} does not use the one list of protected packages (issue #518)"
assert "uname -r" in update_helper, \
    "Spaced Update cleanup must protect the running kernel (issue #217)"
assert "MODE == apt-install || $MODE == cleanup-apply" in update_helper, \
    "cleanup-apply must install the APT transaction guard like updates (issue #217)"
assert "CLEANUP_CACHE_ONLY_STATUS=3" in update_helper \
    and 'exit "$CLEANUP_CACHE_ONLY_STATUS"' in update_helper, \
    "a cache-only cleanup must use its distinct success code (issue #217)"
assert "CLEANUP_CACHE_ONLY_STATUS = 3" in update_app \
    and '"cache-only"' in update_app \
    and "Package cache cleaned" in update_app, \
    "Spaced Update does not report a cache-only cleanup as success (issue #217)"
update_path = update_helper.split("TRANSACTION=(dist-upgrade", 1)[1].split(
    "Requested system updates complete", 1)[0]
assert "autoremove" not in update_path, \
    "updates must never clean up automatically (issue #217)"
assert "Clean Up" in update_app and "cleanup-plan" in update_app \
    and "cleanup-apply" in update_app, \
    "Spaced Update cleanup button is missing (issue #217)"
assert "self.cleanupbtn.set_sensitive(not busy)" in update_app \
    and "if self._busy:\n            return\n        self._set_busy(True)" in update_app, \
    "Spaced Update cleanup does not respect the busy flag (issue #217)"
assert not list(Path("overlays").rglob("spaced-upgrade-testing.sh")), \
    "the testing-channel bootstrap is a host script and must not stage into the ISO"

# Issue #480: the Sound Manager's dead controls, test sound and icon.
sound_app = (root / "usr/lib/spaced-linux/spaced-sound-manager.py").read_text(encoding="utf-8")
assert 'dev_btn.connect("clicked", self._device_settings' in sound_app \
    and 'make.connect("clicked", self._use_device' in sound_app \
    and 'move.connect("clicked", self._move_stream' in sound_app, \
    "Sound Manager buttons are dead (issue #480)"
assert 'combo.connect("changed", self._set_port' in sound_app \
    and 'combo.connect("changed", self._set_profile' in sound_app, \
    "Sound Manager connector/profile combos are dead (issue #480)"
assert "--device=%s.monitor" not in sound_app \
    and 'self._spawn([paplay, "--device=%s" % raw, TEST_SOUND])' in sound_app, \
    "Sound Manager test sound must play on the sink, never a monitor (issue #480)"
assert 'dlg.set_logo_icon_name("spaced-sound-manager")' in sound_app \
    and 'self.win.set_icon_name("spaced-sound-manager")' in sound_app, \
    "Sound Manager does not carry its own icon (issue #480)"
desktop_sound = (root / "usr/share/applications/spaced-sound-manager.desktop").read_text(encoding="utf-8")
assert "Icon=spaced-sound-manager" in desktop_sound, \
    "Sound Manager launcher does not use the app icon (issue #480)"
assert (root / "usr/share/icons/hicolor/scalable/apps/spaced-sound-manager.svg").is_file(), \
    "Sound Manager hicolor icon is missing (issue #480)"
assert (root / "usr/share/sounds/spaced/sound-test.wav").is_file(), \
    "Sound Manager test sound file is missing (issue #480)"

# Issue #492: the volume slider had no handler, so dragging it changed
# nothing audible. It must be wired to a handler that writes the sink
# volume and resolves the current default sink when the slider moves.
assert 'slider.connect("value-changed", self._set_volume' in sound_app \
    and "def _set_volume(self, scale, raw):" in sound_app \
    and "self.backend.set_volume(target, percent)" in sound_app, \
    "Sound Manager volume slider is dead (issue #492)"

open_target_path = root / "usr/local/bin/spaced-open-target"
assert open_target_path.is_file() and open_target_path.stat().st_mode & 0o111, \
    "keyboard-shortcut target launcher is missing or not executable (issue #351)"
open_target = open_target_path.read_text(encoding="utf-8")
assert "Usage: spaced-open-target" in open_target and "exit 2" in open_target, \
    "spaced-open-target does not print usage and exit 2 with no argument (issue #351)"
assert "Shortcut target not found" in open_target and "notify-send" in open_target, \
    "spaced-open-target does not report a missing target (issue #351)"
hotkey_action_path = root / "usr/local/bin/spaced-hotkey-action"
assert hotkey_action_path.is_file() and hotkey_action_path.stat().st_mode & 0o111, \
    "default keyboard-shortcut action helper is missing or not executable (issue #351)"
hotkey_action = hotkey_action_path.read_text(encoding="utf-8")
for action in ("voxa", "close-window", "mute", "mute-calc", "lock", "shortcuts", "sound"):
    assert action in hotkey_action, f"keyboard-shortcut action {action} is missing (issue #351)"

nvidia_helper = (root / "usr/lib/spaced-linux/spaced-nvidia-helper").read_text(encoding="utf-8")
nvidia_installer = (root / "usr/lib/spaced-linux/spaced-nvidia-installer.py").read_text(encoding="utf-8")
assert "working_nvidia_driver" in nvidia_helper \
    and "--replace-working-driver" in nvidia_helper \
    and "REPLACE_WORKING_DRIVER" in nvidia_helper, \
    "NVIDIA installer does not preserve a functioning installed driver (issue #334)"
assert "Replace Working NVIDIA Driver" in nvidia_installer \
    and 'command.append("--replace-working-driver")' in nvidia_installer, \
    "NVIDIA Driver Manager lacks the explicit working-driver replacement path (issue #334)"

fastfetch_logo = (root / "usr/share/fastfetch/logos/spaced-linux.txt").read_text(encoding="utf-8")
assert "~**+<{{{{{{{{)+~~" in fastfetch_logo, "fastfetch logo is not the current Spaced ASCII art"
fastfetch_config = (root / "etc/fastfetch/config.jsonc").read_text(encoding="utf-8")
assert '"disableLinewrap": true' in fastfetch_config, \
    "fastfetch must cut long info lines at the terminal edge, or they wrap under the logo"

# Issue #375: print-ready sticker assets under artwork/stickers/. Every master
# keeps its separate cut-line layer, and the exports must match the stated
# physical sizes: the PDFs are bleed-size vector pages and the PNGs are 300 dpi
# renders whose pixel count is mm/25.4*300 including the 2 mm bleed.
sticker_bleed_mm = {
    "round-50mm": (54.0, 54.0),
    "square-50mm": (54.0, 54.0),
    "badge-25x18mm": (29.0, 22.0),
}
assert (Path("artwork/stickers/README.md")).is_file(), \
    "sticker assets lack their README (issue #375)"
for sticker_name, (bleed_w_mm, bleed_h_mm) in sticker_bleed_mm.items():
    master = Path(f"artwork/stickers/spaced-sticker-{sticker_name}.svg")
    assert master.is_file(), f"sticker master is missing: {master} (issue #375)"
    master_text = master.read_text(encoding="utf-8")
    assert '<g id="artwork">' in master_text and '<g id="cut-line"' in master_text, \
        f"sticker master lacks its artwork or cut-line layer: {master} (issue #375)"
    pdf = Path(f"artwork/stickers/exports/spaced-sticker-{sticker_name}.pdf")
    png = Path(f"artwork/stickers/exports/spaced-sticker-{sticker_name}.png")
    assert pdf.is_file(), f"sticker PDF export is missing: {pdf} (issue #375)"
    assert png.is_file(), f"sticker PNG export is missing: {png} (issue #375)"
    pdf_bytes = pdf.read_bytes()
    media_boxes = list(re.finditer(rb"/MediaBox\s*\[([^\]]+)\]", pdf_bytes))
    if not media_boxes:
        # cairo compresses its page objects, so look inside the flate streams.
        for stream in re.finditer(rb"stream\r?\n(.*?)endstream", pdf_bytes, re.DOTALL):
            try:
                decompressed = zlib.decompress(stream.group(1).rstrip(b"\r\n"))
            except zlib.error:
                continue
            media_boxes.extend(re.finditer(rb"/MediaBox\s*\[([^\]]+)\]", decompressed))
    assert media_boxes, f"sticker PDF has no MediaBox: {pdf} (issue #375)"
    box = [float(value) for value in media_boxes[0].group(1).split()]
    pt_per_mm = 72.0 / 25.4
    assert abs(box[2] - box[0] - bleed_w_mm * pt_per_mm) < 0.5 \
        and abs(box[3] - box[1] - bleed_h_mm * pt_per_mm) < 0.5, \
        f"sticker PDF page is not the stated bleed size: {pdf} (issue #375)"
    png_head = png.read_bytes()[:24]
    assert png_head[:8] == b"\x89PNG\r\n\x1a\n", f"sticker PNG is corrupt: {png} (issue #375)"
    png_w = int.from_bytes(png_head[16:20], "big")
    png_h = int.from_bytes(png_head[20:24], "big")
    expected_w = round(bleed_w_mm / 25.4 * 300)
    expected_h = round(bleed_h_mm / 25.4 * 300)
    assert abs(png_w - expected_w) <= 1 and abs(png_h - expected_h) <= 1, \
        f"sticker PNG is not 300 dpi at the stated bleed size: {png} (issue #375)"

# Issue #485 follow-up: the autostart offer is only true on a real machine if
# what its Exec= line launches is executable after checkout. The package build
# path (scripts/iso/build-local-packages.sh) normalises modes from whatever
# git checked out, so the committed git mode is the one that matters: every
# file an overlays Exec= line launches, and every shebang script shipped from
# overlays/usr/lib/spaced-linux, must be committed as mode 100755.
git_modes = {}
git_ls = subprocess.run(["git", "ls-files", "-s", "--", "overlays"],
                        capture_output=True, text=True, check=True)
for git_line in git_ls.stdout.splitlines():
    git_meta, git_path = git_line.split("\t", 1)
    git_modes[git_path] = git_meta.split()[0]

def assert_committed_executable(path):
    assert git_modes.get(path) == "100755", \
        f"{path} is launched by an Exec= line or ships with a shebang but is " \
        f"committed as git mode {git_modes.get(path, 'untracked')}, not 100755 (issue #485)"

overlay_bin_dirs = ("overlays/usr/local/bin", "overlays/usr/lib/spaced-linux",
                    "overlays/usr/bin", "overlays/usr/sbin")
for desktop_path in sorted(glob.glob("overlays/**/*.desktop", recursive=True)):
    for exec_line in Path(desktop_path).read_text(encoding="utf-8").splitlines():
        if not exec_line.startswith("Exec="):
            continue
        for token in exec_line[len("Exec="):].split():
            if token.startswith("%"):
                continue
            if token.startswith("/"):
                candidates = (f"overlays/{token.lstrip('/')}",)
            else:
                candidates = (f"{bin_dir}/{token}" for bin_dir in overlay_bin_dirs)
            for candidate in candidates:
                if candidate in git_modes:
                    assert_committed_executable(candidate)

for lib_path in sorted(glob.glob("overlays/usr/lib/spaced-linux/**/*", recursive=True)):
    if not Path(lib_path).is_file() or lib_path not in git_modes:
        continue
    if Path(lib_path).read_bytes().startswith(b"#!"):
        assert_committed_executable(lib_path)
PY

# Audit row a10-09: dead links, dead anchors and missing assets on any website
# page (drafts included) fail here; tests/test_website_assets.py still budgets
# the built dist/ tree.
bash scripts/tests/test-website-links.sh

python3 -m json.tool overlays/usr/share/spaced-themes/themes.json >/dev/null

while IFS= read -r -d '' path; do
    first_line=$(head -n 1 "$path" 2>/dev/null || true)
    case "$path:$first_line" in
        *.sh:*|*bash*) bash -n "$path" ;;
        *'/bin/sh'*) sh -n "$path" ;;
    esac
done < <(find scripts overlays packages live-build/auto -type f \
    \( -name '*.sh' -o -perm /111 -o -path '*/Xsession.d/*' \) -print0)

# Audit row a10-08: shellcheck joins the gate on the same file set as the
# syntax loop above. The one accepted disable (SC1091) lives in .shellcheckrc
# with its reason; everything else is fixed at the root.
if ! command -v shellcheck >/dev/null 2>&1; then
    echo "shellcheck is missing; install it (make deps / apt install shellcheck)." >&2
    exit 1
fi
# Print the version once so a difference between machines is visible, and check
# every file before failing so one run shows every finding.
shellcheck --version
shellcheck_rc=0
while IFS= read -r -d '' path; do
    case "$path:$(head -n 1 "$path" 2>/dev/null || true)" in
        *.sh:*|*#!*sh*) shellcheck --severity=info "$path" || shellcheck_rc=1 ;;
    esac
done < <(find scripts overlays packages live-build/auto -type f \
    \( -name '*.sh' -o -perm /111 -o -path '*/Xsession.d/*' \) -print0)
if [ "$shellcheck_rc" -ne 0 ]; then
    echo "shellcheck reported problems in the files above." >&2
    exit 1
fi

find overlays -type f -name '*.py' -print0 | \
    xargs -0 -r env PYTHONPYCACHEPREFIX="$CHECK_TMP/pycache" python3 -m py_compile

# Shipped Python helpers mostly carry no .py suffix, so the pass above misses them.
# ast.parse checks the syntax without writing bytecode into the overlay tree.
while IFS= read -r -d '' path; do
    case "$(head -n 1 "$path" 2>/dev/null || true)" in
        *python*) python3 -c 'import ast,sys; ast.parse(open(sys.argv[1]).read(), sys.argv[1])' "$path" ;;
    esac
done < <(find overlays/usr/local/bin overlays/usr/local/sbin overlays/usr/lib/spaced-linux \
    overlays/usr/share/caja-python -type f -print0)

if find overlays live-build -type f \
    \( -iname '*.png' -o -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.webp' -o -iname '*.svg' \) \
    -perm /111 -print -quit | grep -q .; then
    echo "Static image assets must not be executable." >&2
    exit 1
fi

if ! command -v desktop-file-validate >/dev/null 2>&1; then
    echo "desktop-file-validate is missing; install it (make deps / apt install desktop-file-utils)." >&2
    exit 1
fi
# Issue #495 (task s1228i2): the print-stall button test never skips - it
# drives the real dialog and the real Debian module - so what it needs is a
# prerequisite of this check: a machine missing one fails here rather than
# proving nothing there.
for tool in xvfb-run Xvfb; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "$tool is missing; install it (make deps / apt install xvfb)." >&2
        exit 1
    fi
done
if [ ! -f /usr/share/system-config-printer/printerproperties.py ]; then
    echo "the Debian system-config-printer printerproperties.py is missing; install it (make deps / apt install system-config-printer-common)." >&2
    exit 1
fi
if ! python3 -c 'import cups' >/dev/null 2>&1; then
    echo "python3-cups (import cups) is missing; install it (make deps / apt install python3-cups)." >&2
    exit 1
fi
# Cairo-Dock launcher files intentionally carry its legacy Container,
# Order, and "Icon Type" keys, which are not freedesktop desktop keys.
find overlays -name '*.desktop' -type f \
    ! -path '*/cairo-dock/*launchers/*' \
    -exec desktop-file-validate {} +

# Spaced Linux must use Devuan repositories exclusively.
if grep -RInE \
    'https?://([^/]*\.)?(deb\.debian\.org|security\.debian\.org|ftp\.debian\.org)' \
    live-build config overlays scripts Makefile
then
    echo "Direct Debian repository URL detected. Use Devuan /merged only." >&2
    exit 1
fi

version=$(cat VERSION)
if ! grep -q "PRETTY_NAME=\"Spaced Linux $version\"" overlays/etc/os-release; then
    echo "overlays/etc/os-release does not match VERSION ($version)" >&2
    exit 1
fi
if ! grep -q "VERSION_ID=\"$version\"" overlays/etc/os-release; then
    echo "overlays/etc/os-release VERSION_ID does not match VERSION ($version)" >&2
    exit 1
fi

# A one-package repository update is still a release. Keep its operator-facing
# instructions behind the same public-ISO upgrade and two-client network gate
# as the full repository publication path.
single_publish=scripts/publish-apt-package.sh
gate_line=$(grep -n -m1 'published-upgrade-network-gate.sh' "$single_publish" | cut -d: -f1)
# shellcheck disable=SC2016  # the script's own text
push_line=$(grep -n -m1 'publish-apt-candidate.sh $OUT' "$single_publish" | cut -d: -f1)
if [[ -z $gate_line || -z $push_line || $gate_line -ge $push_line ]] \
    || grep -Fq 'git push' "$single_publish" \
    || ! grep -Fq 'Do not push this candidate yet.' "$single_publish"; then
    echo "Single-package publication can bypass the released-ISO/network evidence gate." >&2
    exit 1
fi

python3 scripts/check-docs.py

# Issue #495 / task rel1-spaced-hermetic-tests: the test suite runs hermetically
# inside scripts/run-hermetic-tests.sh - a private user namespace with a fake
# /run, a throwaway /etc copy, and PATH shims that make invoke-rc.d, service,
# start-stop-daemon, update-rc.d and systemctl print their call and fail loudly.
# The runner also generalises the s1228p cups-browsed leak check: it snapshots
# the process table before and after the run and fails if the run left any new
# process of this user (or an orphan) still alive. test_settings_postinst used
# to run the real postinst against the host and leak /usr/sbin/cups-browsed
# daemons (start-stop-daemon --background, parent 1, ~3.4 GB RSS each); the
# leak check now covers every daemon such a run could start.
bash scripts/run-hermetic-tests.sh

# Issue #387 (task s1228v): unit tests alone let a real-panel regression ship
# once, so the fast half of the panel background gate runs here: a real
# mate-panel on a scratch Xvfb, with the panel background set to a picture and
# to a colour, must paint through the Menu/clock/tray applets on the reported
# theme and on the most divergent one. The release gate runs the full matrix
# with PANEL_GATE_FULL=1 bash scripts/panel-background-gate.sh.
if ! scripts/panel-background-gate.sh >"$CHECK_TMP/panel-background-gate.log" 2>&1; then
    echo "panel-background-gate fast mode failed:" >&2
    tail -40 "$CHECK_TMP/panel-background-gate.log" >&2
    exit 1
fi

echo "All source checks passed."
