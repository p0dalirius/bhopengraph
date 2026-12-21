import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from zlib import error as DecompressionError

from bhopengraph import Edge, Node, OpenGraph


class TestZip(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.archive = Path(directory.name) / "data.ZIP"
        self.graph = OpenGraph("Example")
        self.graph.add_node(Node("a", ["Thing"]))
        self.links = OpenGraph("Example")
        self.links.add_edge(Edge("a", "external", "Related"))

    def test_single_graph_file_round_trip(self):
        self.assertTrue(self.graph.export_to_file(self.archive, indent=2))
        with ZipFile(self.archive) as archive:
            self.assertEqual(archive.namelist(), ["payload.json"])
            self.assertEqual(
                json.loads(archive.read("payload.json")), self.graph.export_to_dict()
            )
        loaded = OpenGraph()
        self.assertTrue(loaded.import_from_file(self.archive))
        self.assertEqual(loaded.export_to_dict(), self.graph.export_to_dict())

    def test_archive_import_preserves_sources_and_rejects_lossy_merge(self):
        self.links.source_kind = None
        self.assertTrue(
            OpenGraph.export_zip(
                self.archive, {"nodes.json": self.graph, "links.json": self.links}
            )
        )
        loaded = OpenGraph.load_zip(self.archive)
        self.assertEqual(loaded["nodes.json"].source_kind, "Example")
        self.assertIsNone(loaded["links.json"].source_kind)
        self.assertEqual(loaded["links.json"].get_edge_count(), 1)
        destination = OpenGraph("Previous")
        self.assertFalse(destination.import_from_file(self.archive))
        self.assertEqual(destination.source_kind, "Previous")
        self.assertEqual(len(destination), 0)

    def test_archive_import_merges_compatible_members(self):
        self.assertTrue(
            OpenGraph.export_zip(
                self.archive, {"nodes.json": self.graph, "links.json": self.links}
            )
        )
        loaded = OpenGraph()
        self.assertTrue(loaded.import_from_file(self.archive))
        self.assertEqual(set(loaded.nodes), {"a"})
        self.assertEqual(loaded.get_edge_count(), 1)
        self.assertEqual(loaded.source_kind, "Example")

    def test_archive_import_rejects_overlapping_records(self):
        self.assertTrue(
            OpenGraph.export_zip(
                self.archive, {"one.json": self.graph, "two.json": self.graph}
            )
        )
        self.assertEqual(len(OpenGraph.load_zip(self.archive)), 2)
        self.assertFalse(OpenGraph().import_from_file(self.archive))

    def test_archive_export_rejects_bad_names_before_writing(self):
        self.archive.write_bytes(b"previous contents")
        for name in ("nested/data.json", "other.zip", "data\\nested.json"):
            with self.subTest(name=name):
                self.assertFalse(OpenGraph.export_zip(self.archive, {name: self.graph}))
                self.assertEqual(self.archive.read_bytes(), b"previous contents")

    def test_bytes_path_and_metadata_free_export(self):
        path = os.fsencode(self.archive)
        self.graph.source_kind = 123
        self.assertTrue(self.graph.export_to_file(path, include_metadata=False))
        with ZipFile(self.archive) as archive:
            self.assertNotIn("metadata", json.loads(archive.read("payload.json")))
        loaded = OpenGraph()
        self.assertTrue(loaded.import_from_file(path))
        self.assertIsNone(loaded.source_kind)

    def test_archive_write_failure_preserves_existing_file(self):
        self.archive.write_bytes(b"previous contents")
        with patch.object(ZipFile, "writestr", side_effect=OSError):
            self.assertFalse(self.graph.export_to_file(self.archive))
        self.assertEqual(self.archive.read_bytes(), b"previous contents")

    def test_archive_decompression_failure_returns_false(self):
        self.assertTrue(self.graph.export_to_file(self.archive))
        with patch.object(ZipFile, "open", side_effect=DecompressionError):
            self.assertFalse(self.graph.import_from_file(self.archive))

    def test_cli_validates_archives_without_merging_members(self):
        self.links.source_kind = None
        self.assertTrue(
            OpenGraph.export_zip(
                self.archive, {"nodes.json": self.graph, "links.json": self.links}
            )
        )
        command = [
            sys.executable,
            "-m",
            "bhopengraph",
            "validate",
            "--file",
            str(self.archive),
            "--json",
        ]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout), {"valid": True, "errors": []})

        self.archive.write_text("invalid archive")
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertFalse(json.loads(result.stdout)["valid"])

    def test_archive_import_rejects_bad_members_atomically(self):
        for name, payload in (
            ("nested/data.json", self.links.export_json()),
            ("other.zip", self.links.export_json()),
            ("invalid.json", "{"),
            ("invalid.json", '{"graph":{"nodes":[],"edges":[{}]}}'),
        ):
            with self.subTest(name=name, payload=payload):
                with ZipFile(self.archive, "w") as archive:
                    archive.writestr("valid.json", self.graph.export_json())
                    archive.writestr(name, payload)
                with self.assertRaises(ValueError):
                    OpenGraph.load_zip(self.archive)
                loaded = OpenGraph("Previous")
                self.assertFalse(loaded.import_from_file(self.archive))
                self.assertEqual(loaded.source_kind, "Previous")
                self.assertEqual(len(loaded), 0)
