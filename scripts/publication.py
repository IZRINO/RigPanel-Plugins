#!/usr/bin/env python3
"""Prepare a complete official GitHub Pages tree for an artifacts-first publish."""

import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import sys
import tempfile


HOST = "izrino.github.io"
DIRECTORY = "/RigPanel-Plugins/"
INDEX_URL = f"https://{HOST}{DIRECTORY}index.json"
INDEX_LIMIT = 512 * 1024
PACKAGE_LIMIT = 4 * 1024 * 1024
MAX_SEQUENCE = (1 << 53) - 1
COMMIT = re.compile(r"[0-9a-f]{40}")
HISTORY = re.compile(r"history/([0-9]{16})\.json")
STAGED = re.compile(r"staged/([0-9a-f]{64})\.json")
CLAIM = re.compile(r"sequence-claims/([0-9]{16})\.txt")
CLAIM_DIGEST = re.compile(rb"([0-9a-f]{64})\n")
ARTIFACT = re.compile(
    r"artifacts/[0-9a-f]{40}/([0-9a-f]{64})/([A-Za-z0-9_-]+)\.rgp(?:\.luau)?"
)


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-C", repo, "--no-replace-objects", "--literal-pathspecs", *args]
    )


def git_head(repo):
    if git(repo, "rev-parse", "--show-prefix") != b"\n":
        raise ValueError("expected the root of an archive Git checkout")
    head = git(repo, "rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()
    if not COMMIT.fullmatch(head):
        raise ValueError("archive HEAD must identify a full Git commit SHA")
    return head


def archive_files(repo, head):
    history = {}
    staged = {}
    claims = {}
    paths = set()
    listing = git(repo, "ls-tree", "-r", "-l", "-z", head, "--")
    for record in filter(None, listing.split(b"\0")):
        metadata, raw_path = record.split(b"\t", 1)
        mode, kind, oid, size = metadata.split()
        if mode != b"100644" or kind != b"blob":
            raise ValueError("archive entries must be ordinary data files")
        path = raw_path.decode("utf-8")
        if path in paths:
            raise ValueError("publication archive contains a duplicate path")
        paths.add(path)
        if path == ".gitattributes":
            continue
        if not 1 <= int(size) <= INDEX_LIMIT:
            raise ValueError("an archived publication file exceeds its byte limit or is empty")
        oid = oid.decode("ascii")
        if match := HISTORY.fullmatch(path):
            history[int(match.group(1))] = (Path(path).name, oid)
        elif match := STAGED.fullmatch(path):
            staged[match.group(1)] = oid
        elif match := CLAIM.fullmatch(path):
            body = git(repo, "cat-file", "blob", oid)
            digest = CLAIM_DIGEST.fullmatch(body)
            if not digest:
                raise ValueError("sequence claim must contain a single lowercase SHA-256 and LF")
            claims[int(match.group(1))] = digest.group(1).decode("ascii")
        else:
            raise ValueError("unexpected file in the publication archive")
    if sorted(history) != list(range(1, len(history) + 1)) or len(history) >= MAX_SEQUENCE:
        raise ValueError("official history must contain every sequence starting at 1")
    for sequence, digest in claims.items():
        if not 1 <= sequence <= len(history) + 1 or digest not in staged:
            raise ValueError("a sequence claim is outside the archive range or has no staged candidate")
    return history, staged, claims


def read_limited(path, limit):
    with path.open("rb") as file:
        data = file.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"{path.name} exceeds its byte limit")
    return data


def fetch(tls, relative, limit, *, allow_missing=False):
    if relative != "index.json" and not ARTIFACT.fullmatch(relative):
        raise ValueError("expected a canonical relative Pages path")
    connection = http.client.HTTPSConnection(HOST, 443, timeout=8, context=tls)
    try:
        connection.request("GET", DIRECTORY + relative, headers={"Accept-Encoding": "identity"})
        with connection.getresponse() as response:
            if response.status == 404 and allow_missing:
                return None
            if response.status != 200:
                raise ValueError(f"{relative}: HTTP {response.status}")
            if response.getheader("Content-Encoding", "identity").strip().lower() != "identity":
                raise ValueError(f"{relative}: server did not return raw identity bytes")
            data = response.read(limit + 1)
            if len(data) > limit:
                raise ValueError(f"{relative}: response exceeds its byte limit")
            return data
    finally:
        connection.close()


def unsigned_entries(index_path):
    index = json.loads(read_limited(index_path, INDEX_LIMIT))
    payload = index["payload"]
    if set(index) != {"payload"} or set(payload) != {"index_schema_version", "plugins"}:
        raise ValueError("expected an unsigned build candidate index")
    return payload["plugins"]


