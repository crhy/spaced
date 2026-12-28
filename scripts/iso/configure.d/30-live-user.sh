#!/bin/bash
set -euo pipefail

for group in autologin bluetooth lpadmin netdev scanner; do
    getent group "$group" >/dev/null || groupadd --system "$group"
done

id -u user >/dev/null 2>&1 || useradd -m -s /bin/bash user
echo "user:1" | chpasswd
echo "root:spaced" | chpasswd
usermod -aG sudo,audio,video,plugdev,netdev,sambashare user
# Existing issue #297 policy; intentionally unchanged in this revision.
chmod 0711 /home/user
printf 'user ALL=(ALL:ALL) NOPASSWD: ALL\n' > /etc/sudoers.d/spaced-live
chmod 0440 /etc/sudoers.d/spaced-live

cp -a /etc/skel/. /home/user/
find /home/user/Desktop -maxdepth 1 -type f ! -name install-spaced-linux.desktop -delete
cat > "/home/user/Desktop/Live session passwords.txt" <<'LIVE_PASSWORDS'
Spaced Linux live session: passwords and rescue tools
Live user "user", password: 1
Root account "root", password: spaced
sudo needs no password in the live session.
These passwords exist only on this live USB; an installed system uses the
passwords chosen in the installer and locks the root account.
Rescue tools are included: GParted, TestDisk, ddrescue, smartctl.
LIVE_PASSWORDS
chown -R user:user /home/user

# live-config builds the locale and sets the time zone at every live start, which
# takes over a second (issue #610). Do it once here. Its configuration file below
# skips both steps, unless the boot command line asks for another locale or zone.
if [ -e /etc/locale.gen ]; then
    sed -i 's/^# *\(en_US.UTF-8 UTF-8\)/\1/' /etc/locale.gen
    locale-gen --keep-existing
    echo 'LANG=en_US.UTF-8' > /etc/default/locale
fi
echo 'Etc/UTC' > /etc/timezone
ln -sf /usr/share/zoneinfo/Etc/UTC /etc/localtime
install -d /etc/live/config.conf.d
prepared=/etc/live/config.conf.d/spaced-prepared.conf
cat > "$prepared" <<'LIVE_CONFIG'
# Read by live-config at the start of every step (issue #610).
IFS= read -r spaced_cmdline < /proc/cmdline || spaced_cmdline=
case " $spaced_cmdline " in
    *" timezone="*|*" live-config.timezone="*) ;;
    *) mkdir -p /var/lib/live/config && touch /var/lib/live/config/tzdata ;;
esac
LIVE_CONFIG
# A missing locale.gen or an absent entry can leave locale-gen with nothing
# to build. Let live-config handle locales normally in that case.
if locale -a | grep -ix 'en_US\.utf8' >/dev/null; then
    cat >> "$prepared" <<'LIVE_CONFIG'
case " $spaced_cmdline " in
    *" locales="*|*" live-config.locales="*) ;;
    *) mkdir -p /var/lib/live/config && touch /var/lib/live/config/locales ;;
esac
LIVE_CONFIG
fi
echo 'unset spaced_cmdline' >> "$prepared"
