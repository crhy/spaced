"""No host graphics changes: all trial mutations use a temporary filesystem."""
import importlib.util
from contextlib import nullcontext
import importlib.machinery
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'overlays/usr/lib/spaced-linux'
spec = importlib.util.spec_from_file_location('spaced_gpu', LIB / 'spaced_gpu.py')
gpu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gpu)
loader = importlib.machinery.SourceFileLoader('gpu_helper_test', str(LIB / 'spaced-gpu-helper'))
helper_spec = importlib.util.spec_from_loader(loader.name, loader)
helper = importlib.util.module_from_spec(helper_spec)
with patch.dict(sys.modules, spaced_gpu=gpu), patch.object(sys, 'path', list(sys.path)):
    loader.exec_module(helper)


def device(pci='0000:10:00.0', driver='amdgpu'):
    return dict(pci=pci, driver=driver, vendor='AMD' if driver == 'amdgpu' else 'NVIDIA',
                connectors=[dict(status='connected', enabled='enabled', name='HDMI-A-1')])


class DiscoveryTests(unittest.TestCase):
    def test_compute_uses_uuid_not_enumeration(self):
        card = device(driver='nvidia')
        card['uuid'] = 'GPU-b38e5856-b893-b0e3-5e2e-74253b1fe303'
        self.assertEqual(gpu.compute_environment(card), {'CUDA_VISIBLE_DEVICES': card['uuid']})

    def test_compute_missing_or_invalid_identity_refused(self):
        for value in (None, '0', 'GPU-; touch /tmp/unsafe', 'GPU-' + '-' * 36):
            card = dict(device(driver='nvidia'), uuid=value)
            with self.assertRaises(ValueError):
                gpu.compute_environment(card)

    def test_non_cuda_driver_refused(self):
        with self.assertRaisesRegex(ValueError, 'ROCm'):
            gpu.compute_environment(device())

    def test_pci_normalization(self):
        self.assertEqual(gpu.normalize_pci('00000000:0A:00.0'), '0000:0a:00.0')
        self.assertIsNone(gpu.normalize_pci('0000:01:00.0\nSection "Device"'))

    def test_missing_tools(self):
        with patch.object(gpu.subprocess, 'run', side_effect=FileNotFoundError):
            self.assertEqual(gpu.command(['missing']), '')

    def test_hung_driver_probe(self):
        with patch.object(gpu.subprocess, 'run', side_effect=subprocess.TimeoutExpired('nvidia-smi', 8)):
            self.assertEqual(gpu.command(['nvidia-smi']), '')

    def test_identity_not_nvidia_order(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for address in ('0000:01:00.0', '0000:08:00.0'):
                path = root / 'bus/pci/devices' / address
                path.mkdir(parents=True)
                (path / 'class').write_text('0x030000')
                (path / 'vendor').write_text('0x10de')
            def run(args):
                if args[0] == 'lspci':
                    return ''
                if args[1] == '--query-gpu=pci.bus_id,uuid':
                    return ('00000000:08:00.0, GPU-8c4b1594-c374-3f99-1354-953ba52ab76a\n'
                            '00000000:01:00.0, GPU-b38e5856-b893-b0e3-5e2e-74253b1fe303\n')
                return '00000000:08:00.0, Second GPU, 8192, 12, 610\n00000000:01:00.0, First GPU, 16384, 20, 610\n'
            found = gpu.discover(root, run)
            self.assertEqual([(g['pci'], g['name'], g['vram_total']) for g in found],
                             [('0000:01:00.0', 'First GPU', 16384), ('0000:08:00.0', 'Second GPU', 8192)])
            self.assertEqual(found[0]['uuid'], 'GPU-b38e5856-b893-b0e3-5e2e-74253b1fe303')
            self.assertEqual(found[1]['uuid'], 'GPU-8c4b1594-c374-3f99-1354-953ba52ab76a')

    def test_intel_arc_discrete_and_igpu_by_bus_position(self):
        # issue #426 review: Intel makes discrete cards too (Arc). The iGPU
        # enumerates on the root bus; the Arc sits behind a PCIe bridge.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for address in ('0000:00:02.0', '0000:03:00.0'):
                path = root / 'bus/pci/devices' / address
                path.mkdir(parents=True)
                (path / 'class').write_text('0x030000')
                (path / 'vendor').write_text('0x8086')

            def run(args):
                if args[0] == 'lspci':
                    return ('0000:00:02.0 VGA compatible controller: Intel UHD Graphics\n'
                            '0000:03:00.0 Display controller: Intel Arc A770\n')
                return ''
            found = {g['pci']: g for g in gpu.discover(root, run)}
            self.assertEqual([(g['vendor'], g['family']) for g in found.values()],
                             [('Intel', 'Intel'), ('Intel', 'Intel')])
            self.assertTrue(found['0000:00:02.0']['integrated'])
            self.assertFalse(found['0000:03:00.0']['integrated'])

    def ryzen_tree(self, root):
        """A 7800X3D desktop: RTX on a GPP bridge, Radeon behind the Internal GPP Bridge."""
        layout = {'0000:01:00.0': ('0000:00:01.1', '0x10de'), '0000:10:00.0': ('0000:00:08.1', '0x1002')}
        for address, (bridge, vendor) in layout.items():
            real = root / 'devices/pci0000:00' / bridge / address
            real.mkdir(parents=True)
            (real / 'class').write_text('0x030000')
            (real / 'vendor').write_text(vendor)
            link = root / 'bus/pci/devices' / address
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(real)
            card = real / 'drm/card1' if vendor == '0x10de' else real / 'drm/card0'
            card.mkdir(parents=True)
            port = root / 'class/drm' / (card.name + ('-HDMI-A-2' if vendor == '0x10de' else '-HDMI-A-1'))
            port.mkdir(parents=True)
            # NVIDIA without kernel modesetting: connected but "disabled" (#439).
            (port / 'status').write_text('connected' if vendor == '0x10de' else 'disconnected')
            (port / 'enabled').write_text('disabled')

        def run(args):
            if args[0] == 'lspci':
                return ('0000:00:01.1 PCI bridge [0604]: Advanced Micro Devices, Inc. [AMD] Raphael/Granite Ridge GPP Bridge [1022:14db]\n'
                        '0000:00:08.1 PCI bridge [0604]: Advanced Micro Devices, Inc. [AMD] Raphael/Granite Ridge Internal GPP Bridge to Bus [C:A] [1022:14dd]\n'
                        '0000:01:00.0 VGA compatible controller [0300]: NVIDIA Corporation AD103 [GeForce RTX 4070 Ti SUPER] [10de:2705] (rev a1)\n'
                        '0000:10:00.0 VGA compatible controller [0300]: Advanced Micro Devices, Inc. [AMD/ATI] Raphael [Radeon 610M] [1002:164e] (rev cb)\n')
            return ''
        return {g['pci']: g for g in gpu.discover(root, run)}, gpu.discover(root, run)

    def test_both_spellings_of_the_internal_bridge_mean_built_in(self):
        # issue #528: Raven to Cezanne, Van Gogh and Krackan add "PCIe".
        original = Path(gpu.__file__).read_text()
        self.assertIn('Internal (PCIe )?GPP Bridge', original)
        run = gpu.discover
        def renamed(root, runner):
            return run(root, lambda args: runner(args).replace(
                'Internal GPP Bridge', 'Internal PCIe GPP Bridge'))
        gpu.discover = renamed
        self.addCleanup(setattr, gpu, 'discover', run)
        with tempfile.TemporaryDirectory() as directory:
            found, _ = self.ryzen_tree(Path(directory))
            self.assertTrue(found['0000:10:00.0']['integrated'])
            self.assertFalse(found['0000:01:00.0']['integrated'])

    def test_ryzen_built_in_radeon_is_onboard_and_named(self):
        with tempfile.TemporaryDirectory() as directory:
            found, _ = self.ryzen_tree(Path(directory))
            radeon, rtx = found['0000:10:00.0'], found['0000:01:00.0']
            self.assertTrue(radeon['integrated'])
            self.assertFalse(rtx['integrated'])
            self.assertEqual('AMD Radeon 610M', radeon['name'])
            self.assertEqual('NVIDIA GeForce RTX 4070 Ti SUPER', rtx['name'])

    def test_connected_nvidia_port_counts_as_the_desktop_card(self):
        with tempfile.TemporaryDirectory() as directory:
            found, ordered = self.ryzen_tree(Path(directory))
            self.assertEqual((False, True), gpu.display_connected(found['0000:01:00.0']))
            self.assertEqual('0000:01:00.0', ordered[0]['pci'])

    def test_writeback_output_is_not_listed_as_a_socket(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.ryzen_tree(root)
            writeback = root / 'class/drm/card0-Writeback-1'
            writeback.mkdir()
            (writeback / 'status').write_text('unknown')
            names = [c['name'] for g in gpu.discover(root, lambda _: '') for c in g['connectors']]
            self.assertNotIn('Writeback-1', names)
            self.assertIn('HDMI-A-1', names)

    def test_friendly_names(self):
        self.assertEqual('Intel UHD Graphics 630', gpu.friendly_name(
            'VGA compatible controller [0300]: Intel Corporation CoffeeLake-S GT2 [UHD Graphics 630] [8086:3e92]', 'Intel'))
        self.assertEqual('AMD graphics', gpu.friendly_name('', 'AMD'))

    def test_3d_controller_is_discrete_whatever_the_bus(self):
        # class 0x0302 (3D controller, no display engine) is never on-board.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'bus/pci/devices' / '0000:04:00.0'
            path.mkdir(parents=True)
            (path / 'class').write_text('0x030200')
            (path / 'vendor').write_text('0x8086')

            def run(args):
                return '0000:04:00.0 3D controller: Intel Arc A310\n' if args[0] == 'lspci' else ''
            self.assertFalse(gpu.discover(root, run)[0]['integrated'])

    def test_aspeed_bmc_server_classified_as_other(self):
        # Matrox, ASPEED, Moore Threads and VIA are Other, by vendor id; the
        # BMC graphics chip is on the board (integrated), not an add-in card.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'bus/pci/devices' / '0000:01:00.0'
            path.mkdir(parents=True)
            (path / 'class').write_text('0x030000')
            (path / 'vendor').write_text('0x1a03')
            (path / 'boot_vga').write_text('1')

            def run(args):
                if args[0] == 'lspci':
                    return '0000:01:00.0 VGA compatible controller: ASPEED AST2500\n'
                return ''
            found = gpu.discover(root, run)
            self.assertEqual([(g['vendor'], g['family'], g['integrated']) for g in found],
                             [('ASPEED', 'Other', True)])
            self.assertIn('Keep a monitor connected', gpu.recommendation(found))
            self.assertIn('modesetting', gpu.xorg_config(dict(found[0], driver='ast')))

    def test_pcie_generation_from_link_speed(self):
        self.assertEqual(gpu.pcie_generation('16.0 GT/s PCIe'), 'PCIe 4.0')
        self.assertEqual(gpu.pcie_generation('8.0 GT/s PCIe'), 'PCIe 3.0')
        self.assertEqual(gpu.pcie_generation('2.5 GT/s PCIe'), 'PCIe 1.0')
        self.assertEqual(gpu.pcie_generation('Unknown'), '')

    def test_missing_sysfs(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(gpu.discover(Path(directory), lambda _: ''), [])

    def test_mesa_offload_uses_pci(self):
        self.assertEqual(gpu.offload_environment(device(), []), {'DRI_PRIME': 'pci-0000_10_00_0'})

    def test_multiple_nvidia_refuses_guess(self):
        cards = [device('0000:01:00.0', 'nvidia'), device('0000:08:00.0', 'nvidia')]
        with self.assertRaisesRegex(ValueError, 'will not guess'):
            gpu.offload_environment(cards[1], cards)

    def test_single_nvidia(self):
        card = device(driver='nvidia')
        self.assertEqual(gpu.offload_environment(card, [card])['__GLX_VENDOR_LIBRARY_NAME'], 'nvidia')

    def test_unknown_offload(self):
        with self.assertRaises(ValueError):
            gpu.offload_environment(device(driver='vfio-pci'), [])

    def test_recommendation_uses_connected_not_boot_vga(self):
        amd = device()
        amd['connectors'] = []
        nvidia = device(driver='nvidia')
        nvidia['connectors'][0]['enabled'] = 'disabled'
        self.assertIn('Move the monitor cable', gpu.recommendation([amd, nvidia]))


class TrialTests(unittest.TestCase):
    def test_guard_restart_does_not_extend_deadline(self):
        # Issue #439: the deadline is the boot cap (a generous ceiling), and a
        # guard restart on the same boot must not push it further out.
        self.stage()
        with patch.object(gpu, 'boot_seconds', return_value=10):
            self.trial.begin_boot('boot-b')
        with patch.object(gpu, 'boot_seconds', return_value=100):
            self.trial.begin_boot('boot-b')
        self.assertEqual(self.trial.load()['deadline_boot_seconds'],
                         10 + gpu.BOOT_CAP_SECONDS)

    def test_expired_trial_cannot_be_confirmed(self):
        self.stage()
        with patch.object(gpu, 'boot_seconds', return_value=10):
            self.trial.begin_boot('boot-b')
        with patch.object(gpu, 'boot_seconds',
                          return_value=10 + gpu.BOOT_CAP_SECONDS + 1):
            with self.assertRaisesRegex(ValueError, 'expired'):
                self.trial.confirm('boot-b')
        self.assertEqual(self.trial.load()['phase'], 'trial')

    def test_hard_reset_does_not_burn_the_window(self):
        # Issue #439: a crash or power loss during a trial must not consume the
        # login-time keep window; the next boot re-arms it fresh instead of
        # failing closed.
        self.stage()
        with patch.object(gpu, 'boot_seconds', return_value=10):
            self.trial.begin_boot('boot-b')
        state = self.trial.load()
        state.update(login_boot_seconds=20, deadline_boot_seconds=200)
        self.trial.save(state)
        with patch.object(gpu, 'boot_seconds', return_value=300):
            self.assertTrue(self.trial.begin_boot('boot-c'))
        state = self.trial.load()
        self.assertIsNone(state['login_boot_seconds'])
        self.assertEqual(state['deadline_boot_seconds'], 300 + gpu.BOOT_CAP_SECONDS)

    def test_stage_records_power_and_previous_desktop(self):
        # Issue #439: the helper stages and powers off in one step, and the
        # revert must be able to name the socket the cable returns to.
        previous = dict(pci='0000:08:00.0', name='AMD Radeon 610M',
                        connectors=[dict(status='connected', enabled='enabled',
                                         name='HDMI-A-1')])
        state = self.trial.stage(self.card, 'boot-a', previous, 'shutdown')
        self.assertEqual(state['power'], 'shutdown')
        self.assertEqual(state['previous_desktop'],
                         {'pci': '0000:08:00.0', 'name': 'AMD Radeon 610M',
                          'socket': 'HDMI-A-1'})

    def test_cable_back_text_names_the_old_socket(self):
        state = {'previous_desktop': {'name': 'AMD Radeon 610M', 'socket': 'HDMI-A-1'}}
        text = gpu.cable_back_text(state)
        self.assertIn('HDMI 1', text)
        self.assertIn('AMD Radeon 610M', text)

    def test_cable_back_text_without_socket_still_names_the_card(self):
        state = {'previous_desktop': {'name': 'NVIDIA GeForce RTX 4070 Ti'}}
        self.assertIn('NVIDIA GeForce RTX 4070 Ti', gpu.cable_back_text(state))

    def test_cable_back_text_without_previous_is_empty(self):
        self.assertEqual(gpu.cable_back_text({}), '')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.trial = gpu.Trial(self.root)
        self.card = device()

    def stage(self):
        return self.trial.stage(self.card, 'boot-a')

    def test_bus_id_is_decimal(self):
        self.assertIn('BusID "PCI:16@0:0:0"', gpu.xorg_config(self.card))

    def test_injection_rejected(self):
        with self.assertRaises(ValueError):
            gpu.xorg_config(device('0000:01:00.0"\nEndSection'))

    def test_unsupported_driver(self):
        with self.assertRaises(ValueError):
            gpu.xorg_config(device(driver='vfio-pci'))

    def test_card_without_sockets_cannot_be_staged(self):
        # Issue #439: a card with no display sockets at all can never drive a
        # screen, so staging it is refused before anything is written.
        self.card['connectors'] = []
        with self.assertRaisesRegex(ValueError, 'no display sockets'):
            self.stage()
        self.assertFalse(self.trial.state.exists())

    def test_disconnected_socket_is_stageable(self):
        # Issue #439: the move is prepared BEFORE the cable moves (the PC is
        # off while it moves), so connectors read "disconnected" at stage time
        # and staging must not refuse them.
        self.card['connectors'][0]['status'] = 'disconnected'
        state = self.stage()
        self.assertEqual(state['phase'], 'staged')

    def test_stage_does_not_begin_current_boot(self):
        self.stage()
        self.assertFalse(self.trial.begin_boot('boot-a'))
        self.assertEqual(self.trial.load()['phase'], 'staged')

    def test_confirm_only_after_boot(self):
        self.stage()
        with self.assertRaises(ValueError):
            self.trial.confirm('boot-a')
        self.assertTrue(self.trial.begin_boot('boot-b'))
        self.trial.confirm('boot-b')
        self.assertEqual(self.trial.load()['phase'], 'confirmed')
        self.assertFalse(self.trial.begin_boot('boot-c'))

    def test_cannot_confirm_a_different_boot(self):
        self.stage()
        self.trial.begin_boot('boot-b')
        with self.assertRaises(ValueError):
            self.trial.confirm('boot-c')

    def test_prevents_second_pending_trial(self):
        self.stage()
        with self.assertRaises(ValueError):
            self.stage()

    def test_revert_removes_only_managed_file(self):
        self.stage()
        other = self.trial.config.parent / '20-spaced-amdgpu.conf'
        other.write_text('keep me')
        self.trial.revert()
        self.assertFalse(self.trial.config.exists())
        self.assertEqual(other.read_text(), 'keep me')
        self.assertEqual(self.trial.load()['phase'], 'reverted')

    def test_revert_restores_previous_confirmed_assignment(self):
        first = self.stage()['candidate']
        self.trial.begin_boot('boot-b')
        self.trial.confirm('boot-b')
        self.trial.stage(device('0000:08:00.0', 'nvidia'), 'boot-b')
        self.trial.revert()
        self.assertEqual(self.trial.config.read_text(), first)
        self.trial.stage(self.card, 'boot-b')  # A reverted assignment is usable again.

    def test_external_edits_preserved(self):
        self.stage()
        self.trial.config.write_text('administrator edit')
        with self.assertRaisesRegex(ValueError, 'outside GPU Manager'):
            self.trial.revert()
        self.assertEqual(self.trial.config.read_text(), 'administrator edit')

    def test_symlink_preserved(self):
        self.trial.config.parent.mkdir(parents=True)
        target = self.root / 'custom'
        target.write_text('custom')
        self.trial.config.symlink_to(target)
        with self.assertRaisesRegex(ValueError, 'symlink'):
            self.stage()
        self.assertEqual(target.read_text(), 'custom')

    def test_unknown_owned_path_preserved(self):
        self.trial.config.parent.mkdir(parents=True)
        self.trial.config.write_text('custom')
        with self.assertRaisesRegex(ValueError, 'external edits'):
            self.stage()

    def test_custom_xorg_layout_preserved(self):
        path = self.root / 'etc/X11/xorg.conf.d/custom.conf'
        path.parent.mkdir(parents=True)
        path.write_text('Section "ServerLayout"\nEndSection\n')
        with self.assertRaisesRegex(ValueError, 'Custom Xorg layout'):
            self.stage()

    def test_outputclass_does_not_block(self):
        path = self.root / 'etc/X11/xorg.conf.d/20-spaced-amdgpu.conf'
        path.parent.mkdir(parents=True)
        path.write_text('Section "OutputClass"\nEndSection\n')
        self.stage()

    def test_write_failure_retains_recoverable_journal(self):
        original = gpu.atomic_write
        def fail_config(path, content):
            if path == self.trial.config:
                raise OSError('disk full')
            return original(path, content)
        with patch.object(gpu, 'atomic_write', side_effect=fail_config):
            with self.assertRaises(OSError):
                self.stage()
        self.assertEqual(self.trial.load()['phase'], 'staged')
        # No configuration directory may have been created before the failure.
        self.trial.revert()

    def test_confirm_checks_config(self):
        self.stage()
        self.trial.begin_boot('boot-b')
        self.trial.config.write_text('external edit')
        with self.assertRaises(ValueError):
            self.trial.confirm('boot-b')


class WatchdogTests(unittest.TestCase):
    """Issue #439: the keep window starts at LOGIN, not boot. The watchdog
    waits for the trial prompt (or the boot cap when nobody ever logs in),
    then reverts three minutes after the login - and a guard restart never
    extends that deadline."""

    def run_watchdog(self, trial, boot_times, prompt=False):
        with patch.object(helper, 'Trial', return_value=trial), \
             patch.object(helper, 'boot_id', return_value='new'), \
             patch.object(helper, 'driver_lock', side_effect=nullcontext), \
             patch.object(helper, 'boot_seconds', side_effect=list(boot_times)), \
             patch.object(helper, 'trial_prompt_running', return_value=prompt), \
             patch.object(helper.time, 'sleep') as sleep, \
             patch.object(helper.subprocess, 'run') as run:
            helper.watchdog()
        return run

    @staticmethod
    def stamped(login=100):
        return {'phase': 'trial', 'trial_boot': 'new', 'login_boot_seconds': login,
                'deadline_boot_seconds': login + helper.CONFIRM_SECONDS}

    def test_ordinary_boot_does_nothing(self):
        trial = Mock()
        trial.begin_boot.return_value = False
        run = self.run_watchdog(trial, [100])
        run.assert_not_called()
        trial.revert.assert_not_called()

    def test_boot_cap_reverts_when_nobody_logs_in(self):
        trial = Mock()
        trial.load.return_value = {'phase': 'trial', 'trial_boot': 'new',
                                   'login_boot_seconds': None}
        # cap = 100 + 900; the loop sees boot time reach the cap, then the
        # countdown is already over, so it reverts and restarts lightdm.
        run = self.run_watchdog(trial, [100, 100 + helper.BOOT_CAP_SECONDS,
                                       100 + helper.BOOT_CAP_SECONDS])
        trial.revert.assert_called_once()
        run.assert_called_once_with(['/usr/sbin/service', 'lightdm', 'restart'],
                                    check=True, timeout=60)

    def test_login_starts_the_keep_window(self):
        trial = Mock()
        trial.load.return_value = {'phase': 'trial', 'trial_boot': 'new',
                                   'login_boot_seconds': None}
        run = self.run_watchdog(trial, [100, 100, 150, 150, 330], prompt=True)
        # The login is stamped at 150 s; the deadline is login + 180 s = 330 s.
        stamped = trial.save.call_args[0][0]
        self.assertEqual(stamped['login_boot_seconds'], 150)
        self.assertEqual(stamped['deadline_boot_seconds'], 330)
        trial.revert.assert_called_once()
        run.assert_called_once_with(['/usr/sbin/service', 'lightdm', 'restart'],
                                    check=True, timeout=60)

    def test_expiration_restores_before_restart(self):
        trial = Mock()
        trial.load.return_value = self.stamped()
        run = self.run_watchdog(trial, [100, 280])
        trial.revert.assert_called_once()
        run.assert_called_once_with(['/usr/sbin/service', 'lightdm', 'restart'],
                                    check=True, timeout=60)

    def test_confirmation_prevents_restart(self):
        trial = Mock()
        trial.load.side_effect = [self.stamped(), {'phase': 'confirmed'}]
        run = self.run_watchdog(trial, [100, 200])
        trial.revert.assert_not_called()
        run.assert_not_called()

    def test_restart_after_the_deadline_reverts_immediately(self):
        # A guard restart long after the deadline must not extend the window:
        # the persisted login deadline decides, and it has passed.
        trial = Mock()
        trial.load.return_value = self.stamped()
        run = self.run_watchdog(trial, [500, 500])
        trial.revert.assert_called_once()
        run.assert_called_once()

    def test_waits_two_seconds_between_checks(self):
        trial = Mock()
        trial.load.side_effect = [
            {'phase': 'trial', 'trial_boot': 'new', 'login_boot_seconds': None},
            {'phase': 'trial', 'trial_boot': 'new', 'login_boot_seconds': None},
            {'phase': 'confirmed'}]
        with patch.object(helper, 'Trial', return_value=trial), \
             patch.object(helper, 'boot_id', return_value='new'), \
             patch.object(helper, 'driver_lock', side_effect=nullcontext), \
             patch.object(helper, 'boot_seconds', side_effect=[100, 100, 100]), \
             patch.object(helper, 'trial_prompt_running', return_value=False), \
             patch.object(helper.time, 'sleep') as sleep, \
             patch.object(helper.subprocess, 'run') as run:
            helper.watchdog()
        sleep.assert_called_with(2)
        trial.revert.assert_not_called()
        run.assert_not_called()

    def test_failed_restore_must_not_restart(self):
        trial = Mock()
        trial.load.return_value = self.stamped()
        trial.revert.side_effect = ValueError('admin edit')
        with self.assertRaisesRegex(ValueError, 'admin edit'):
            self.run_watchdog(trial, [500, 500])


class DriverInterlockTests(unittest.TestCase):
    def test_pending_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / 'reboot-required'
            marker.write_text('boot_id=current\n')
            os.utime(marker, (10, 10))
            self.assertTrue(gpu.driver_reboot_pending(root, 'current', 20, lambda _: 'GPU'))
            self.assertFalse(gpu.driver_reboot_pending(root, 'next', 20, lambda _: 'GPU'))
            self.assertTrue(gpu.driver_reboot_pending(root, 'next', 20, lambda _: ''))

    def test_legacy_empty_recovery_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / 'recovery-reboot-required'
            marker.touch()
            os.utime(marker, (30, 30))
            self.assertTrue(gpu.driver_reboot_pending(root, 'current', 20))
            self.assertFalse(gpu.driver_reboot_pending(root, 'next', 40))

    def test_shared_lock_and_driver_interlock_shipped(self):
        source = (LIB / 'spaced-nvidia-helper').read_text()
        self.assertIn('trial.json', source)
        self.assertIn('transaction.lock', source)
        paths = (ROOT / 'scripts/iso/build-local-packages.sh').read_text()
        for path in ('etc/init.d/spaced-gpu-guard', 'etc/xdg/autostart/spaced-gpu-trial.desktop',
                     'usr/share/polkit-1/actions/com.spacedlinux.gpu.policy'):
            self.assertIn(path, paths)


class VramFormattingTests(unittest.TestCase):
    """G4 (issue #426 review): the shipped UI prints used/total in GB with one
    decimal on the used side, so 300 MiB of a 16 GiB card reads '0.3 / 16 GB',
    not '300 / 16 GB'. Driven against the real UI module over fake data."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(LIB))
        spec = importlib.util.spec_from_file_location(
            'gpu_manager_ui', str(LIB / 'spaced-gpu-manager.py'))
        cls.ui = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.ui)

    def test_used_total_in_gb_one_decimal(self):
        text, fraction, total_gb = self.ui.vram_pair(
            {'vram_total': 16384, 'vram_used': 300})
        self.assertEqual(text, '0.3 / 16 GB')
        self.assertEqual(total_gb, 16)
        self.assertAlmostEqual(fraction, 300 / 16384, places=4)

    def test_zero_used_shows_a_decimal(self):
        text, _, total_gb = self.ui.vram_pair({'vram_total': 8192, 'vram_used': 0})
        self.assertEqual(text, '0.0 / 8 GB')
        self.assertEqual(total_gb, 8)

    def test_no_memory_reported_is_none(self):
        self.assertIsNone(self.ui.vram_pair({'vram_total': None}))


class IntelOnlyClickTests(unittest.TestCase):
    """crhy/spaced#439: on an Intel-only PC (one UHD 630) every tab and every
    button of the shipped GPU Manager must visibly do something: a page changes,
    a dialog opens, or a plain-words message says why it is not available here.
    tests/gpu_manager_click_probe.py drives the real app under Xvfb over the
    fake machine; root actions are recorded fakes, never executed. The fake
    multi-card machine is probed too, so the single-card explanations cannot
    quietly break a real two-card PC."""

    PROBE = ROOT / 'tests' / 'gpu_manager_click_probe.py'
    FAKE_INTEL = ROOT / 'docs/design/gpu-manager/fake-intel-only.json'
    FAKE_BIGBOY = ROOT / 'docs/design/gpu-manager/fake-bigboy.json'

    @unittest.skipUnless(shutil.which('xvfb-run') and shutil.which('Xvfb'),
                         'requires Xvfb')
    def run_probe(self, fake, multi=False):
        argv = ['xvfb-run', '-a', sys.executable, str(self.PROBE),
                '--fake-data', str(self.fake_path(fake))]
        if multi:
            argv.append('--multi')
        result = subprocess.run(argv, capture_output=True, text=True, timeout=300,
                                env=dict(os.environ, NO_AT_BRIDGE='1'))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PROBE_ALL_OK', result.stdout)
        self.assertGreaterEqual(result.stdout.count('PROBE ok '), 15,
                                'the probe checked too little')
        return result

    def fake_path(self, path):
        self.assertTrue(Path(path).is_file(), f'{path} is missing')
        return path

    def test_intel_only_every_button_does_something(self):
        self.run_probe(self.FAKE_INTEL)

    def test_multi_card_roles_and_move_still_work(self):
        self.run_probe(self.FAKE_BIGBOY, multi=True)


class HidpiOfferTests(unittest.TestCase):
    """Issue #439 item 7 / task r12hd: after a confirmed move onto a screen
    3840 wide or more that still runs 1x scaling, GPU Manager asks once to
    make everything twice as big, remembers the answer in ~/.config/spaced/
    so it never asks again, and offers to log out now or later because
    programs already open read the scale only at start. The probe drives the
    real app over the fake 4K machine under Xvfb; the fake backend keeps
    gsettings in memory, so nothing on the host is ever touched."""

    PROBE = ROOT / 'tests' / 'gpu_manager_click_probe.py'
    FAKE_4K = ROOT / 'docs/design/gpu-manager/fake-4k-move.json'
    FAKE_SMALL_HIDPI = ROOT / 'docs/design/gpu-manager/fake-small-hidpi.json'

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(LIB))
        spec = importlib.util.spec_from_file_location(
            'gpu_manager_ui', str(LIB / 'spaced-gpu-manager.py'))
        cls.ui = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.ui)

    def test_mode_width(self):
        self.assertEqual(self.ui.mode_width('3840x2160'), 3840)
        self.assertEqual(self.ui.mode_width('1920x1080'), 1920)
        self.assertEqual(self.ui.mode_width(''), 0)
        self.assertEqual(self.ui.mode_width(None), 0)
        self.assertEqual(self.ui.mode_width('junk'), 0)

    def test_should_offer_hidpi_is_the_pure_decision(self):
        offer = self.ui.should_offer_hidpi
        self.assertTrue(offer(3840, 0, None))     # 4K, auto scaling, unanswered
        self.assertTrue(offer(3840, 1, None))     # 4K, forced 1x, unanswered
        self.assertTrue(offer(4096, 1, None))     # wider than 4K
        self.assertFalse(offer(1920, 0, None))    # not 4K
        self.assertFalse(offer(2560, 1, None))    # not 4K
        self.assertFalse(offer(3840, 2, None))    # already twice as big
        self.assertFalse(offer(3840, None, None)) # factor unreadable
        self.assertFalse(offer(3840, 0, 'no'))    # answered before
        self.assertFalse(offer(3840, 1, 'yes'))   # answered before

    def test_mode_height(self):
        self.assertEqual(self.ui.mode_height('1920x1080+0+0'), 1080)
        self.assertEqual(self.ui.mode_height('3840x2160'), 2160)
        self.assertEqual(self.ui.mode_height(''), 0)
        self.assertEqual(self.ui.mode_height(None), 0)
        self.assertEqual(self.ui.mode_height('junk'), 0)

    def test_screen_dpi_is_the_validated_panel_density(self):
        """Issue #485: density comes from the mode over the physical size.
        The 7-inch Full HD panel of the report is ~315 dpi and a 27-inch
        1080p monitor ~82; a missing or impossible size reports 0 so the
        width-only decision stays in charge."""
        dpi = self.ui.screen_dpi
        self.assertEqual(dpi('1920x1080', (15.5, 8.7)), 315)   # 7-inch panel
        self.assertEqual(dpi('1920x1080+0+0', (15.5, 8.7)), 315)
        self.assertEqual(dpi('1920x1080', (59.8, 33.6)), 82)   # 27-inch monitor
        self.assertEqual(dpi('3840x2160', (94, 53)), 104)      # 42-inch TV
        self.assertEqual(dpi('1920x1080', (29.4, 16.5)), 166)  # 13.3-inch laptop
        self.assertEqual(dpi('', (15.5, 8.7)), 0)
        self.assertEqual(dpi('1920x1080', (0, 0)), 0)
        self.assertEqual(dpi('1920x1080', (1, 1)), 0)          # bogus EDID size
        self.assertEqual(dpi('1920x1080', (400, 300)), 0)      # implausibly large
        self.assertEqual(dpi('1920x1080', None), 0)

    def test_edid_screen_dpi_reads_the_physical_size_block(self):
        """Issue #485: bytes 0x15-0x16 of the screen's own EDID carry the
        physical size in centimetres; a short block or an absent size is 0."""
        edid = bytearray(128)
        edid[0x15], edid[0x16] = 15, 9
        self.assertEqual(self.ui.edid_screen_dpi('1920x1080', bytes(edid)),
                         self.ui.screen_dpi('1920x1080', (15, 9)))
        self.assertGreaterEqual(
            self.ui.edid_screen_dpi('1920x1080', bytes(edid)),
            self.ui.HIDPI_DPI)
        blank = bytearray(128)
        self.assertEqual(self.ui.edid_screen_dpi('1920x1080', bytes(blank)), 0)
        self.assertEqual(self.ui.edid_screen_dpi('1920x1080', b'short'), 0)

    def test_should_offer_hidpi_uses_validated_density(self):
        """Issue #485: the 2x offer also fires on a screen whose validated
        EDID density is HIDPI_DPI or more - the 7-inch Full HD panel of the
        report qualifies with no move staged - while an ordinary 1080p
        monitor never does, and an answered or already-scaled machine is
        left alone exactly like the 4K offer."""
        offer = self.ui.should_offer_hidpi
        self.assertTrue(offer(1920, 0, None, 315))  # 7-inch panel, early offer
        self.assertTrue(offer(0, 0, None, 315))     # density alone qualifies
        self.assertFalse(offer(1920, 0, None, 82))  # 27-inch 1080p monitor
        self.assertFalse(offer(1920, 0, None, 166)) # 13.3-inch 1080p laptop
        self.assertFalse(offer(1920, 2, None, 315)) # already twice as big
        self.assertFalse(offer(1920, 0, 'no', 315)) # answered before
        self.assertFalse(offer(1920, 0, None, 0))   # no validated size

    def test_fake_backend_reports_the_screen_density(self):
        """Issue #485: the fake machine carries size_cm per connected
        connector; the fake backend reports its density the same way the
        real machine reads it from the EDID."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fake.json'
            path.write_text(json.dumps({
                'gpus': [{'pci': '0000:01:00.0', 'connectors': [
                    {'name': 'eDP-1', 'status': 'connected',
                     'mode': '1920x1080', 'size_cm': [15.5, 8.7]},
                    {'name': 'HDMI-A-1', 'status': 'disconnected',
                     'mode': ''}]}],
                'trial': {}, 'roles': {}, 'seen': True,
                'window_scaling_factor': 0}))
            backend = self.ui.Backend(str(path))
            self.assertEqual(backend.screen_dpi(), 315)
            self.assertEqual(backend.screen_width(), 1920)

    def test_fake_backend_scaling_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fake.json'
            path.write_text(json.dumps({
                'gpus': [{'pci': '0000:00:02.0', 'connectors': [
                    {'name': 'HDMI-A-1', 'status': 'connected',
                     'mode': '3840x2160'}]}],
                'trial': {}, 'roles': {}, 'seen': True,
                'window_scaling_factor': 0}))
            backend = self.ui.Backend(str(path))
            self.assertEqual(backend.screen_width(), 3840)
            self.assertEqual(backend.scaling_factor(), 0)
            backend.set_scaling_factor(2)
            self.assertEqual(backend.scaling_factor(), 2)
            self.assertIsNone(backend.hidpi_answer())
            backend.remember_hidpi('yes')
            self.assertEqual(backend.hidpi_answer(), 'yes')

    def test_answers_are_remembered_in_the_config_spaced_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {'XDG_CONFIG_HOME': directory}):
                self.assertEqual(self.ui.hidpi_path(),
                                 Path(directory) / 'spaced' / '4k-scaling-offer')
                backend = self.ui.Backend()
                self.assertIsNone(backend.hidpi_answer())
                backend.remember_hidpi('no')
                self.assertEqual(backend.hidpi_answer(), 'no')
                self.assertTrue((Path(directory) / 'spaced' / '4k-scaling-offer').is_file())

    @unittest.skipUnless(shutil.which('xvfb-run') and shutil.which('Xvfb'),
                         'requires Xvfb')
    def test_confirmed_4k_move_offers_twice_as_big(self):
        result = subprocess.run(
            ['xvfb-run', '-a', sys.executable, str(self.PROBE),
             '--fake-data', str(self.FAKE_4K), '--hidpi'],
            capture_output=True, text=True, timeout=300,
            env=dict(os.environ, NO_AT_BRIDGE='1'))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PROBE_ALL_OK', result.stdout)
        self.assertGreaterEqual(result.stdout.count('PROBE ok '), 5,
                                'the probe checked too little')

    @unittest.skipUnless(shutil.which('xvfb-run') and shutil.which('Xvfb'),
                         'requires Xvfb')
    def test_dense_small_screen_offers_twice_as_big_early(self):
        """Issue #485: the 7-inch Full HD panel (~315 dpi from its EDID size)
        gets the 2x offer with no move staged, and declining is remembered
        exactly like the confirmed-move 4K offer."""
        result = subprocess.run(
            ['xvfb-run', '-a', sys.executable, str(self.PROBE),
             '--fake-data', str(self.FAKE_SMALL_HIDPI), '--small-hidpi'],
            capture_output=True, text=True, timeout=300,
            env=dict(os.environ, NO_AT_BRIDGE='1'))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PROBE_ALL_OK', result.stdout)
        self.assertGreaterEqual(result.stdout.count('PROBE ok '), 8,
                                'the probe checked too little')


if __name__ == '__main__':
    unittest.main()


class EntryPointTests(unittest.TestCase):
    """The menu shim and its .desktop Exec must resolve to real executables (a10-16)."""

    SHIM = ROOT / 'overlays/usr/local/bin/spaced-gpu-driver-manager'
    DESKTOP = ROOT / 'overlays/usr/share/applications/spaced-gpu-driver-manager.desktop'

    def test_shim_is_executable_and_execs_a_real_target(self):
        self.assertTrue(os.access(self.SHIM, os.X_OK), f'{self.SHIM} is not executable')
        targets = [line.split()[1] for line in self.SHIM.read_text().splitlines()
                   if line.startswith('exec ')]
        self.assertEqual(len(targets), 1, f'expected one exec line, got {targets}')
        target = ROOT / 'overlays' / targets[0].lstrip('/')
        self.assertTrue(target.is_file(), f'exec target {targets[0]} is missing')
        self.assertTrue(os.access(target, os.X_OK), f'{target} is not executable')

    def test_desktop_exec_names_an_executable_in_overlays(self):
        execs = [line.split('=', 1)[1].split()[0]
                 for line in self.DESKTOP.read_text().splitlines() if line.startswith('Exec=')]
        self.assertEqual(len(execs), 1, f'expected one Exec line, got {execs}')
        candidate = ROOT / 'overlays/usr/local/bin' / execs[0]
        self.assertTrue(candidate.is_file(), f'{execs[0]} is not in overlays/usr/local/bin')
        self.assertTrue(os.access(candidate, os.X_OK), f'{candidate} is not executable')


class IconTests(unittest.TestCase):
    def test_new_icon_ships_at_every_size_and_is_used(self):
        for size in (16, 22, 24, 32, 48, 64, 128, 256, 512):
            png = ROOT / f'overlays/usr/share/icons/hicolor/{size}x{size}/apps/spaced-gpu-manager.png'
            self.assertTrue(png.read_bytes().startswith(b'\x89PNG'), size)
        desktop = (ROOT / 'overlays/usr/share/applications/spaced-gpu-driver-manager.desktop').read_text()
        self.assertIn('Icon=spaced-gpu-manager', desktop)
        self.assertIn("set_icon_name('spaced-gpu-manager')", (LIB / 'spaced-gpu-manager.py').read_text())
        self.assertTrue((ROOT / 'branding/gpu-manager/spaced-gpu-manager.svg').is_file())


class SharedMemoryTests(unittest.TestCase):
    """rhY: built-in graphics keep a memory bar - reserved slice plus borrowed RAM."""

    def test_ryzen_radeon_shows_shared_use(self):
        radeon = dict(integrated=True, vram_total=512, vram_used=24, gtt_total=47757, gtt_used=14)
        self.assertEqual((48269, 38, True), gpu.memory_of(radeon))
        text, fraction, _total = gpu.memory_text(radeon)
        self.assertEqual('38 MB / 47 GB', text)
        self.assertGreater(fraction, 0)

    def test_intel_without_figures_keeps_the_text(self):
        self.assertIsNone(gpu.memory_text(dict(integrated=True)))

    def test_discrete_card_unchanged(self):
        self.assertEqual('15.7 / 16 GB', gpu.memory_text(dict(vram_total=16376, vram_used=16077))[0])
