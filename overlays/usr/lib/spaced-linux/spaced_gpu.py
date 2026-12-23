"""GPU discovery and conservative desktop trials (no GTK dependency).

PCI addresses are identities; DRM and NVIDIA enumeration order is not.
"""
import csv
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time


PCI = re.compile(r"^[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]$")
STATE = Path('/var/lib/spaced-gpu-manager/trial.json')
CONFIG = Path('/etc/X11/xorg.conf.d/90-spaced-gpu-manager.conf')
# The keep window starts at LOGIN, not boot (issue #439): three minutes from
# the session start, or a generous boot cap when nobody ever logs in.
CONFIRM_SECONDS = 180
BOOT_CAP_SECONDS = 900

VENDORS = {'0x10de': 'NVIDIA', '0x1002': 'AMD', '0x8086': 'Intel',
           '0x102b': 'Matrox', '0x1a03': 'ASPEED', '0x537c': 'Moore Threads',
           '0x1106': 'VIA'}
FAMILIES = {'NVIDIA': 'NVIDIA', 'AMD': 'AMD', 'Intel': 'Intel'}
# issue #426 review: Intel makes discrete cards too (Arc), and discrete is a
# bus position, not a vendor. Intel/AMD/NVIDIA/Matrox/ASPEED/Moore Threads/VIA
# are separated by PCI class and bus position, never by vendor alone.
ONBOARD_VENDORS = {'ASPEED'}  # BMC graphics sits on the management SoC's own board


def pcie_generation(speed):
    """'16.0 GT/s PCIe' -> 'PCIe 4.0'; '' when the kernel does not report it."""
    match = re.match(r'([0-9.]+)\s*GT/s', str(speed))
    if not match:
        return ''
    return {'2.5': 'PCIe 1.0', '5.0': 'PCIe 2.0', '8.0': 'PCIe 3.0',
            '16.0': 'PCIe 4.0', '32.0': 'PCIe 5.0'}.get(match.group(1), '')


def boot_seconds():
    """Elapsed boot time, including suspend; independent of wall-clock corrections."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def read(path, default=''):
    try:
        return Path(path).read_text().strip()
    except (OSError, UnicodeError):
        return default


def command(args):
    try:
        result = subprocess.run(args, capture_output=True, text=True,
                                errors='replace', timeout=8, check=False)
        return result.stdout if result.returncode == 0 else ''
    except (OSError, subprocess.TimeoutExpired):
        return ''


def normalize_pci(value):
    value = value.strip().lower()
    if re.fullmatch(r'[0-9a-f]{8}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]', value):
        value = value[4:]
    return value if PCI.fullmatch(value) else None


def friendly_name(description, vendor):
    """'VGA compatible controller [0300]: Advanced Micro Devices, Inc. [AMD/ATI]
    Raphael [Radeon 610M] [1002:164e] (rev cb)' -> 'AMD Radeon 610M'."""
    text = description.split(': ', 1)[-1]
    text = re.sub(r'\s*\(rev [^)]*\)', '', text)
    text = re.sub(r'\s*\[[0-9a-fA-F]{4}:[0-9a-fA-F]{4}\]', '', text).strip()
    brackets = [b for b in re.findall(r'\[([^\]]+)\]', text) if b not in ('AMD/ATI', 'AMD')]
    if brackets:
        name = brackets[-1]
        family = FAMILIES.get(vendor, vendor)
        return name if name.lower().startswith(family.lower()) else f'{family} {name}'
    return text or f'{vendor} graphics'


def human_socket(name):
    """'HDMI-A-2' -> 'HDMI 2': the honest kind-number spelling (DESIGN 6)."""
    kind, _, number = name.partition('-')
    kind = {'HDMI': 'HDMI', 'DP': 'DisplayPort', 'DVI': 'DVI', 'eDP': 'built-in screen',
            'VGA': 'VGA', 'TV': 'TV', 'Unknown': 'socket'}.get(kind, kind)
    if kind == 'built-in screen':
        return kind
    digits = ''.join(ch for ch in number if ch.isdigit())
    return f'{kind} {digits}' if digits else kind


