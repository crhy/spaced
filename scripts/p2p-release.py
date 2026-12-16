#!/usr/bin/env python3
"""Build and verify signed P2P metadata for a Spaced Linux release ISO.

The torrent transports bytes.  Trust continues to come from the release's
published SHA-256 and the Spaced archive key.  The custom ``spaced`` dictionary
adds origin-authored SHA-256 piece hashes; ordinary BitTorrent v1 clients may
ignore it, while the release verifier requires it.
"""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any
from urllib.parse import urlsplit


PIECE_LENGTH = 1024 * 1024
FORMAT = b"spaced-p2p-v1"
MAX_TORRENT_BYTES = 16 * 1024 * 1024
DEFAULT_SIGNING_KEY = "6C16F77C2DAE19D262CFD9F0CC05F885576EBB05"
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_KEYRING = ROOT / "overlays/usr/share/keyrings/spaced-archive-keyring.gpg"


class P2PReleaseError(Exception):
    """A release artifact failed a validation or publication rule."""


def bencode(value: Any) -> bytes:
    """Return canonical bencode for the small type set used by metainfo."""
    if isinstance(value, bytes):
        return str(len(value)).encode("ascii") + b":" + value
    if isinstance(value, str):
        return bencode(value.encode("utf-8"))
    if isinstance(value, int):
        return b"i" + str(value).encode("ascii") + b"e"
    if isinstance(value, list):
        return b"l" + b"".join(bencode(item) for item in value) + b"e"
    if isinstance(value, dict):
        if not all(isinstance(key, bytes) for key in value):
            raise TypeError("bencode dictionary keys must be bytes")
        return (
            b"d"
            + b"".join(bencode(key) + bencode(value[key]) for key in sorted(value))
            + b"e"
        )
    raise TypeError(f"cannot bencode {type(value).__name__}")


class _BencodeParser:
    def __init__(self, data: bytes):
        self.data = data
        self.offset = 0

    def parse(self) -> Any:
        value = self._value(0)
        if self.offset != len(self.data):
            raise P2PReleaseError("torrent has trailing bencode data")
        return value

    def _value(self, depth: int) -> Any:
        if depth > 20:
            raise P2PReleaseError("torrent bencode nesting is too deep")
        if self.offset >= len(self.data):
            raise P2PReleaseError("torrent bencode ended early")
        marker = self.data[self.offset : self.offset + 1]
        if marker == b"i":
            return self._integer()
        if marker == b"l":
            self.offset += 1
            result = []
            while self._peek() != b"e":
                result.append(self._value(depth + 1))
            self.offset += 1
            return result
        if marker == b"d":
            self.offset += 1
            result = {}
            previous = None
            while self._peek() != b"e":
                key = self._bytes()
                if previous is not None and key <= previous:
                    raise P2PReleaseError(
                        "torrent dictionary keys are duplicate or not canonical"
                    )
                previous = key
                result[key] = self._value(depth + 1)
            self.offset += 1
            return result
        if marker.isdigit():
            return self._bytes()
        raise P2PReleaseError("torrent contains invalid bencode")

    def _peek(self) -> bytes:
        if self.offset >= len(self.data):
            raise P2PReleaseError("torrent bencode ended early")
        return self.data[self.offset : self.offset + 1]

    def _integer(self) -> int:
        end = self.data.find(b"e", self.offset + 1)
        if end < 0:
            raise P2PReleaseError("torrent integer is unterminated")
        raw = self.data[self.offset + 1 : end]
        if not re.fullmatch(rb"0|-?[1-9][0-9]*", raw):
            raise P2PReleaseError("torrent integer is not canonical")
        self.offset = end + 1
        return int(raw)

    def _bytes(self) -> bytes:
        colon = self.data.find(b":", self.offset)
        if colon < 0:
            raise P2PReleaseError("torrent byte string has no length delimiter")
        raw_length = self.data[self.offset : colon]
        if not re.fullmatch(rb"0|[1-9][0-9]*", raw_length):
            raise P2PReleaseError("torrent byte-string length is not canonical")
        length = int(raw_length)
        start = colon + 1
        end = start + length
        if end > len(self.data):
            raise P2PReleaseError("torrent byte string ended early")
        self.offset = end
        return self.data[start:end]


def bdecode(data: bytes) -> Any:
    if len(data) > MAX_TORRENT_BYTES:
        raise P2PReleaseError("torrent exceeds the 16 MiB metadata limit")
    return _BencodeParser(data).parse()


