"""The rendered report, on copies of the committed record. No compiler needed.

The record is read-only here: every test works on its own deep copy of its
document, so the append-only record is never rewritten.
"""

import copy
import json
import os
import tempfile
import unittest
from unittest import mock

from harness import __main__ as cli
from harness import build, report

RECORD = os.path.join(cli.RECORDS, "20261221T174714Z-ab0fc13")
FIRMWARE = "verification/footprint/firmware"
STIMULUS = "verification/footprint/stimulus"
SOURCE_FILES = (
    f"{FIRMWARE}/link.ld",
    f"{FIRMWARE}/rom_stub.S",
    f"{STIMULUS}/session.txt",
    f"{STIMULUS}/session.expect",
)
RESTATED = ("64 and 128 bytes", "32-entry", "Ten commands", "initialized data, so the image")
FORGE = "https://github.com/example/example"
OUTPUTS = ("verification/footprint/build", "verification/records/footprint/20260101T000000Z-abcdef0")


def recorded():
    with open(os.path.join(RECORD, "footprint.json")) as f:
        return json.load(f)


def copy_of_record(**changes):
    doc = copy.deepcopy(recorded())
    doc.update(changes)
    return doc


class StaticBytesTouched(unittest.TestCase):
    """``simulation.static_bytes_touched`` is the most one run touched, counted out of the static extent."""

    def render(self, touched):
        doc = copy_of_record()
        doc["results"]["baseline"]["simulation"]["static_bytes_touched"] = touched
        return report.render(doc)

    def test_partial_coverage_names_touched_and_extent(self):
        text = self.render(500)
        self.assertIn("The most any one of the 64 runs read or wrote is 500 of the 576 bytes of static data", text)
        self.assertIn("| Static data | | | 576 |", text)
        self.assertNotIn("all 500 bytes", text)
        self.assertNotIn("were touched", text)

    def test_full_coverage_names_touched_and_extent(self):
        text = self.render(576)
        self.assertIn("The most any one of the 64 runs read or wrote is 576 of the 576 bytes of static data", text)


class StrictLinkColumn(unittest.TestCase):
    """The Limit checks table shows the strict 4 KiB link as the linker reported it."""

    def test_the_recorded_overflow_byte_counts_are_both_shown(self):
        table = report.render(copy_of_record()).split("## Limit checks")[1].split("## Consistency checks")[0]
        self.assertRegex(table, r"\| `baseline`:.*\| links \|")
        self.assertRegex(table, r"\| `O0`:.*\| `ISRAM` overflowed by 388 \|")
        self.assertRegex(table, r"\| `log512`:.*\| `DSRAM` overflowed by 320 \|")

    def test_the_counts_are_read_from_the_kept_message_by_the_build_parser(self):
        doc = copy_of_record()
        message = "ld: region `ISRAM' overflowed by 72 bytes\nld: region `DSRAM' overflowed by 32 bytes"
        doc["results"]["O0"]["strict_link"]["message"] = message
        with mock.patch.object(build, "strict_overflow", wraps=build.strict_overflow) as parser:
            text = report.render(doc)
        parser.assert_any_call(message)
        self.assertIn("| `ISRAM` overflowed by 72; `DSRAM` overflowed by 32 |", text)


class WorkloadDescription(unittest.TestCase):
    """The description names the measured sources instead of restating their constants."""

    def test_no_workload_constant_is_restated(self):
        text = report.render(copy_of_record())
        self.assertIn("`uartmon` is a line-oriented UART command monitor", text)
        for restated in RESTATED:
            self.assertNotIn(restated, text)
        self.assertIn(f"`{FIRMWARE}/`", text)

    def test_no_source_reference_is_relative_to_the_record_directory(self):
        for doc in (copy_of_record(), copy_of_record(source_tree_dirty=True, source_url=FORGE)):
            self.assertNotRegex(report.render(doc), r"\]\(\.\./\.\./")


class SourceReferences(unittest.TestCase):
    """Where the measured sources are, said only as firmly as the document knows."""

    def setUp(self):
        self.commit = recorded()["source_commit"]

    def test_clean_tree_links_every_source_at_the_recorded_commit(self):
        text = report.render(copy_of_record(source_tree_dirty=False, source_url=FORGE))
        firmware = f"[`{FIRMWARE}/`]({FORGE}/tree/{self.commit}/{FIRMWARE}/)"
        self.assertIn(f"The sources measured are {firmware} at commit `{self.commit[:12]}`", text)
        for path in SOURCE_FILES:
            self.assertIn(f"[`{path}`]({FORGE}/blob/{self.commit}/{path})", text)

    def test_clean_links_are_the_same_from_the_measurement_and_the_record_directory(self):
        doc = copy_of_record(source_tree_dirty=False, source_url=FORGE)
        firmware_link = f"]({FORGE}/tree/{self.commit}/{FIRMWARE}/)"
        with tempfile.TemporaryDirectory() as root:
            for out in OUTPUTS:
                os.makedirs(os.path.join(root, out))
                cli.write_outputs(doc, os.path.join(root, out))
                with open(os.path.join(root, out, "README.md")) as f:
                    self.assertIn(firmware_link, f.read())

    def test_clean_tree_without_a_repository_url_names_the_commit_and_the_path(self):
        text = report.render(copy_of_record(source_tree_dirty=False))
        self.assertIn(f"The sources measured are `{FIRMWARE}/` at commit `{self.commit[:12]}`", text)
        self.assertNotIn("https://", text)

    def test_dirty_tree_does_not_tie_the_sources_to_the_commit(self):
        text = report.render(copy_of_record(source_tree_dirty=True, source_url=FORGE))
        uncommitted = "with uncommitted changes under `verification/footprint`, so that commit does not identify them"
        self.assertIn(f"The sources measured are `{FIRMWARE}/` as the working tree held them: ", text)
        self.assertIn(uncommitted, text)
        self.assertIn("The per-file hashes in [`footprint.json`](footprint.json) do.", text)
        self.assertIn("uncommitted changes under `verification/footprint`", text.split("## Reproduce")[1])
        self.assertNotIn("https://", text)

    def test_document_without_cleanliness_metadata_renders_without_a_commit_claim(self):
        text = report.render(copy_of_record(source_url=FORGE))
        workload = text.split("## Workload")[1].split("## Build")[0]
        self.assertIn(f"The sources measured are `{FIRMWARE}/`, workload revision `0735d3a8a99d`", workload)
        self.assertNotIn("uncommitted", workload)
        self.assertNotIn("https://", text)
        for path in SOURCE_FILES:
            self.assertIn(f"`{path}`", text)


class SourceState(unittest.TestCase):
    """What the harness records about the tree it measured in."""

    def test_tree_dirty_is_true_false_or_unknown(self):
        for status, expected in (("", False), (" M verification/footprint/firmware/uartmon.c", True), (None, None)):
            with self.subTest(status=status), mock.patch.object(cli, "_git", return_value=status):
                self.assertIs(cli._tree_dirty(), expected)

    def test_source_url_is_the_github_repository_of_origin(self):
        for remote, expected in (
            ("https://github.com/example/example.git", FORGE),
            ("https://github.com/example/example", FORGE),
            ("git@github.com:example/example.git", FORGE),
            ("https://user@github.com/example/example.git", FORGE),
            ("https://gitlab.com/example/example.git", None),
            (None, None),
        ):
            with self.subTest(remote=remote), mock.patch.object(cli, "_git", return_value=remote):
                self.assertEqual(cli._source_url(), expected)


if __name__ == "__main__":
    unittest.main()