def display_connected(gpu):
    """Drives a screen: an enabled port (KMS drivers), else a connected one
    (NVIDIA without kernel modesetting reports enabled=disabled, #439)."""
    connectors = gpu.get('connectors', [])
    return (any(c.get('enabled') == 'enabled' for c in connectors),
            any(c.get('status') == 'connected' for c in connectors))


def connected_socket(gpu):
    """The connector a screen is actually in on this card, if any."""
    for connector in gpu.get('connectors', []):
        if connector.get('status') == 'connected' or connector.get('enabled') == 'enabled':
            return connector.get('name', '')
    return ''


def cable_back_text(state):
    """Tell the user which socket the cable must return to if they want the
    old card back (issue #439: the revert is automatic, the cable is not)."""
    previous = state.get('previous_desktop') or {}
    name = previous.get('name')
    if not name:
        return ''
    socket = previous.get('socket')
    if socket:
        return (f'If you want the old card back, move the cable back to '
                f'{human_socket(socket)} on the {name}.')
    return f'If you want the old card back, move the cable back to the {name}.'


def memory_of(gpu):
    """(total MiB, used MiB, shared?) - built-in graphics have a small reserved
    slice plus the system RAM they borrow (GTT); rhY wants that use shown too."""
    total, used = gpu.get('vram_total'), gpu.get('vram_used')
    if gpu.get('integrated'):
        if not total and not gpu.get('gtt_total'):
            return None, None, True  # Intel i915 reports no memory figures
        return ((total or 0) + (gpu.get('gtt_total') or 0),
                (used or 0) + (gpu.get('gtt_used') or 0), True)
    return total, used, False


def memory_text(gpu):
    """Card memory as (text, fraction used, total GB), or None when unknown."""
    total, used, _shared = memory_of(gpu)
    if not total:
        return None
    # vram values are MiB; show used/total in GB with one decimal on the used
    # side (issue #426 review, G4): 300 MiB of 16 GiB is "0.3 / 16 GB", not
    # "300 / 16 GB". Under 1 GB of use on shared memory reads in MB, so a
    # built-in GPU's activity stays visible ("38 MB / 47 GB").
    total_gb = round(total / 1024)
    used_gb = round((used or 0) / 1024, 1)
    fraction = min(1.0, max(0.0, (used or 0) / total)) if used is not None else 0
    if _shared and (used or 0) < 1024:
        return f'{int(used or 0)} MB / {total_gb:d} GB', fraction, total_gb
    return f'{used_gb:.1f} / {total_gb:d} GB', fraction, total_gb