def read_published_sha256(path: Path, artifact_name: str) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise P2PReleaseError(f"cannot read checksum file {path}: {exc}") from exc
    match = re.fullmatch(
        rf"([0-9a-f]{{64}})  {re.escape(artifact_name)}\r?\n?", text
    )
    if not match:
        raise P2PReleaseError(
            f"{path} must contain exactly '<64 lowercase hex>  {artifact_name}'"
        )
    return match.group(1)


def hash_artifact(path: Path) -> tuple[int, str, bytes, bytes]:
    """Return size, whole SHA-256, concatenated SHA-1 and SHA-256 pieces."""
    whole = hashlib.sha256()
    sha1_pieces = bytearray()
    sha256_pieces = bytearray()
    size = 0
    try:
        with path.open("rb") as stream:
            while chunk := stream.read(PIECE_LENGTH):
                size += len(chunk)
                whole.update(chunk)
                # SHA-1 is required by the BitTorrent v1 wire format; it is not
                # the release trust check.  The signed SHA-256 map below is.
                sha1_pieces.extend(
                    hashlib.sha1(chunk, usedforsecurity=False).digest()
                )
                sha256_pieces.extend(hashlib.sha256(chunk).digest())
    except OSError as exc:
        raise P2PReleaseError(f"cannot read artifact {path}: {exc}") from exc
    if size == 0:
        raise P2PReleaseError("refusing to publish an empty artifact")
    return size, whole.hexdigest(), bytes(sha1_pieces), bytes(sha256_pieces)


def validate_tracker(url: str) -> bytes:
    try:
        encoded = url.encode("ascii")
    except UnicodeEncodeError as exc:
        raise P2PReleaseError("tracker URL must be ASCII") from exc
    try:
        parsed = urlsplit(url)
        # Accessing ``port`` also validates bracket and numeric-port syntax.
        parsed.port
        valid = (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and not parsed.fragment
        )
    except ValueError:
        valid = False
    if not valid:
        raise P2PReleaseError(
            f"tracker must be an HTTPS URL without credentials or a fragment: {url}"
        )
    return encoded


def build_metainfo(artifact: Path, checksum: Path, trackers: list[str]) -> bytes:
    if not trackers:
        raise P2PReleaseError("at least one allow-listed HTTPS tracker is required")
    encoded_trackers = []
    for tracker in trackers:
        encoded = validate_tracker(tracker)
        if encoded not in encoded_trackers:
            encoded_trackers.append(encoded)
    expected = read_published_sha256(checksum, artifact.name)
    size, whole_sha256, sha1_pieces, sha256_pieces = hash_artifact(artifact)
    if whole_sha256 != expected:
        raise P2PReleaseError(
            f"artifact SHA-256 {whole_sha256} does not match published {expected}"
        )
    metainfo = {
        b"announce": encoded_trackers[0],
        b"announce-list": [[tracker] for tracker in encoded_trackers],
        b"comment": b"Spaced Linux signed release artifact",
        b"created by": b"Spaced Linux p2p-release",
        b"encoding": b"UTF-8",
        b"info": {
            b"length": size,
            b"name": artifact.name.encode("utf-8"),
            b"piece length": PIECE_LENGTH,
            b"pieces": sha1_pieces,
            b"private": 1,
        },
        b"spaced": {
            b"format": FORMAT,
            b"piece length": PIECE_LENGTH,
            b"sha256": whole_sha256.encode("ascii"),
            b"sha256 pieces": sha256_pieces,
        },
    }
    return bencode(metainfo)


def _require_dict(value: Any, label: str) -> dict[bytes, Any]:
    if not isinstance(value, dict):
        raise P2PReleaseError(f"torrent {label} must be a dictionary")
    return value


