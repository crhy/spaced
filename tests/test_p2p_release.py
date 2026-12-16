#!/usr/bin/env python3
"""Tests for the phase-1 Spaced P2P release metadata."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/p2p-release.py"
SPEC = importlib.util.spec_from_file_location("spaced_p2p_release", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
p2p = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(p2p)


class P2PReleaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.artifact = self.directory / "spaced-linux-test-amd64.iso"
        # Cross a piece boundary so the test exercises final partial chunks.
        self.artifact.write_bytes(b"a" * p2p.PIECE_LENGTH + b"second piece")
        self.checksum = Path(str(self.artifact) + ".sha256")
        digest = hashlib.sha256(self.artifact.read_bytes()).hexdigest()
        self.checksum.write_text(
            f"{digest}  {self.artifact.name}\n", encoding="utf-8"
        )
        self.tracker = "https://tracker.spaced.invalid/announce"

    def build(self) -> bytes:
        return p2p.build_metainfo(
            self.artifact, self.checksum, [self.tracker, self.tracker]
        )

    def test_builds_private_single_file_metadata_with_sha256_chunks(self) -> None:
        data = self.build()
        decoded = p2p.bdecode(data)

        self.assertEqual(decoded[b"announce"], self.tracker.encode("ascii"))
        self.assertEqual(decoded[b"announce-list"], [[self.tracker.encode("ascii")]])
        self.assertNotIn(b"nodes", decoded)
        self.assertNotIn(b"url-list", decoded)
        self.assertEqual(decoded[b"info"][b"private"], 1)
        self.assertEqual(decoded[b"info"][b"name"], self.artifact.name.encode())
        self.assertNotIn(b"files", decoded[b"info"])
        self.assertEqual(
            len(decoded[b"spaced"][b"sha256 pieces"]), 2 * hashlib.sha256().digest_size
        )

        report = p2p.verify_metainfo(data, self.artifact, self.checksum)
        self.assertEqual(report["pieces"], 2)
        self.assertEqual(report["trackers"], [self.tracker])

    def test_refuses_tampered_sha256_piece_metadata(self) -> None:
        decoded = p2p.bdecode(self.build())
        decoded[b"spaced"][b"sha256 pieces"] = b"\0" * 64

        with self.assertRaisesRegex(p2p.P2PReleaseError, "SHA-256 chunks"):
            p2p.verify_metainfo(
                p2p.bencode(decoded), self.artifact, self.checksum
            )

    def test_refuses_artifact_changed_after_metadata_was_built(self) -> None:
        data = self.build()
        self.artifact.write_bytes(self.artifact.read_bytes() + b"tampered")

        with self.assertRaises(p2p.P2PReleaseError):
            p2p.verify_metainfo(data, self.artifact, self.checksum)

    def test_refuses_checksum_for_another_filename_or_uppercase_digest(self) -> None:
        digest = hashlib.sha256(self.artifact.read_bytes()).hexdigest()
        invalid = (
            f"{digest}  another.iso\n",
            f"{digest.upper()}  {self.artifact.name}\n",
            f"{digest} *{self.artifact.name}\n",
        )
        for contents in invalid:
            with self.subTest(contents=contents):
                self.checksum.write_text(contents, encoding="utf-8")
                with self.assertRaises(p2p.P2PReleaseError):
                    self.build()

    def test_refuses_public_or_ambiguous_tracker_urls(self) -> None:
        invalid = (
            "http://tracker.spaced.invalid/announce",
            "https://user@tracker.spaced.invalid/announce",
            "https://tracker.spaced.invalid/announce#other",
            "https://[broken/announce",
            "https://tracker.spaced.invalid:not-a-port/announce",
            "not-a-url",
        )
        for tracker in invalid:
            with self.subTest(tracker=tracker):
                with self.assertRaises(p2p.P2PReleaseError):
                    p2p.build_metainfo(self.artifact, self.checksum, [tracker])
        with self.assertRaises(p2p.P2PReleaseError):
            p2p.build_metainfo(self.artifact, self.checksum, [])

    def test_refuses_noncanonical_or_duplicate_bencode_keys(self) -> None:
        invalid = (b"d1:bi1e1:ai2ee", b"d1:ai1e1:ai2ee", b"i01e", b"01:a")
        for data in invalid:
            with self.subTest(data=data):
                with self.assertRaises(p2p.P2PReleaseError):
                    p2p.bdecode(data)

    def test_refuses_unapproved_discovery_or_unknown_top_level_fields(self) -> None:
        for field in (b"nodes", b"url-list", b"httpseeds", b"future-field"):
            with self.subTest(field=field):
                decoded = p2p.bdecode(self.build())
                decoded[field] = []
                with self.assertRaisesRegex(
                    p2p.P2PReleaseError, "unapproved peer discovery"
                ):
                    p2p.verify_metainfo(
                        p2p.bencode(decoded), self.artifact, self.checksum
                    )

    def test_signing_requires_the_shipped_primary_fingerprint(self) -> None:
        torrent = self.directory / "release.torrent"
        torrent.write_bytes(self.build())
        signature = Path(str(torrent) + ".asc")
        keyring = self.directory / "archive.gpg"
        keyring.touch()
        completed = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="fpr:::::::::AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA:\n", stderr=""
        )

        with mock.patch.object(p2p, "_run", return_value=completed) as run:
            with self.assertRaisesRegex(p2p.P2PReleaseError, "shipped archive key"):
                p2p.sign_torrent(
                    torrent, signature, keyring, p2p.DEFAULT_SIGNING_KEY
                )

        run.assert_called_once()

    def test_publication_never_replaces_an_existing_file(self) -> None:
        source = self.directory / "temporary"
        destination = self.directory / "published"
        source.write_bytes(b"new")
        destination.write_bytes(b"old")

        with self.assertRaisesRegex(p2p.P2PReleaseError, "refusing to replace"):
            p2p._publish_without_replacement(source, destination)
        self.assertEqual(source.read_bytes(), b"new")
        self.assertEqual(destination.read_bytes(), b"old")

        destination.unlink()
        p2p._publish_without_replacement(source, destination)
        self.assertFalse(source.exists())
        self.assertEqual(destination.read_bytes(), b"new")

    def test_verification_checks_signature_before_reading_torrent(self) -> None:
        torrent = self.directory / "missing.torrent"
        signature = Path(str(torrent) + ".asc")
        keyring = self.directory / "archive.gpg"

        with mock.patch.object(
            p2p, "verify_signature", side_effect=p2p.P2PReleaseError("bad signature")
        ):
            with mock.patch.object(Path, "read_bytes") as read_bytes:
                with self.assertRaisesRegex(p2p.P2PReleaseError, "bad signature"):
                    p2p.verify_release(
                        torrent, self.artifact, self.checksum, signature, keyring
                    )
        read_bytes.assert_not_called()


if __name__ == "__main__":
    unittest.main()
