"""Issue #610: the live image's startup image leaves nouveau and its firmware out."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'overlays/etc/initramfs-tools/hooks/spaced-live-slim'


class LiveSlimInitramfs(unittest.TestCase):
    def test_firmware_outside_the_image_is_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            image = base / 'image'
            image.mkdir()
            external = base / 'host/firmware/nvidia/gsp.bin'
            external.parent.mkdir(parents=True)
            external.touch()
            (image / 'lib').symlink_to(base / 'host')
            env = dict(os.environ, DESTDIR=str(image), SPACED_LIVE_SCRIPT=str(external))
            subprocess.run([str(HOOK)], env=env, check=True)
            self.assertTrue(external.exists())

    def run_hook(self, live):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        dest = base / 'dest'
        gpu = dest / 'usr/lib/modules/7.3/kernel/drivers/gpu/drm'
        for path in (dest / 'usr/lib/firmware/nvidia/ga102/gsp.bin', gpu / 'nouveau/nouveau.ko.xz',
                     dest / 'usr/lib/firmware/amdgpu/vega.bin', gpu / 'amd/amdgpu.ko.xz'):
            path.parent.mkdir(parents=True)
            path.touch()
        # Debian's image links lib to usr/lib.
        (dest / 'lib').symlink_to('usr/lib')
        pending = base / 'modules'
        pending.write_text('amdgpu\nnouveau\ni915\nnouveau\n')
        marker = base / 'live'
        if live:
            marker.touch()
        env = dict(os.environ, DESTDIR=str(dest), SPACED_LIVE_SCRIPT=str(marker))
        env['__MODULES_TO_ADD'] = str(pending)
        subprocess.run([str(HOOK)], env=env, check=True)
        return dest, gpu, pending.read_text().split()

    def test_the_live_image_leaves_nouveau_out_and_keeps_the_rest(self):
        dest, gpu, pending = self.run_hook(live=True)
        self.assertEqual(pending, ['amdgpu', 'i915'])
        self.assertFalse((dest / 'usr/lib/firmware/nvidia').exists())
        self.assertFalse((gpu / 'nouveau').exists())
        self.assertTrue((dest / 'usr/lib/firmware/amdgpu/vega.bin').exists())
        self.assertTrue((gpu / 'amd/amdgpu.ko.xz').exists())

    def test_an_installed_system_keeps_everything(self):
        dest, gpu, pending = self.run_hook(live=False)
        self.assertEqual(pending.count('nouveau'), 2)
        self.assertTrue((dest / 'usr/lib/firmware/nvidia/ga102/gsp.bin').exists())
        self.assertTrue((gpu / 'nouveau/nouveau.ko.xz').exists())

    def test_it_answers_the_prerequisite_question(self):
        result = subprocess.run([str(HOOK), 'prereqs'], capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout, '\n')


if __name__ == '__main__':
    unittest.main()