def discover(sysroot=Path('/sys'), runner=command):
    names = {}
    for line in runner(['lspci', '-Dnn']).splitlines():
        address, _, description = line.partition(' ')
        names[address.lower()] = description
    nvidia = {}
    uuids = {}
    for row in csv.reader(runner(['nvidia-smi', '--query-gpu=pci.bus_id,uuid',
                                 '--format=csv,noheader']).splitlines()):
        if len(row) == 2 and normalize_pci(row[0]):
            value = row[1].strip()
            if re.fullmatch(r'GPU-[0-9a-fA-F-]{36}', value):
                uuids[normalize_pci(row[0])] = value
    output = runner(['nvidia-smi', '--query-gpu=pci.bus_id,name,memory.total,memory.used,driver_version',
                     '--format=csv,noheader,nounits'])
    for row in csv.reader(output.splitlines()):
        if len(row) == 5 and normalize_pci(row[0]):
            nvidia[normalize_pci(row[0])] = [item.strip() for item in row[1:]]
    result = []
    for device in sorted((sysroot / 'bus/pci/devices').glob('*')):
        if not PCI.fullmatch(device.name) or not read(device / 'class').startswith('0x03'):
            continue
        vendor = VENDORS.get(read(device / 'vendor'), 'Other')
        class_code = read(device / 'class')
        # Bus position decides discrete vs on-board (issue #426): a device that
        # enumerates on the root bus (00:xx.0) is on the CPU/board itself; one
        # behind a PCIe bridge (bus 01 and up) is an add-in or offload card.
        # A 3D controller (class 0x0302) has no display engine at all: discrete.
        # A Ryzen's built-in Radeon sits behind the CPU's "Internal GPP Bridge"
        # ("Internal PCIe GPP Bridge" on Raven to Cezanne, Van Gogh and Krackan, #528)
        # on a bus of its own (10:00.0 on a 7800X3D), not on the root bus.
        parent = device.resolve().parent.name
        integrated = vendor in ONBOARD_VENDORS or bool(
            re.search(r'Internal (PCIe )?GPP Bridge', names.get(parent, ''))) or (
            int(device.name.split(':')[1], 16) == 0 and not class_code.startswith('0x0302'))
        driver = (device / 'driver').resolve().name if (device / 'driver').exists() else 'Not bound'
        connectors = []
        for card in sorted((device / 'drm').glob('card[0-9]*')):
            if not re.fullmatch(r'card\d+', card.name):
                continue
            for connector in sorted((sysroot / 'class/drm').glob(card.name + '-*')):
                if connector.name[len(card.name)+1:].startswith('Writeback'):
                    continue  # a KMS writeback output is internal, not a socket
                connectors.append({'name': connector.name[len(card.name)+1:],
                                   'status': read(connector / 'status', 'unknown'),
                                   'enabled': read(connector / 'enabled', 'unknown'),
                                   'mode': read(connector / 'modes', '').split('\n')[0]})
        link_speed = read(device / 'current_link_speed', 'Unknown')
        link_max = read(device / 'max_link_speed', '') or link_speed
        link_width = read(device / 'current_link_width', '?')
        link_width_max = read(device / 'max_link_width', '') or link_width
        gpu = dict(pci=device.name, vendor=vendor, family=FAMILIES.get(vendor, 'Other'),
                   integrated=integrated, class_code=class_code,
                   name=friendly_name(names.get(device.name, ''), vendor),
                   driver=driver, driver_version=read(sysroot / 'module' / driver / 'version', 'Kernel driver'),
                   boot_vga=read(device / 'boot_vga') == '1', connectors=connectors,
                   vram_total=None, vram_used=None, gtt_total=None, gtt_used=None,
                   uuid=uuids.get(device.name),
                   link_speed=link_speed, link_speed_max=link_max,
                   link_width=link_width, link_width_max=link_width_max,
                   link=link_speed + ' × ' + link_width)
        for field, attribute in [('vram_total', 'mem_info_vram_total'), ('vram_used', 'mem_info_vram_used'),
                                 ('gtt_total', 'mem_info_gtt_total'), ('gtt_used', 'mem_info_gtt_used')]:
            value = read(device / attribute)
            if value.isdigit():
                gpu[field] = int(value) / (1024 * 1024)
        if device.name in nvidia:
            gpu['name'], total, used, gpu['driver_version'] = nvidia[device.name]
            for field, value in [('vram_total', total), ('vram_used', used)]:
                try:
                    gpu[field] = float(value)
                except ValueError:
                    pass
        result.append(gpu)
    return sorted(result, key=lambda gpu: (not display_connected(gpu)[0], not display_connected(gpu)[1],
                                            not gpu['boot_vga'], gpu['pci']))


def recommendation(gpus):
    display = [g for g in gpus if any(c['status'] == 'connected' for c in g['connectors'])]
    alternatives = [g for g in gpus if g.get('family', g['vendor']) in ('AMD', 'Intel') and g not in display]
    if any(g.get('family', g['vendor']) == 'NVIDIA' for g in display) and alternatives:
        on_board = [g for g in alternatives if g.get('integrated')]
        where = ("the sockets on your motherboard's group" if on_board else "that card's sockets")
        return ('An AMD/Intel GPU may be able to drive the desktop and leave more NVIDIA VRAM for games or AI. '
                'Move the monitor cable to ' + where + ' first and refresh. A connected port is required for a desktop trial. '
                'Port names identify connectors, not their physical location on your case; memory savings are workload-dependent.')
    return ('Keep a monitor connected to the desktop GPU. Games can use render offload; compute applications '
            'select their own devices. Connected outputs do not prove which GPU renders every application.')