def verify_metainfo(data: bytes, artifact: Path, checksum: Path) -> dict[str, Any]:
    metainfo = _require_dict(bdecode(data), "root")
    required_root = {
        b"announce",
        b"announce-list",
        b"comment",
        b"created by",
        b"encoding",
        b"info",
        b"spaced",
    }
    if set(metainfo) != required_root:
        raise P2PReleaseError(
            "torrent has unknown fields or unapproved peer discovery"
        )

    announce = metainfo.get(b"announce")
    announce_list = metainfo.get(b"announce-list")
    if not isinstance(announce, bytes) or not isinstance(announce_list, list):
        raise P2PReleaseError("torrent needs announce and announce-list fields")
    flattened = []
    for tier in announce_list:
        if not isinstance(tier, list) or len(tier) != 1 or not isinstance(tier[0], bytes):
            raise P2PReleaseError("each tracker must have its own announce-list tier")
        try:
            tracker = tier[0].decode("ascii")
        except UnicodeDecodeError as exc:
            raise P2PReleaseError("tracker URL must be ASCII") from exc
        validate_tracker(tracker)
        if tier[0] in flattened:
            raise P2PReleaseError("torrent has a duplicate tracker")
        flattened.append(tier[0])
    if not flattened or announce != flattened[0]:
        raise P2PReleaseError("announce must equal the first allow-listed tracker")

    info = _require_dict(metainfo.get(b"info"), "info")
    required_info = {b"length", b"name", b"piece length", b"pieces", b"private"}
    if set(info) != required_info:
        raise P2PReleaseError("torrent must describe exactly one private file")
    try:
        encoded_name = artifact.name.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise P2PReleaseError("artifact name is not UTF-8 encodable") from exc
    if info[b"name"] != encoded_name:
        raise P2PReleaseError("torrent file name does not match the release artifact")
    if info[b"piece length"] != PIECE_LENGTH:
        raise P2PReleaseError("torrent piece length is not the required 1 MiB")
    if info[b"private"] != 1:
        raise P2PReleaseError("torrent must set the private flag")

    spaced = _require_dict(metainfo.get(b"spaced"), "spaced metadata")
    required_spaced = {b"format", b"piece length", b"sha256", b"sha256 pieces"}
    if set(spaced) != required_spaced or spaced[b"format"] != FORMAT:
        raise P2PReleaseError("torrent has unsupported Spaced metadata")
    if spaced[b"piece length"] != PIECE_LENGTH:
        raise P2PReleaseError("Spaced chunk length is not the required 1 MiB")

    expected = read_published_sha256(checksum, artifact.name)
    size, whole_sha256, sha1_pieces, sha256_pieces = hash_artifact(artifact)
    checks = (
        (info[b"length"] == size, "torrent file size does not match the artifact"),
        (info[b"pieces"] == sha1_pieces, "torrent BitTorrent pieces do not match"),
        (
            spaced[b"sha256"] == whole_sha256.encode("ascii"),
            "torrent whole-file SHA-256 does not match",
        ),
        (
            spaced[b"sha256 pieces"] == sha256_pieces,
            "torrent SHA-256 chunks do not match",
        ),
        (whole_sha256 == expected, "artifact does not match its published checksum"),
    )
    for passed, message in checks:
        if not passed:
            raise P2PReleaseError(message)
    return {
        "artifact": artifact.name,
        "bytes": size,
        "pieces": len(sha256_pieces) // hashlib.sha256().digest_size,
        "sha256": whole_sha256,
        "trackers": [tracker.decode("ascii") for tracker in flattened],
    }


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command, check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
    except FileNotFoundError as exc:
        raise P2PReleaseError(f"required command is missing: {command[0]}") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "command failed").strip()
        raise P2PReleaseError(f"{command[0]} failed: {detail}") from exc


def keyring_primary_fingerprint(keyring: Path) -> str:
    result = _run(["gpg", "--batch", "--show-keys", "--with-colons", str(keyring)])
    for line in result.stdout.splitlines():
        fields = line.split(":")
        if fields[0] == "fpr" and len(fields) > 9:
            return fields[9].upper()
    raise P2PReleaseError(f"no primary fingerprint found in {keyring}")


def verify_signature(torrent: Path, signature: Path, keyring: Path) -> None:
    if not keyring.is_file():
        raise P2PReleaseError(f"shipped keyring is missing: {keyring}")
    if not signature.is_file():
        raise P2PReleaseError(f"detached signature is missing: {signature}")
    _run(["gpgv", "--keyring", str(keyring), str(signature), str(torrent)])


def sign_torrent(torrent: Path, signature: Path, keyring: Path, signing_key: str) -> None:
    signing_key = signing_key.upper()
    if not re.fullmatch(r"[0-9A-F]{40}", signing_key):
        raise P2PReleaseError("signing key must be a full 40-hex fingerprint")
    if keyring_primary_fingerprint(keyring) != signing_key:
        raise P2PReleaseError("signing key does not match the shipped archive key")
    _run(["gpg", "--batch", "--list-secret-keys", signing_key])
    _run(
        [
            "gpg",
            "--batch",
            "--yes",
            "--local-user",
            signing_key,
            "--digest-algo",
            "SHA256",
            "--armor",
            "--detach-sign",
            "--output",
            str(signature),
            str(torrent),
        ]
    )
    verify_signature(torrent, signature, keyring)


def _publish_without_replacement(source: Path, destination: Path) -> None:
    """Atomically publish a same-filesystem file, refusing any existing name."""
    try:
        os.link(source, destination)
    except FileExistsError as exc:
        raise P2PReleaseError(
            f"refusing to replace existing P2P release metadata: {destination}"
        ) from exc
    except OSError as exc:
        raise P2PReleaseError(f"cannot publish {destination}: {exc}") from exc
    try:
        source.unlink()
    except OSError as exc:
        destination.unlink(missing_ok=True)
        raise P2PReleaseError(f"cannot finalize {destination}: {exc}") from exc


