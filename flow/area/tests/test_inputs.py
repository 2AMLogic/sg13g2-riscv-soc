"""Pinned inputs: loaded, resolved from a sibling checkout, a URL or the PDK install, and hash-checked."""

import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

from harness import inputs

SPEC = {
    "repository": "2AMLogic/sg13g2-riscv-soc",
    "pull_request": 9,
    "head": "39e93f85d59cb97b48c39233f0c9aba31ef9dc13",
    "status": "proposed",
}


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, text=True).stdout.strip()


def sibling_repo(root, name, files):
    path = os.path.join(root, name)
    os.makedirs(path)
    git(path, "init", "-q")
    git(path, "config", "user.email", "t@example.com")
    git(path, "config", "user.name", "t")
    for rel, text in files.items():
        os.makedirs(os.path.dirname(os.path.join(path, rel)), exist_ok=True)
        with open(os.path.join(path, rel), "w") as fh:
            fh.write(text)
    git(path, "add", "-A")
    git(path, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "init")
    return (
        path,
        git(path, "rev-parse", "HEAD"),
        {rel: hashlib.sha256(text.encode()).hexdigest() for rel, text in files.items()},
    )


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


class ResolveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        self.out = os.path.join(self.root, "fresh", "build", "inputs")
        _, commit, _ = sibling_repo(self.root, "origin", {"rtl/a.sv": "module a; endmodule\n"})
        self.commit = commit
        self.pins = inputs.Pins(
            repositories={
                "origin": inputs.Repository("example/origin", commit),
                "pdk": inputs.Repository("example/pdk", "0" * 40, release="v0.3.0", variant="ihp-sg13g2"),
            },
            files=(
                inputs.File("origin", "rtl", "rtl/a.sv", digest("module a; endmodule\n")),
                inputs.File("pdk", "liberty", "ihp-sg13g2/libs.ref/x/lib/x.lib", digest("library (x) {}\n")),
            ),
            spec_source=SPEC,
        )

    def pdk_file(self, text="library (x) {}\n"):
        path = os.path.join(self.root, "pdk", "ihp-sg13g2", "libs.ref", "x", "lib", "x.lib")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)
        return os.path.join(self.root, "pdk")

    def test_from_a_sibling_checkout_and_the_pdk_install(self):
        resolved = inputs.resolve(self.pins, self.out, siblings_root=self.root, pdk_root=self.pdk_file())
        by_role = {r.role: r for r in resolved}
        self.assertEqual(by_role["rtl"].via, "sibling:origin")
        self.assertFalse(any(self.root in r.via for r in resolved), "no machine path is recorded")
        self.assertEqual(by_role["liberty"].via, "PDK install")
        self.assertTrue(all(r.verified for r in resolved))
        with open(os.path.join(self.out, "origin", "rtl", "a.sv")) as fh:
            self.assertEqual(fh.read(), "module a; endmodule\n")
        with open(os.path.join(self.out, "pdk", "ihp-sg13g2", "libs.ref", "x", "lib", "x.lib")) as fh:
            self.assertEqual(fh.read(), "library (x) {}\n")

    def test_from_the_pinned_url_when_no_sibling_has_the_commit(self):
        seen = []

        def download(url):
            seen.append(url)
            return b"module a; endmodule\n"

        with mock.patch.object(inputs, "download", download):
            resolved = inputs.resolve(
                self.pins, self.out, siblings_root=os.path.join(self.root, "empty"), pdk_root=self.pdk_file()
            )
        self.assertEqual(seen, [f"https://raw.githubusercontent.com/example/origin/{self.commit}/rtl/a.sv"])
        self.assertEqual({r.role: r.via for r in resolved}["rtl"], "pinned URL")

    def locked_core(self):
        core = inputs.Repository("example/cve2", "c" * 40, file_list="soc:reuse.lock.json")
        sources = {"rtl/z.sv": "module z; endmodule\n", "rtl/a.sv": "module a; endmodule\n"}
        entries = [{"upstream": path, "sha256": digest(text)} for path, text in sources.items()]
        lock = json.dumps({"imports": [{"from": core.url, "commit": core.commit, "files": entries}]})
        _, commit, _ = sibling_repo(self.root, "soc-upstream", {"reuse.lock.json": lock})
        lock_file = inputs.File("soc", "core-lock", "reuse.lock.json", digest(lock))
        repositories = {"soc": inputs.Repository("example/soc-upstream", commit), "cpu": core}
        return inputs.Pins(repositories, (lock_file,), SPEC), sources

    def test_lock_expansion_preserves_file_identity_and_order(self):
        pins, sources = self.locked_core()
        base_url = f"https://raw.githubusercontent.com/example/cve2/{pins.commit('cpu')}"
        downloads = {f"{base_url}/{path}": text.encode() for path, text in sources.items()}
        with mock.patch.object(inputs, "download", side_effect=downloads.__getitem__):
            lock, *core = inputs.resolve(pins, self.out, siblings_root=self.root)

        self.assertEqual(lock.file, pins.files[0])
        self.assertEqual(lock.via, "sibling:soc-upstream")
        self.assertEqual(lock.local, os.path.join(self.out, "soc", "reuse.lock.json"))
        self.assertEqual([r.path for r in core], list(sources))
        for r in core:
            content = sources[r.path]
            self.assertEqual(r.file, inputs.File("cpu", "core", r.path, digest(content)))
            self.assertEqual(r.commit, pins.commit("cpu"))
            self.assertEqual(r.via, "pinned URL")
            self.assertTrue(r.verified)
            self.assertEqual(r.local, os.path.join(self.out, "cpu", r.path))
            self.assertEqual(Path(r.local).read_bytes(), content.encode())

    def test_final_lock_entry_digest_mismatch_leaves_destination_absent(self):
        pins, sources = self.locked_core()
        with mock.patch.object(inputs, "download", side_effect=[sources["rtl/z.sv"].encode(), b"damaged"]):
            with self.assertRaises(inputs.InputsError) as caught:
                inputs.resolve(pins, self.out, siblings_root=self.root)
        self.assertEqual(
            str(caught.exception),
            f"example/cve2 {pins.commit('cpu')[:12]} rtl/a.sv: "
            f"sha256 {digest('damaged')}, pinned {digest(sources['rtl/a.sv'])}",
        )
        self.assertFalse(os.path.exists(self.out))

    def test_a_hash_mismatch_fails_and_leaves_nothing_behind(self):
        pins = replace(self.pins, files=(inputs.File("origin", "rtl", "rtl/a.sv", "0" * 64), self.pins.files[1]))
        with self.assertRaises(inputs.InputsError) as caught:
            inputs.resolve(pins, self.out, siblings_root=self.root, pdk_root=self.pdk_file())
        self.assertIn("rtl/a.sv", str(caught.exception))
        self.assertFalse(os.path.exists(self.out))

    def test_a_pdk_file_that_is_not_the_pinned_bytes_fails(self):
        with self.assertRaises(inputs.InputsError) as caught:
            inputs.resolve(self.pins, self.out, siblings_root=self.root, pdk_root=self.pdk_file("library (y) {}\n"))
        self.assertIn("x.lib", str(caught.exception))

    def test_a_missing_file_fails(self):
        with mock.patch.object(inputs, "download", side_effect=inputs.InputsError("download failed")):
            with self.assertRaises(inputs.InputsError):
                inputs.resolve(
                    self.pins, self.out, siblings_root=os.path.join(self.root, "empty"), pdk_root=self.pdk_file()
                )
        self.assertFalse(os.path.exists(self.out))

    def test_no_pdk_root_names_the_file(self):
        with self.assertRaises(inputs.InputsError) as caught:
            inputs.resolve(self.pins, self.out, siblings_root=self.root, pdk_root=None)
        self.assertIn("x.lib", str(caught.exception))