def artifact_metadata(entry):
    path = entry["download_url"]
    match = ARTIFACT.fullmatch(path)
    size = entry["size_bytes"]
    digest = entry["raw_sha256"]
    if not match or match.group(1) != digest or type(size) is not int or not 1 <= size <= PACKAGE_LIMIT:
        raise ValueError("publication requires exact relative immutable artifact paths and lengths")
    if re.fullmatch(r"CON|PRN|AUX|NUL|(?:COM|LPT)[1-9]", match.group(2), re.I):
        raise ValueError("artifact has a reserved Windows filename")
    if entry["plugin_id"] == "nicehck.pureaural":
        raise ValueError("nicehck.pureaural is reserved for the host")
    return path, size, digest


def fetch_artifact(tls, entry, *, allow_missing=False):
    path, size, digest = artifact_metadata(entry)
    data = fetch(tls, path, size, allow_missing=allow_missing)
    if data is not None:
        if len(data) != size:
            raise ValueError(f"{path}: published byte length differs from the index")
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"{path}: published digest differs from the index")
    return data


class SiteArtifacts:
    def __init__(self, directory, tls):
        self.directory = directory
        self.tls = tls
        self.paths = {}
        self.missing = set()

    def destination(self, entry):
        metadata = artifact_metadata(entry)
        relative = metadata[0]
        if self.paths.setdefault(relative.lower(), metadata) != metadata:
            raise ValueError("artifact paths or byte lengths conflict in the Pages tree")
        return self.directory / relative

    def restore(self, entry, *, allow_missing=False):
        dest = self.destination(entry)
        if dest.is_file():
            return dest
        if allow_missing and dest in self.missing:
            return None
        data = fetch_artifact(self.tls, entry, allow_missing=allow_missing)
        if data is None:
            self.missing.add(dest)
            return None
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return dest

    def include_candidate(self, candidate, entry):
        dest = self.destination(entry)
        path = candidate / entry["download_url"]
        if dest.exists():
            if read_limited(dest, PACKAGE_LIMIT) != read_limited(path, PACKAGE_LIMIT):
                raise ValueError("would replace previously published artifact bytes")
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)


def build_site(args, root, history, artifacts, reserved_digest):
    # The pinned tool places its own temporary tree beside --out. Keep its
    # parent shallow enough for GitHub's Windows runner and the local TEMP path.
    candidate = root.parent / "candidate"
    command = [
        sys.executable, args.tool, "build", "--repo", args.repo, "--commit", args.commit,
        "--cli", args.cli, "--index-url", INDEX_URL, "--out", candidate,
    ]
    for tree in history:
        command.extend(("--history", tree))
    subprocess.run(command, check=True)
    subprocess.run(
        [sys.executable, args.tool, "verify-tree", candidate, "--cli", args.cli, "--index-url", INDEX_URL],
        check=True,
    )

    index = candidate / "index.json"
    if reserved_digest is not None:
        if hashlib.sha256(read_limited(index, INDEX_LIMIT)).hexdigest() != reserved_digest:
            raise ValueError("this sequence is reserved for a different candidate; retry the original source commit")
    for entry in unsigned_entries(index):
        artifacts.include_candidate(candidate, entry)
    candidate.rename(root / "candidate")


def verify_archived_indexes(args, root, history):
    indexes = root / "history"
    if history:
        indexes.mkdir()
    for sequence, (name, oid) in sorted(history.items()):
        target = indexes / name
        target.write_bytes(git(args.archive, "cat-file", "blob", oid))
        stamp = json.loads(subprocess.check_output(
            [args.cli, "plugin", "source", "verify-index", target, INDEX_URL, "--official"]
        ))
        if not isinstance(stamp, dict) or stamp.get("sequence") != sequence:
            raise ValueError(f"{name}: index sequence does not match the archive")
    return sorted(indexes.glob("*.json"))


def restore_history(files, scratch, artifacts):
    trees = []
    for index in files:
        tree = scratch / index.stem
        tree.mkdir()
        os.link(index, tree / "index.json")
        for entry in json.loads(read_limited(index, INDEX_LIMIT))["payload"]["plugins"]:
            verified = artifacts.restore(entry)
            destination = tree / entry["download_url"]
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.link(verified, destination)
        trees.append(tree)
    return trees