def create_release(
    artifact: Path,
    checksum: Path,
    trackers: list[str],
    output: Path,
    signature: Path,
    keyring: Path,
    signing_key: str,
) -> dict[str, Any]:
    data = build_metainfo(artifact, checksum, trackers)
    if output.parent != signature.parent:
        raise P2PReleaseError(
            "torrent and signature must use the same directory for safe publication"
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() or signature.exists():
        if output.is_file() and signature.is_file() and output.read_bytes() == data:
            verify_signature(output, signature, keyring)
            return verify_metainfo(data, artifact, checksum)
        raise P2PReleaseError(
            "refusing to replace existing P2P release metadata; remove unpublished files first"
        )

    descriptor = None
    temporary_torrent = None
    temporary_signature = None
    published_signature = False
    try:
        descriptor, raw_path = tempfile.mkstemp(
            dir=output.parent, prefix=f".{output.name}.", suffix=".tmp"
        )
        temporary_torrent = Path(raw_path)
        with os.fdopen(descriptor, "wb") as stream:
            descriptor = None
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        temporary_signature = Path(str(temporary_torrent) + ".asc")
        sign_torrent(
            temporary_torrent, temporary_signature, keyring, signing_key
        )
        os.chmod(temporary_torrent, 0o644)
        os.chmod(temporary_signature, 0o644)
        # A new signature with an old descriptor fails closed during this tiny
        # interval.  Replacing the descriptor first could expose unsigned bytes.
        _publish_without_replacement(temporary_signature, signature)
        temporary_signature = None
        published_signature = True
        _publish_without_replacement(temporary_torrent, output)
        temporary_torrent = None
        published_signature = False
        directory_fd = os.open(output.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if descriptor is not None:
            os.close(descriptor)
        if published_signature:
            signature.unlink(missing_ok=True)
        for temporary in (temporary_signature, temporary_torrent):
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return verify_metainfo(data, artifact, checksum)


def verify_release(
    torrent: Path, artifact: Path, checksum: Path, signature: Path, keyring: Path
) -> dict[str, Any]:
    verify_signature(torrent, signature, keyring)
    try:
        data = torrent.read_bytes()
    except OSError as exc:
        raise P2PReleaseError(f"cannot read torrent {torrent}: {exc}") from exc
    return verify_metainfo(data, artifact, checksum)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build or verify signed P2P metadata for a Spaced release ISO"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    create = subparsers.add_parser("create", help="build and sign release metadata")
    create.add_argument("artifact", type=Path)
    create.add_argument("--checksum", type=Path)
    create.add_argument("--announce", action="append", required=True, metavar="HTTPS_URL")
    create.add_argument("--output", type=Path)
    create.add_argument("--signature", type=Path)
    create.add_argument("--keyring", type=Path, default=DEFAULT_KEYRING)
    create.add_argument(
        "--signing-key",
        default=os.environ.get("SPACED_P2P_SIGNING_KEY", DEFAULT_SIGNING_KEY),
    )

    verify = subparsers.add_parser("verify", help="verify metadata, signature, and ISO")
    verify.add_argument("torrent", type=Path)
    verify.add_argument("artifact", type=Path)
    verify.add_argument("--checksum", type=Path)
    verify.add_argument("--signature", type=Path)
    verify.add_argument("--keyring", type=Path, default=DEFAULT_KEYRING)
    return parser


def _print_report(action: str, report: dict[str, Any]) -> None:
    print(
        f"p2p-release: {action} {report['artifact']}: {report['bytes']} bytes, "
        f"{report['pieces']} SHA-256 pieces, {report['sha256']}"
    )


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "create":
            artifact = args.artifact.resolve()
            checksum = (args.checksum or Path(str(artifact) + ".sha256")).resolve()
            output = (args.output or Path(str(artifact) + ".torrent")).resolve()
            signature = (args.signature or Path(str(output) + ".asc")).resolve()
            report = create_release(
                artifact,
                checksum,
                args.announce,
                output,
                signature,
                args.keyring.resolve(),
                args.signing_key,
            )
            _print_report("created", report)
        else:
            torrent = args.torrent.resolve()
            artifact = args.artifact.resolve()
            checksum = (args.checksum or Path(str(artifact) + ".sha256")).resolve()
            signature = (args.signature or Path(str(torrent) + ".asc")).resolve()
            report = verify_release(
                torrent, artifact, checksum, signature, args.keyring.resolve()
            )
            _print_report("verified", report)
    except P2PReleaseError as exc:
        print(f"p2p-release: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
