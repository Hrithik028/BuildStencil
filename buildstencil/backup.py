"""Portable snapshots of an idle mission store and its managed Git products."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory

from buildstencil.projects import load_project
from buildstencil.releases import sha
from buildstencil.worktrees import Workspace, _git, _regular


def checksum(path):
    _regular(path)
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inspect_store(db):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Database integrity check failed")
    if db.execute("SELECT 1 FROM missions WHERE lease_token IS NOT NULL").fetchone():
        raise ValueError("Wait for the active lease to finish")
    ids = {row[0] for row in db.execute("SELECT id FROM missions")}
    if any(not re.fullmatch("[a-f0-9]{32}", mid) for mid in ids):
        raise ValueError("Invalid mission ID")
    return ids


def verify_products(db, products):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='product_releases'").fetchone():
        return
    for mid, archive, raw in db.execute("SELECT mid,archive,evidence FROM product_releases"):
        proof = json.loads(raw)
        if sha(archive) != proof["digest"]:
            raise ValueError("Release digest mismatch")
        if proof.get("commit"):
            root = products / mid
            if not (root / "stencil.json").is_file():
                raise ValueError("Missing product repository")
            workspace = Workspace(root, base_commit=proof["commit"])
            files = load_project(archive)[0]
            tracked = _git(workspace.repo, "ls-tree", "-r", "--name-only", workspace.base).splitlines()
            if set(tracked) != files.keys():
                raise ValueError("Release file list changed")
            for name, text in files.items():
                blob = _git(workspace.repo, "rev-parse", workspace.base + ":" + name)
                data = text.encode()
                algorithm = "sha1" if len(blob) == 40 else "sha256"
                if hashlib.new(algorithm, f"blob {len(data)}\0".encode() + data).hexdigest() != blob:
                    raise ValueError("Release source differs from Git")


def backup(source, destination):
    _regular(source)
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        root = Path(tmp) / "snapshot"
        root.mkdir()
        with closing(sqlite3.connect(source)) as fence, closing(sqlite3.connect(source)) as src, \
                closing(sqlite3.connect(root / "missions.db")) as db:
            fence.execute("BEGIN IMMEDIATE")
            src.backup(db)
            ids = inspect_store(db)
            products = source.parent / "products"
            verify_products(db, products)
            for mid in sorted(ids):
                product = products / mid
                if not product.exists():
                    continue
                if not (product / "stencil.json").is_file():
                    raise ValueError("Unregistered product")
                ws = Workspace(product)
                if any(ws.records.iterdir()) or any(ws.trees.iterdir()) or _git(ws.repo, "status", "--porcelain", "--ignored"):
                    raise ValueError("Resolve pending worktrees and local changes before backup")
                _git(ws.repo, "bundle", "create", str((root / (mid + ".bundle")).resolve()), "--branches")
        manifest = {p.name: checksum(p) for p in root.iterdir()}
        index = root / "manifest.json"
        index.write_text(json.dumps(manifest, sort_keys=True), encoding="utf8")
        expected = checksum(index)
        root.rename(destination)
        return expected


def restore(snapshot, destination, expected):
    if destination.exists():
        raise FileExistsError(destination)
    index = snapshot / "manifest.json"
    if checksum(index) != expected:
        raise ValueError("Untrusted manifest digest")
    entries = json.loads(index.read_text(encoding="utf8"))
    if "missions.db" not in entries:
        raise ValueError("Missing database")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        root = Path(tmp) / "restored"
        root.mkdir()
        for name, digest in entries.items():
            if name != "missions.db" and not re.fullmatch(r"[a-f0-9]{32}\.bundle", name):
                raise ValueError("Unexpected backup entry")
            src = snapshot / name
            _regular(src)
            target = (root if name == "missions.db" else Path(tmp)) / name
            shutil.copyfile(src, target)
            if checksum(target) != digest:
                raise ValueError("Snapshot digest mismatch")
        with closing(sqlite3.connect(root / "missions.db")) as db:
            ids = inspect_store(db)
            for bundle in Path(tmp).glob("*.bundle"):
                if bundle.stem not in ids:
                    raise ValueError("Unknown product")
                product = root / "products" / bundle.stem
                repo = product / "product"
                repo.mkdir(parents=True)
                _git(repo, "init", "-q", "--initial-branch=restore", "--template=")
                _git(repo, "bundle", "verify", str(bundle.resolve()))
                _git(repo, "fetch", "--no-tags", str(bundle.resolve()), "refs/heads/*:refs/heads/*")
                _git(repo, "checkout", "-q", "seed")
                _git(repo, "fsck", "--strict")
                (product / "registry").mkdir()
                (product / "trees").mkdir()
                (product / "stencil.json").write_text(json.dumps({"seed": _git(repo, "rev-parse", "HEAD")}))
            verify_products(db, root / "products")
        root.rename(destination)
    return destination / "missions.db"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--restore", metavar="MANIFEST_SHA256")
    args = parser.parse_args()
    if args.restore:
        print(restore(args.source, args.destination, args.restore))
    else:
        print(backup(args.source, args.destination))
