import json
import unittest

from bhopengraph import Edge, ExtensionDefinition, Node, OpenGraph, Properties


class TestExtensionDefinition(unittest.TestCase):
    def setUp(self):
        self.data = {
            "schema": {
                "name": "ExampleInventory",
                "display_name": "Example inventory",
                "version": "v1.0.0",
                "namespace": "Example",
            },
            "node_kinds": [
                {"name": "Example_Asset", "display_name": "Asset"},
                {"name": "Example_Region", "display_name": "Region", "color": "#cfc"},
            ],
            "relationship_findings": [],
            "relationship_kinds": [
                {"name": "Example_Contains", "is_traversable": False}
            ],
            "environments": [
                {
                    "environment_kind": "Example_Region",
                    "source_kind": "Example",
                    "principal_kinds": ["Example_Asset"],
                }
            ],
        }
        self.definition = ExtensionDefinition.from_dict(self.data)

    def test_round_trip_definition(self):
        self.assertEqual(self.definition.validate(), (True, []))
        exported = json.loads(self.definition.export_json())
        self.assertEqual(exported, self.data)
        exported["node_kinds"].clear()
        self.assertEqual(self.definition.to_dict(), self.data)

    def test_invalid_definition(self):
        self.definition.node_kinds[0]["name"] = "Generic"
        self.definition.relationship_kinds[0]["name"] = "Example_Region"
        self.definition.environments[0]["principal_kinds"] = ["Example_Missing"]
        valid, errors = self.definition.validate()
        self.assertFalse(valid)
        self.assertTrue(any("suffix" in error for error in errors))
        self.assertTrue(any("already declared" in error for error in errors))
        self.assertTrue(any("principal_kinds" in error for error in errors))
        with self.assertRaises(ValueError):
            self.definition.export_json()

    def test_installation_constraints(self):
        for changes in ([], [{"name": "Example_ ", "display_name": "Invalid"}]):
            with self.subTest(node_kinds=changes):
                self.definition.node_kinds = changes
                self.assertFalse(self.definition.validate()[0])
        self.definition.node_kinds = self.data["node_kinds"]
        self.definition.environments.append(dict(self.definition.environments[0]))
        self.definition.environments[0]["source_kind"] = "Example_Contains"
        valid, errors = self.definition.validate()
        self.assertFalse(valid)
        self.assertTrue(any("already declared" in error for error in errors))
        self.assertTrue(any("source_kind conflicts" in error for error in errors))

    def test_validate_graph_checks_declared_kinds(self):
        graph = OpenGraph()
        graph.add_node(Node("a", ["Example_Asset", "ExtraLabel"]))
        graph.add_edge(Edge("a", "external", "Example_Contains"))
        self.assertEqual(self.definition.validate_graph(graph), (True, []))
        graph.add_node(Node("bad", ["Example_Missing"]))
        graph.add_edge(Edge("a", "external", "Other"))
        valid, errors = self.definition.validate_graph(graph)
        self.assertFalse(valid)
        self.assertTrue(any("Node 'bad'" in error for error in errors))
        self.assertTrue(any("Edge kind 'Other'" in error for error in errors))

    def test_enterprise_environment_links_are_opt_in(self):
        graph = OpenGraph()
        region = Node(
            "region-id",
            ["Example_Region"],
            Properties(environmentid="region-id", collected=False),
        )
        asset = Node("asset-id", ["Example_Asset"])
        graph.add_nodes([region, asset])
        self.assertEqual(self.definition.validate_graph(graph), (True, []))
        valid, errors = self.definition.validate_graph(graph, enterprise=True)
        self.assertFalse(valid)
        self.assertTrue(any("Node 'asset-id'" in error for error in errors))
        asset.set_property("environmentid", "Example_Region")
        self.assertFalse(self.definition.validate_graph(graph, enterprise=True)[0])
        asset.set_property("environmentid", "region-id")
        self.assertEqual(
            self.definition.validate_graph(graph, enterprise=True), (True, [])
        )
