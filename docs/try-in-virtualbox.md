# Trying Spaced Linux in VirtualBox

The try-out image is a complete, installed Spaced Linux 11.26.4 system on a
virtual disk: download it, point VirtualBox at it, and boot. No ISO, no
installer, no partitioning — the system is already installed and boots
straight to the login screen.

## Download and verify

Get `spaced-linux-11.26.4-amd64.vdi.xz` (and its `spaced-linux-11.26.4-amd64.vdi.xz.sha256`)
from the Spaced Linux 11.26.4 release page, next to the ISO. If the download
arrives as several `…vdi.xz.part-*` files, join them first:

```bash
cat spaced-linux-11.26.4-amd64.vdi.xz.part-* > spaced-linux-11.26.4-amd64.vdi.xz
```

Check the archive, then unpack it (this needs a few GB of free disk and some
patience — `-9` compression takes a while to unpack):

```bash
sha256sum -c spaced-linux-11.26.4-amd64.vdi.xz.sha256
unxz spaced-linux-11.26.4-amd64.vdi.xz
```

`sha256sum -c` must print `OK` before you go on. The result is the single file
`spaced-linux-11.26.4-amd64.vdi`.

## Boot it in VirtualBox

1. **Machine → New**, type **Linux**, version **Debian (64-bit)**.
2. Memory: **4096 MB**; processors: **2**.
3. Hard disk: **Use an existing virtual hard disk file**, and pick
   `spaced-linux-11.26.4-amd64.vdi`.
4. Settings → System → Motherboard: leave **EFI disabled** (the image boots
   through its BIOS boot loader; an EFI VM will not find a bootable disk).
5. Start the machine. The first boot takes a few seconds longer than later
   ones: the image gives your copy its own machine identity and SSH host keys
   on first boot, then never does it again.

The disk is 20 GB virtual and grows to fit what the system writes, so give it
room on the host before you start.

## Log in

The demo account is:

| field | value |
|---|---|
| user | `spaced` |
| password | `spaced` |

The first login forces a password change — pick whatever you like; it is your
copy. The `spaced` account is in `sudo`, and the root account is locked, so
`sudo -i` after setting your own password is the way to act as root.

The system is a normal installed Spaced Linux: sysvinit, MATE desktop, and it
remembers everything you do in it. Delete the virtual disk whenever you are
done and the whole experiment is gone.

## SSH in (optional)

The image has the OpenSSH server enabled. With the default NAT network you
can reach it from the host after a port forward, e.g. in the VM's
Settings → Network → Adapter 1 → Advanced → Port forwarding, forwarding host
port 2222 to guest port 22:

```bash
ssh spaced@127.0.0.1 -p 2222
```

The first login changes the password there as well.