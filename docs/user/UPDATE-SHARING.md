# Update sharing

Open **Spaced Update → Sharing** or **Spaced Bazaar → Preferences → BitTorrent sharing**
to set a computer-wide upload limit or
turn off BitTorrent entirely. Saving requires administrator authentication.
Every Spaced Linux machine defaults to **2 MB/s** (2,000,000 bytes per second,
about 16 Mbit/s) shared across all peers, packages and logged-in users.
The control accepts 1–1000 MB/s. Turning it off stops downloads from peers,
uploads and peer discovery. Regular APT updates still work.

Both apps read the same host setting when you open the controls. Save in
Update or choose Apply in Bazaar. Bazaar shows the controls when the Spaced
host helper is available. Only signed Spaced system packages use this
transport. Flatpak and AppImage downloads keep their usual sources.

The default applies to new installs, live sessions and existing systems
when they receive the sharing feature. A missing `/etc/spaced-update-upload`
means 2 MB/s. Saving Off writes `0`. Reboots and upgrades preserve that
choice and any custom rate. An unreadable or malformed setting disables
sharing until corrected. Administrators can also use these commands.

```sh
sudo /usr/lib/spaced-linux/spaced-peer-limit 5
sudo /usr/lib/spaced-linux/spaced-peer-limit 0
```

## Network and disk use

- The service shares public Spaced packages fetched by Spaced Update. A new
  installation has nothing to seed until its first eligible update.
  User documents, private torrents, Devuan packages, Flatpaks and ISO images
  are outside this feature.
- A single unprivileged sysvinit worker uses libtorrent's public DHT. Peers
  can observe IP addresses and torrent identifiers and infer package versions.
  Sharing continues when the window closes. On a metered connection, such as a
  phone hotspot, it pauses: no uploads and no search for other computers. The
  same window has a check box to share there as well (off by default).
  Protocol and discovery traffic can add overhead. The service does not open
  ports on the router or change firewall rules. Reachability depends on NAT.
- Verified seeds live under `/var/cache/spaced-peers` for up to seven days
  or until the signed release expires, whichever comes first. The seed budget
  is 512 MiB, with up to 512 MiB additional transient download space. A daily
  job prunes expired seeds. Disabling sharing stops transfers immediately
  and leaves existing cache files for cleanup.

## How packages travel

1. Both APT publishing scripts add `X-Spaced-BT1` before signing the
   Packages index. It contains base64-encoded BitTorrent v1 piece hashes
   in order, using 256 KiB pieces. The single-file torrent name is the
   lowercase SHA-256 of the package plus `.deb`. Clients construct the same
   torrent locally. No external torrent file, magnet link or tracker is accepted.
2. After the existing plan and restore-point checks, the updater intersects
   APT's requested URLs with the official stable Spaced index. It verifies the
   [official GitHub Pages InRelease](https://crhy.github.io/spaced-apt/dists/spaced/InRelease)
   over HTTPS once per eligible update transaction, using the shipped archive
   keyring. The signed release must be current and its size and SHA-256 for
   Packages must match the local uncompressed index. That index supplies the
   expected SHA-256 for each package, including local seed cache hits.
   If GitHub is unavailable, redirects the request, or the signature or index
   fails verification, Spaced skips the peer cache and uses ordinary APT.
   Old indexes without piece data also fall back to APT.
3. The unprivileged worker writes into a separate incoming directory. After
   12 seconds without progress or two minutes total the updater uses APT
   for unfinished files. For each completed file the helper checks size and
   SHA-256 while copying to a private temporary file and checks expiry again
   before atomically moving it into the APT cache. The normal APT download and install steps still run.
4. After APT finishes downloading, the helper rechecks the packages before
   caching seeds. The first machine can therefore bootstrap a swarm from
   HTTPS. A peer supplies package data only. A working signed APT index is
   still required.

## Validation before release

Run `bash scripts/check.sh`, `bash scripts/tests/test-spaced-peers.sh` and
`python3 -B -m unittest discover -s tests -p test_spaced_peers.py` with
`python3-libtorrent` installed. The last test uses two loopback sessions
with public discovery disabled.

Before publishing a release, use two disposable installations and a signed
candidate repository. Confirm default and upgraded states, first download
from origin, subsequent discovery across hosts, a verified peer cache hit,
and a normal update with discovery blocked. Check combined upload traffic
with multiple receivers. Change the limit during a transfer, turn it off,
reboot and verify that the worker remains stopped. Reinstall the settings
package and verify that Off and custom rates survive. Check the same default
in a live session. Do not infer public DHT reachability from a loopback test.
