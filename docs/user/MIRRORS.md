# apt mirrors

Issue #451: "cannot find how to change mirrors". This document is the answer:
where the Spaced mirror is set, how to see it, and how to change it.

## The Spaced source

Spaced Linux downloads its own packages from one Spaced apt source. On an
installed system it lives in `/etc/apt/sources.list.d/spaced-apt.list`:

    deb [signed-by=/usr/share/keyrings/spaced-archive-keyring.gpg] https://crhy.github.io/spaced-apt spaced main

The default mirror is `https://crhy.github.io/spaced-apt`, the Spaced APT
repository on GitHub Pages. Older installs may also carry a deb822 copy in
`/etc/apt/sources.list.d/spaced-apt.sources`; `spaced-mirrors` keeps the two
in step. The ISO build mirror is fixed in `live-build/auto/config` and is only
used while building the ISO; it is not what an installed system reads.

## Seeing the mirror

    spaced-mirrors show

This prints the Spaced source file(s) and the mirror in use, the Devuan source
file(s) and the Devuan mirror in use, and says how to change both. Reading needs
no administrator rights.

## Changing the mirror

    spaced-mirrors set https://your-mirror.example/spaced-apt

Setting the mirror needs administrator rights (prefix the command with
`sudo`). It rewrites only the URI of the Spaced source, in both the one-line
`.list` file and the deb822 `.sources` file when that exists, and keeps the
signing key, suite and components. Rules:

- Only http and https addresses are accepted; anything else is refused.
- No other file in `/etc/apt/sources.list.d` is ever touched.
- A Spaced source that has been customized (a different suite, component,
  key, or extra options) is left alone, and the command says so.

## Change the Devuan mirror

The base system's Devuan packages come from a Devuan mirror, usually
`http://deb.devuan.org/merged`, set in `/etc/apt/sources.list` (or a deb822
`.sources` file). To point them at a different mirror:

    sudo spaced-mirrors set-devuan http://<mirror>/merged
    sudo apt update

The address must be http or https and must end in `/merged`. The command
rewrites only the Devuan `ceres` source URI, on `deb`, `deb-src` and commented
`#deb` lines and deb822 `URIs:` lines, keeping the suite, components, options
and comments, and leaves every other repository byte-identical. A mirror list
is at https://www.devuan.org/get-devuan.

## Broken mirrors

Spaced Update waits out a broken or out-of-sync mirror instead of forcing an
upgrade: when the repositories are between coordinated uploads it tells you
to wait for the mirrors to settle, refresh, and retry. If the default mirror
is simply unreachable from your network, point Spaced at a working mirror
with `spaced-mirrors set`.