def offload_environment(gpu, gpus):
    if gpu['driver'] == 'nvidia':
        if sum(g['driver'] == 'nvidia' for g in gpus) != 1:
            raise ValueError('Multiple NVIDIA GPUs: automatic provider-to-PCI mapping is not verified. '
                             'Choose the provider in the application; this launcher will not guess.')
        return {'__NV_PRIME_RENDER_OFFLOAD': '1', '__GLX_VENDOR_LIBRARY_NAME': 'nvidia',
                '__VK_LAYER_NV_optimus': 'NVIDIA_only'}
    if gpu['driver'] in ('amdgpu', 'radeon', 'i915', 'xe', 'nouveau'):
        return {'DRI_PRIME': 'pci-' + gpu['pci'].replace(':', '_').replace('.', '_')}
    raise ValueError('Render offload is unavailable for this driver.')


UUID_RE = re.compile(r'GPU-[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}')


def valid_uuid(uuid):
    """True when the string is a real NVIDIA GPU UUID; never guess."""
    return bool(UUID_RE.fullmatch(uuid or ''))


def compute_environment(gpu):
    """Select one physical CUDA device without relying on unstable GPU indices."""
    uuid = gpu.get('uuid') or ''
    if gpu['driver'] != 'nvidia':
        raise ValueError('This device does not use the NVIDIA CUDA driver. Select it inside your '
                          'ROCm, OpenCL or other compute application; those device indices are not PCI indices.')
    if not valid_uuid(uuid):
        raise ValueError('A verified NVIDIA GPU UUID is unavailable. Refresh after repairing the driver; '
                          'GPU Manager will not guess a compute device index.')
    return {'CUDA_VISIBLE_DEVICES': uuid}


ROLES = ('Desktop', 'AI & compute', 'Games', 'Off')


def desktop_gpu(gpus):
    """The card that draws the desktop: enabled port, connected port, boot_vga."""
    for rank in (0, 1):
        found = next((g for g in gpus if display_connected(g)[rank]), None)
        if found:
            return found
    return next((g for g in gpus if g.get('boot_vga')), None)


def load_roles(path):
    """Read the roles JSON file. Old string form is normalised to a list.
    Bad or missing file -> {} (the caller logs the reason)."""
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError, UnicodeError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get('roles'), dict):
        return {}
    roles = {}
    for pci, value in data['roles'].items():
        if isinstance(value, str):
            value = [value]
        if isinstance(value, list):
            roles[pci] = value
    return roles