class LoadTest(unittest.TestCase):
    def write(self, doc):
        path = os.path.join(tempfile.mkdtemp(), "pins.json")
        with open(path, "w") as fh:
            json.dump(doc, fh)
        return path

    def valid(self):
        return {
            "schema": 1,
            "spec_source": SPEC,
            "repositories": {"origin": {"url": "example/origin", "commit": "a" * 40}},
            "files": [{"repo": "origin", "role": "rtl", "path": "rtl/a.sv", "sha256": "b" * 64}],
        }

    def test_loads(self):
        pins = inputs.load(self.write(self.valid()))
        self.assertEqual(pins.repositories["origin"].commit, "a" * 40)
        self.assertEqual(pins.files[0].path, "rtl/a.sv")
        self.assertEqual(pins.commit("origin"), "a" * 40)

    def test_rejects_a_malformed_manifest(self):
        for mutate in (
            lambda d: d.update(schema=2),
            lambda d: d["files"].append({"repo": "origin", "role": "rtl", "path": "rtl/a.sv", "sha256": "c" * 64}),
            lambda d: d["files"][0].update(sha256="abc"),
            lambda d: d["files"][0].update(repo="elsewhere"),
            lambda d: d["repositories"]["origin"].update(commit="short"),
        ):
            doc = self.valid()
            mutate(doc)
            with self.assertRaises(inputs.PinsError):
                inputs.load(self.write(doc))

    def test_the_committed_manifest_is_valid(self):
        pins = inputs.load()
        self.assertEqual(pins.commit("core"), "d7f21568028a1114be663599bd42145dccf28928")
        self.assertEqual(len(pins.files), 18)
        self.assertEqual(pins.spec_source["head"], "39e93f85d59cb97b48c39233f0c9aba31ef9dc13")


if __name__ == "__main__":
    unittest.main()
