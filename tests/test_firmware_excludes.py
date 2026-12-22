"""Issue #488: firmware no x86 PC can load leaves the image and stays away.

dpkg reads overlays/etc/dpkg/dpkg.cfg.d/spaced-firmware on installed systems;
scripts/iso/99-cleanup.chroot applies the same list to the image.
"""
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "overlays/etc/dpkg/dpkg.cfg.d/spaced-firmware"
CLEANUP = ROOT / "scripts/iso/99-cleanup.chroot"

# One file per family that PCs do use: losing any of these loses real hardware.
KEPT = (
    "amdgpu/psp_14_0_4_toc.bin", "nvidia/ga102/gsp/gsp.bin", "nvidia/tu102/gsp/gsp.bin",
    "i915/tgl_guc.bin", "xe/lnl_guc.bin", "intel/iwlwifi/iwlwifi-ty-a0.ucode",
    "ath10k/QCA6174/hw3.0/firmware-6.bin", "ath10k/QCA9377/hw1.0/firmware-6.bin",
    "ath11k/QCA6390/hw2.0/amss.bin", "ath11k/WCN6855/hw2.0/amss.bin",
    "ath11k/QCA2066/hw2.1/amss.bin", "ath11k/QCA6698AQ/hw2.1/amss.bin",
    "ath11k/QCN9074/hw1.0/amss.bin", "ath12k/WCN7850/hw2.0/amss.bin",
    "mediatek/mt7915_wm.bin", "mediatek/mt7916_wm.bin", "mediatek/mt7996/mt7996_wm.bin",
    "mediatek/mt7925/WIFI_MT7925.bin", "mediatek/WIFI_RAM_CODE_MT7922_1.bin",
    "mediatek/WIFI_RAM_CODE_MT7961_1.bin", "mediatek/BT_RAM_CODE_MT7961_1_2_hdr.bin",
    "rtw89/rtw8922a_fw.bin", "brcm/brcmfmac4356-pcie.bin", "ti/audio/tas2783/x.bin",
)
REMOVED = (
    "ath10k/WCN3990/hw1.0/firmware-5.bin", "ath11k/IPQ8074/hw2.0/q6_fw.mdt",
    "ath11k/WCN6750/hw1.0/wpss.mdt", "ath12k/IPQ5424/hw1.0/q6_fw.mdt",
    "mediatek/mt7986_wm.bin", "mediatek/mt8196/scp.img", "mediatek/sof/sof-mt8186.ri",
    "nvidia/tegra210/vic04.bin", "arm/mali/arch10.8/mali_csffw.bin", "cnm/wave521.bin",
)


class FirmwareExcludeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def fill(self, root):
        for name in KEPT + REMOVED:
            path = root / "usr/lib/firmware" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x")

    def assert_trimmed(self, root):
        for name in KEPT:
            self.assertTrue((root / "usr/lib/firmware" / name).exists(), f"lost {name}")
        for name in REMOVED:
            self.assertFalse((root / "usr/lib/firmware" / name).exists(), f"still there: {name}")

    def test_image_cleanup_trims_the_firmware(self):
        self.fill(self.root)
        (self.root / "usr/share/doc").mkdir(parents=True)
        for name in ("var/lib/dpkg", "var/cache/apt", "etc/dpkg/dpkg.cfg.d"):
            (self.root / name).mkdir(parents=True)
        (self.root / "var/lib/dpkg/status").write_text("")
        (self.root / "etc/dpkg/dpkg.cfg.d/spaced-firmware").write_text(CONFIG.read_text())
        subprocess.run(["bash", str(CLEANUP), str(self.root)], check=True, timeout=60)
        self.assert_trimmed(self.root)

    def test_dpkg_keeps_the_same_files_away_on_an_update(self):
        package, target = self.root / "package", self.root / "target"
        self.fill(package)
        (package / "DEBIAN").mkdir()
        (package / "DEBIAN/control").write_text(
            "Package: firmware-test\nVersion: 1\nArchitecture: all\n"
            "Maintainer: t <t@example.org>\nDescription: t\n")
        deb = self.root / "t.deb"
        subprocess.run(["dpkg-deb", "--root-owner-group", "-b", str(package), str(deb)],
                       check=True, capture_output=True, timeout=60)
        for name in ("info", "updates"):
            (target / "var/lib/dpkg" / name).mkdir(parents=True)
        (target / "var/lib/dpkg/status").write_text("")
        options = ["--" + line for line in CONFIG.read_text().splitlines()
                   if line.startswith("path-exclude=")]
        subprocess.run(["dpkg", f"--root={target}", "--force-not-root", "--force-bad-path",
                        "--log=/dev/null", *options, "-i", str(deb)],
                       check=True, capture_output=True, text=True, timeout=60)
        self.assert_trimmed(target)


if __name__ == "__main__":
    unittest.main()