def session_environment(gpus, roles):
    """Rule 1: CUDA environment for AI & compute cards.

    Returns a dict with env vars and a '_reasons' list for anything skipped.
    If no card has the AI role, returns only the reasons (nothing to export).
    """
    reasons = []
    env = {}
    ai_cards = [g for g in gpus
                if 'AI & compute' in (roles.get(g['pci']) or [])
                and 'Off' not in (roles.get(g['pci']) or [])]
    if not ai_cards:
        env['_reasons'] = ['No card has the AI & compute role; nothing changes.']
        return env

    nvidia_ai = sorted([g for g in ai_cards if g.get('driver') == 'nvidia'],
                       key=lambda g: g['pci'])
    non_nvidia_ai = [g for g in ai_cards if g.get('driver') != 'nvidia']

    for g in non_nvidia_ai:
        reasons.append(
            f"{g['name']} ({g['pci']}) is not NVIDIA; CUDA does not apply to it. "
            "ROCm and OpenCL pick their own device.")

    # A card whose driver is still loading has no UUID yet. The caller must not
    # keep such an answer for the whole boot (issue #533).
    env['_incomplete'] = any(g.get('vendor') == 'NVIDIA' and g.get('driver') == 'Not bound'
                             for g in non_nvidia_ai)
    uuids = []
    for g in nvidia_ai:
        uuid = g.get('uuid') or ''
        if valid_uuid(uuid):
            uuids.append(uuid)
        else:
            env['_incomplete'] = True
            reasons.append(
                f"{g['name']} ({g['pci']}) has no valid GPU UUID; "
                "it is hidden from CUDA programs until the driver is repaired.")

    if uuids:
        env['CUDA_DEVICE_ORDER'] = 'PCI_BUS_ID'
        env['CUDA_VISIBLE_DEVICES'] = ','.join(uuids)
    elif nvidia_ai:
        # Every NVIDIA card ticked for AI lacks a valid UUID. An UNSET variable
        # would expose every card to CUDA, contradicting the "hidden" reason
        # above; an EMPTY value is what hides them (NVIDIA CUDA docs).
        env['CUDA_DEVICE_ORDER'] = 'PCI_BUS_ID'
        env['CUDA_VISIBLE_DEVICES'] = ''

    env['_reasons'] = reasons
    return env


def game_environment(gpus, roles, desktop):
    """Rule 2: Game launch environment for the Games card.

    Returns a dict with env vars and a '_reasons' list for anything skipped.
    If no card has the Games role, or the Games card is the desktop card,
    returns only the reasons (nothing to export).
    """
    reasons = []
    env = {}
    games_cards = [g for g in gpus
                   if 'Games' in (roles.get(g['pci']) or [])
                   and 'Off' not in (roles.get(g['pci']) or [])]
    if not games_cards:
        env['_reasons'] = ['No card has the Games role; nothing changes.']
        return env

    games_cards.sort(key=lambda g: g.get('vram_total') or 0, reverse=True)
    game_card = games_cards[0]

    if desktop and game_card['pci'] == desktop['pci']:
        env['_reasons'] = ['The Games card is the desktop card; nothing to change.']
        return env

    nvidia_count = sum(1 for g in gpus if g.get('driver') == 'nvidia')

    if game_card.get('driver') == 'nvidia':
        if nvidia_count == 1:
            try:
                env.update(offload_environment(game_card, gpus))
            except ValueError as error:
                reasons.append(f'PRIME offload skipped: {error}')
        else:
            reasons.append(
                'Two NVIDIA cards: the PRIME provider is not guessed. '
                'DXVK and VKD3D select the card by name instead.')
        env['DXVK_FILTER_DEVICE_NAME'] = game_card['name']
        env['VKD3D_FILTER_DEVICE_NAME'] = game_card['name']
    elif game_card.get('driver') in ('amdgpu', 'radeon', 'i915', 'xe', 'nouveau'):
        try:
            env.update(offload_environment(game_card, gpus))
        except ValueError as error:
            reasons.append(f'DRI_PRIME skipped: {error}')
    else:
        reasons.append(
            f"Game card {game_card['name']} uses driver "
            f"'{game_card.get('driver', 'unknown')}'; no render offload is available.")

    env['_reasons'] = reasons
    return env


def explain_roles(gpus, roles, desktop):
    """Plain-language lines for the GPU Manager UI after saving roles."""
    lines = []
    session = session_environment(gpus, roles)
    game = game_environment(gpus, roles, desktop)
    for reason in session.get('_reasons', []):
        lines.append(reason)
    for reason in game.get('_reasons', []):
        lines.append(reason)
    if session.get('CUDA_VISIBLE_DEVICES'):
        uuids = session['CUDA_VISIBLE_DEVICES'].split(',')
        names = [g['name'] for g in gpus
                 if g.get('uuid') in uuids]
        lines.append('AI programs see: ' + ', '.join(names)
                     + '. Cards not ticked for AI are hidden from them.')
    if game and not any(k.startswith('_') for k in game) or \
       (game and any(k in ('DRI_PRIME', '__NV_PRIME_RENDER_OFFLOAD') for k in game)):
        game_card = None
        games_cards = [g for g in gpus
                       if 'Games' in (roles.get(g['pci']) or [])
                       and 'Off' not in (roles.get(g['pci']) or [])]
        if games_cards:
            games_cards.sort(key=lambda g: g.get('vram_total') or 0, reverse=True)
            game_card = games_cards[0]
        if game_card and desktop and game_card['pci'] != desktop['pci']:
            lines.append(f"Games launch on {game_card['name']}.")
    lines.append('Roles apply at your next login.')
    return lines