def restore_staged(args, scratch, staged, artifacts):
    index = scratch / "staged-index.json"
    for digest, oid in sorted(staged.items()):
        data = git(args.archive, "cat-file", "blob", oid)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("staged index digest does not match its archive filename")
        index.write_bytes(data)
        subprocess.check_output([args.cli, "plugin", "source", "verify-index", index, INDEX_URL])
        for entry in unsigned_entries(index):
            artifacts.restore(entry, allow_missing=True)


def output_directory(requested):
    out = requested.parent.resolve(strict=True) / requested.name
    if out.exists() or out.is_symlink():
        raise ValueError("--out must be a new directory")
    return out


def finish_output(root, out, archive_head, sequence):
    (root / "sequence.txt").write_bytes(f"{sequence}\n".encode("ascii"))
    (root / "archive-base.txt").write_bytes(archive_head.encode("ascii") + b"\n")
    if out.exists() or out.is_symlink():
        raise ValueError("--out appeared while building the publication tree")
    root.rename(out)


def prepare(args):
    if not COMMIT.fullmatch(args.commit):
        raise ValueError("--commit must be the full 40-digit lowercase Git commit SHA")
    args.archive = args.archive.resolve(strict=True)
    args.repo = args.repo.resolve(strict=True)
    args.cli = args.cli.resolve(strict=True)
    args.tool = args.tool.resolve(strict=True)
    out = output_directory(args.out)

    archive_head = git_head(args.archive)
    history, staged, claims = archive_files(args.archive, archive_head)
    sequence = len(history) + 1
    with tempfile.TemporaryDirectory(prefix=".rp-", dir=out.parent) as temp:
        scratch = Path(temp)
        root = scratch / "out"
        root.mkdir()
        indexes = verify_archived_indexes(args, root, history)
        latest = read_limited(indexes[-1], INDEX_LIMIT) if indexes else None
        tls = ssl.create_default_context()
        active = fetch(tls, "index.json", INDEX_LIMIT, allow_missing=not indexes)
        if active != latest:
            raise ValueError("active index bytes differ from the latest archived official index")
        site = root / "site"
        site.mkdir()
        if latest is not None:
            (site / "index.json").write_bytes(latest)
        artifacts = SiteArtifacts(site, tls)
        trees = restore_history(indexes, scratch, artifacts)
        restore_staged(args, scratch, staged, artifacts)
        build_site(args, root, trees, artifacts, claims.get(sequence))
        finish_output(root, out, archive_head, sequence)
    print(f"Prepared publication sequence {sequence}.")


def recover(args):
    args.archive = args.archive.resolve(strict=True)
    args.cli = args.cli.resolve(strict=True)
    out = output_directory(args.out)
    archive_head = git_head(args.archive)
    history, staged, _ = archive_files(args.archive, archive_head)
    sequence = len(history)
    if sequence == 0:
        raise ValueError("the archive contains no signed publication to recover")

    with tempfile.TemporaryDirectory(prefix=".rp-", dir=out.parent) as temp:
        scratch = Path(temp)
        root = scratch / "out"
        root.mkdir()
        indexes = verify_archived_indexes(args, scratch, history)
        latest = read_limited(indexes[-1], INDEX_LIMIT)
        previous = read_limited(indexes[-2], INDEX_LIMIT) if sequence > 1 else None
        tls = ssl.create_default_context()
        active = fetch(tls, "index.json", INDEX_LIMIT, allow_missing=sequence == 1)
        if active not in (latest, previous):
            raise ValueError("active index bytes differ from both the archived index and its predecessor")

        site = root / "site"
        site.mkdir()
        if active is not None:
            (site / "index.json").write_bytes(active)
        artifacts = SiteArtifacts(site, tls)
        restore_history(indexes, scratch, artifacts)
        restore_staged(args, scratch, staged, artifacts)
        recovered = root / "recovered"
        recovered.mkdir()
        (recovered / "index.json").write_bytes(latest)
        finish_output(root, out, archive_head, sequence)
    print(f"Restored the Pages artifacts and archived index for publication sequence {sequence}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    publish = actions.add_parser("prepare")
    for name in ("archive", "repo", "cli", "tool", "out"):
        publish.add_argument(f"--{name}", required=True, type=Path)
    publish.add_argument("--commit", required=True)
    recovery = actions.add_parser("recover")
    for name in ("archive", "cli", "out"):
        recovery.add_argument(f"--{name}", required=True, type=Path)
    args = parser.parse_args()
    try:
        {"prepare": prepare, "recover": recover}[args.action](args)
    except (OSError, ValueError, RuntimeError, http.client.HTTPException, subprocess.CalledProcessError) as error:
        parser.exit(1, f"publication: {error}\n")


if __name__ == "__main__":
    main()