def xorg_config(gpu):
    if not PCI.fullmatch(gpu['pci']):
        raise ValueError('Invalid PCI address')
    domain, bus, slot = gpu['pci'].split(':')
    device, function = slot.split('.')
    bus_id = f"PCI:{int(bus, 16)}@{int(domain, 16)}:{int(device, 16)}:{int(function, 16)}"
    driver = {'amdgpu': 'amdgpu', 'radeon': 'radeon', 'i915': 'modesetting',
              'xe': 'modesetting', 'nvidia': 'nvidia', 'ast': 'modesetting',
              'nouveau': 'modesetting', 'vmwgfx': 'modesetting'}.get(gpu['driver'])
    if not driver:
        raise ValueError('This GPU has no supported active desktop driver. Repair drivers first.')
    return (f'# Managed by Spaced GPU Manager; use Revert to restore the previous configuration.\n'
            f'Section "Device"\n    Identifier "SpacedDesktopGPU"\n    Driver "{driver}"\n'
            f'    BusID "{bus_id}"\nEndSection\n'
            'Section "Screen"\n    Identifier "SpacedDesktopScreen"\n'
            '    Device "SpacedDesktopGPU"\nEndSection\n'
            'Section "ServerLayout"\n    Identifier "SpacedDesktopLayout"\n'
            '    Screen 0 "SpacedDesktopScreen"\n    Option "AllowNVIDIAGPUScreens" "true"\nEndSection\n')


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.gpu-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            stream.write(content)
            stream.flush()
            os.fchmod(stream.fileno(), 0o644)
            os.fsync(stream.fileno())
        os.replace(name, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def driver_reboot_pending(directory, boot, boot_started, runner=command):
    """Legacy recovery markers are empty; use their mtime, never a user's ack."""
    for name in ('reboot-required', 'recovery-reboot-required'):
        marker = directory / name
        if not marker.exists():
            continue
        values = dict(line.split('=', 1) for line in read(marker).splitlines() if '=' in line)
        if values.get('boot_id') == boot or marker.stat().st_mtime >= boot_started:
            return True
        if name == 'reboot-required' and not runner(['nvidia-smi', '-L']).strip():
            return True
    return False


class Trial:
    """Callers hold the shared driver lock. Root is injectable for isolated tests only."""
    def __init__(self, root=Path('/')):
        self.root = root
        self.state = root / str(STATE).lstrip('/')
        self.config = root / str(CONFIG).lstrip('/')

    def load(self):
        if not self.state.exists():
            return {}
        return json.loads(self.state.read_text())

    def save(self, state):
        atomic_write(self.state, json.dumps(state, indent=2) + '\n')

    def stage(self, gpu, boot, previous_desktop=None, power=None):
        state = self.load()
        if state.get('phase') in ('staged', 'trial'):
            raise ValueError('Confirm or revert the existing desktop trial first.')
        if self.config.is_symlink():
            raise ValueError('The managed Xorg path is a symlink. Leave administrator configuration unchanged.')
        for path in [self.root / 'etc/X11/xorg.conf',
                     *(self.root / 'etc/X11/xorg.conf.d').glob('*.conf'),
                     *(self.root / 'usr/share/X11/xorg.conf.d').glob('*.conf')]:
            if path == self.config:
                continue
            if re.search(r'^\s*Section\s+"(?:Device|Screen|ServerLayout)"', read(path), re.I | re.M):
                raise ValueError(f'Custom Xorg layout in {path.name}; manual review is required.')
        expected = state.get('previous') if state.get('phase') == 'reverted' else state.get('candidate')
        if self.config.exists() and (not state or self.config.read_text() != expected):
            raise ValueError('The managed Xorg file has external edits. It will not be overwritten.')
        # Issue #439: the move is prepared BEFORE the cable is moved (the PC is
        # off while it moves), so the target card need not report a connected
        # socket yet. A card with no sockets at all still cannot be a desktop
        # card; the login-time keep window and the boot cap are the safety net.
        if not gpu.get('connectors'):
            raise ValueError('This card has no display sockets; it cannot drive a screen.')
        candidate = xorg_config(gpu)
        state = dict(phase='staged', pci=gpu['pci'], name=gpu.get('name', ''),
                     staged_boot=boot,
                     previous=self.config.read_text() if self.config.exists() else None,
                     candidate=candidate)
        if power:
            state['power'] = power
        if previous_desktop:
            state['previous_desktop'] = {'pci': previous_desktop.get('pci', ''),
                                         'name': previous_desktop.get('name', ''),
                                         'socket': connected_socket(previous_desktop)}
        # Journal before configuration: a power loss is recoverable at every step.
        self.save(state)
        atomic_write(self.config, candidate)
        return state

    def revert(self):
        state = self.load()
        if state.get('phase') not in ('staged', 'trial', 'confirmed'):
            raise ValueError('No desktop assignment is available to revert.')
        if self.config.is_symlink():
            raise ValueError('Refusing to replace an administrator symlink.')
        current = self.config.read_text() if self.config.exists() else None
        if current not in (state['candidate'], state['previous']):
            raise ValueError('Xorg configuration changed outside GPU Manager; automatic rollback cannot overwrite it.')
        if state['previous'] is None:
            self.config.unlink(missing_ok=True)
            if self.config.parent.exists():
                directory = os.open(self.config.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
        else:
            atomic_write(self.config, state['previous'])
        state['phase'] = 'reverted'
        self.save(state)
        return state

    def begin_boot(self, boot):
        """Arm the trial for this boot. The deadline is the boot cap; the
        watchdog replaces it with login time + CONFIRM_SECONDS when the session
        starts. A hard reset (or power loss) before or during the trial must
        not burn the window, so a trial left by another boot is re-armed fresh
        instead of failing closed (issue #439)."""
        state = self.load()
        if state.get('phase') == 'staged' and state['staged_boot'] != boot:
            state.update(phase='trial', trial_boot=boot, login_boot_seconds=None,
                         deadline_boot_seconds=boot_seconds() + BOOT_CAP_SECONDS)
            self.save(state)
            return True
        if state.get('phase') == 'trial' and state.get('trial_boot') != boot:
            state.update(trial_boot=boot, login_boot_seconds=None,
                         deadline_boot_seconds=boot_seconds() + BOOT_CAP_SECONDS)
            self.save(state)
            return True
        return state.get('phase') == 'trial'

    def confirm(self, boot):
        state = self.load()
        if state.get('phase') != 'trial' or state.get('trial_boot') != boot:
            raise ValueError('Boot into the desktop trial before confirming it.')
        if boot_seconds() >= state.get('deadline_boot_seconds', 0):
            raise ValueError('The desktop trial has expired. Wait for recovery before trying again.')
        if self.config.is_symlink() or read(self.config) != state['candidate'].strip():
            raise ValueError('The trial configuration changed; confirmation is unsafe.')
        state['phase'] = 'confirmed'
        self.save(state)


def driver_lock(wait=False):
    path = Path('/var/lib/spaced-nvidia-installer/transaction.lock')
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.open('a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
    except OSError:
        lock.close()
        raise ValueError('Another graphics operation is running. Try again after it finishes.')
    return lock
