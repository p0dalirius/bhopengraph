#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# File name          : OpenGraph.py
# Author             : Remi Gascou (@podalirius_)
# Date created       : 12 Aug 2025

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Dict, List, Optional, Set
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile
from zlib import error as DecompressionError

from bhopengraph.Edge import MATCH_BY_ID, Edge
from bhopengraph.Node import Node


def _is_valid_source_kind(value) -> bool:
    return value is None or isinstance(value, str)


def _is_zip_payload_name(name: str) -> bool:
    return (
        isinstance(name, str)
        and name.lower().endswith(".json")
        and len(name) > len(".json")
        and not any(character in name for character in ("/", "\\", "\x00"))
    )


class OpenGraph(object):
    """
    OpenGraph class for managing a graph structure compatible with BloodHound OpenGraph.

    Follows BloodHound OpenGraph schema requirements and best practices.

    Sources:

    - https://bloodhound.specterops.io/opengraph/schema#opengraph

    - https://bloodhound.specterops.io/opengraph/schema#minimal-working-json

    - https://bloodhound.specterops.io/opengraph/best-practices
    """

    def __init__(self, source_kind: str = None):
        """
        Initialize an OpenGraph.

        Args:
          - source_kind (str): Optional payload-wide source kind set in export metadata
        """
        self.nodes: Dict[str, Node] = {}
        self.edges: Dict[str, Edge] = {}

        self.source_kind = source_kind

    # Edges methods

    @staticmethod
    def _edge_key(edge: Edge) -> str:
        """
        Generate a unique key for an edge based on its endpoints and kind.

        The key incorporates each endpoint's match strategy (id, name, or
        property matchers), so edges that differ only in how an endpoint is
        resolved are not collapsed together.

        Args:
          - edge (Edge): Edge to generate key for

        Returns:
          - str: Unique key for the edge
        """
        return edge.get_unique_id()

    def add_edge(self, edge: Edge) -> bool:
        """
        Add an edge to the graph if it doesn't already exist.

        Endpoint nodes can be supplied by another payload or already exist in
        BloodHound.

        Args:
          - edge (Edge): Edge to add

        Returns:
          - bool: True if edge was added, False if it already exists
        """
        edge_key = self._edge_key(edge)
        if edge_key in self.edges:
            return False

        self.edges[edge_key] = edge
        return True

    def add_edges(self, edges: List[Edge]) -> bool:
        """
        Add a list of edges to the graph.

        Returns:
            - bool: True if all edges were added successfully, False if any failed
        """
        success = True
        for edge in edges:
            if not self.add_edge(edge):
                success = False
        return success

    def add_edge_without_validation(self, edge: Edge) -> bool:
        """
        Add an edge to the graph. If an edge with the same key already exists, it will be overwritten.

        Args:
          - edge (Edge): Edge to add

        Returns:
          - bool: True if edge was added, False if edge is invalid
        """
        if not isinstance(edge, Edge):
            return False

        edge_key = self._edge_key(edge)
        self.edges[edge_key] = edge
        return True

    def add_edges_without_validation(self, edges: List[Edge]) -> bool:
        """
        Add a list of edges to the graph without validation.

        Args:
            - edges (List[Edge]): List of edges to add

        Returns:
            - bool: True if edges were added successfully
        """
        if not isinstance(edges, list):
            return False

        for edge in edges:
            self.add_edge_without_validation(edge)
        return True

    def get_edges_by_kind(self, kind: str) -> List[Edge]:
        """
        Get all edges of a specific kind.

        Args:
          - kind (str): Kind/type to filter by

        Returns:
          - List[Edge]: List of edges with the specified kind
        """
        return [edge for edge in self.edges.values() if edge.kind == kind]

    def get_edges_from_node(self, node_id: str) -> List[Edge]:
        """
        Get all edges starting from a specific node.

        Args:
          - node_id (str): ID of the source node

        Returns:
          - List[Edge]: List of edges starting from the specified node
        """
        return [edge for edge in self.edges.values() if edge.start_node == node_id]

    def get_edges_to_node(self, node_id: str) -> List[Edge]:
        """
        Get all edges ending at a specific node.

        Args:
          - node_id (str): ID of the destination node

        Returns:
          - List[Edge]: List of edges ending at the specified node
        """
        return [edge for edge in self.edges.values() if edge.end_node == node_id]

    def get_isolated_edges(self) -> List[Edge]:
        """
        Get all edges that have no start or end node.
        These are edges that are not connected to any other nodes in the graph.

        Returns:
            - List[Edge]: List of edges with no start or end node
        """
        return [
            edge for edge in self.edges.values() if self._edge_has_missing_node(edge)
        ]

    def _edge_has_missing_node(self, edge: Edge) -> bool:
        """
        Report whether an edge references a non-existent local node.

        Only endpoints resolved by node id are checked; name- and
        property-matched endpoints are resolved by BloodHound at ingestion time
        and are not considered missing.

        Args:
          - edge (Edge): Edge to check

        Returns:
          - bool: True if an id-matched endpoint references a missing node
        """
        if edge.start.match_by == MATCH_BY_ID and edge.start.value not in self.nodes:
            return True
        if edge.end.match_by == MATCH_BY_ID and edge.end.value not in self.nodes:
            return True
        return False

    def get_isolated_edges_count(self) -> int:
        """
        Get the total number of Isolated edges in the graph.
        These are edges that are not connected to any other nodes in the graph.

        Returns:
            - int: Number of Isolated edges
        """
        return len(self.get_isolated_edges())

    def get_edge_count(self) -> int:
        """
        Get the total number of edges in the graph.

        Returns:
          - int: Number of edges
        """
        return len(self.edges)

    # Nodes methods

    def add_node(self, node: Node) -> bool:
        """
        Add a node to the graph.

        Args:
          - node (Node): Node to add

        Returns:
          - bool: True if node was added, False if node with same ID already exists
        """
        if node.id in self.nodes:
            return False

        self.nodes[node.id] = node
        return True

    def add_nodes(self, nodes: List[Node]) -> bool:
        """
        Add a list of nodes to the graph.
        """
        for node in nodes:
            self.add_node(node)
        return True

    def add_node_without_validation(self, node: Node) -> bool:
        """
        Add a node to the graph without validation.

        Args:
            - node (Node): Node to add

        Returns:
            - bool: True if node was added, False if node is invalid
        """
        if not isinstance(node, Node):
            return False

        self.nodes[node.id] = node
        return True

    def add_nodes_without_validation(self, nodes: List[Node]) -> bool:
        """
        Add a list of nodes to the graph without validation.

        Args:
            - nodes (List[Node]): List of nodes to add

        Returns:
            - bool: True if nodes were added successfully
        """
        if not isinstance(nodes, list):
            return False

        for node in nodes:
            self.add_node_without_validation(node)
        return True

    def get_node_by_id(self, id: str) -> Optional[Node]:
        """
        Get a node by ID.

        Args:
          - id (str): ID of the node to retrieve

        Returns:
          - Node: The node if found, None otherwise
        """
        return self.nodes.get(id)

    def get_nodes_by_kind(self, kind: str) -> List[Node]:
        """
        Get all nodes of a specific kind.

        Args:
          - kind (str): Kind/type to filter by

        Returns:
          - List[Node]: List of nodes with the specified kind
        """
        return [node for node in self.nodes.values() if node.has_kind(kind)]

    def get_node_count(self) -> int:
        """
        Get the total number of nodes in the graph.

        Returns:
          - int: Number of nodes
        """
        return len(self.nodes.keys())

    def get_isolated_nodes(self) -> List[Node]:
        """
        Get all nodes that have no edges.
                These are nodes that are not connected to any other nodes in the graph.

        Returns:
          - List[Node]: List of nodes with no edges
        """
        return [
            node
            for node in self.nodes.values()
            if not self.get_edges_from_node(node.id)
            and not self.get_edges_to_node(node.id)
        ]

    def get_isolated_nodes_count(self) -> int:
        """
        Get the total number of Isolated nodes in the graph.
        These are nodes that are not connected to any other nodes in the graph.

        Returns:
            - int: Number of Isolated nodes
        """
        return len(self.get_isolated_nodes())

    def remove_node_by_id(self, id: str) -> bool:
        """
        Remove a node and all its associated edges from the graph.

        Args:
          - id (str): ID of the node to remove

        Returns:
          - bool: True if node was removed, False if node doesn't exist
        """
        if id not in self.nodes:
            return False

        # Remove the node
        del self.nodes[id]

        # Remove all edges that reference this node
        edges_to_remove = [
            key
            for key, edge in self.edges.items()
            if edge.start_node == id or edge.end_node == id
        ]
        for key in edges_to_remove:
            del self.edges[key]

        return True

    # Paths methods

    def find_paths(
        self, start_id: str, end_id: str, max_depth: int = 10
    ) -> List[List[str]]:
        """
        Find all paths between two nodes using BFS.

        Args:
          - start_id (str): Starting node ID
          - end_id (str): Target node ID
          - max_depth (int): Maximum path length to search

        Returns:
          - List[List[str]]: List of paths, where each path is a list of node IDs
        """
        if start_id not in self.nodes or end_id not in self.nodes:
            return []

        if start_id == end_id:
            return [[start_id]]

        paths = []
        queue = [(start_id, [start_id])]

        while queue and len(queue[0][1]) <= max_depth:
            current_id, path = queue.pop(0)
            current_depth = len(path)

            # Only explore if we haven't reached max depth
            if current_depth >= max_depth:
                continue

            for edge in self.get_edges_from_node(current_id):
                next_id = edge.end_node
                # Check if next_id is not already in the current path (prevents cycles)
                if next_id not in path:
                    new_path = path + [next_id]
                    if next_id == end_id:
                        paths.append(new_path)
                    else:
                        queue.append((next_id, new_path))

        return paths

    def get_connected_components(self) -> List[Set[str]]:
        """
        Find all connected components in the graph.

        Returns:
          - List[Set[str]]: List of connected component sets
        """
        visited = set()
        components = []

        for node_id in self.nodes:
            if node_id not in visited:
                component = set()
                stack = [node_id]

                while stack:
                    current = stack.pop()
                    if current not in visited:
                        visited.add(current)
                        component.add(current)

                        # Add all adjacent nodes
                        for edge in self.get_edges_from_node(current):
                            if edge.end_node not in visited:
                                stack.append(edge.end_node)
                        for edge in self.get_edges_to_node(current):
                            if edge.start_node not in visited:
                                stack.append(edge.start_node)

                components.append(component)

        return components

    def validate_graph(self) -> tuple[bool, list[str]]:
        """
        Validate the nodes and edges in an OpenGraph payload.

        Validates:
        - All nodes using their individual validate() methods
        - All edges using their individual validate() methods

        Returns:
          - tuple[bool, list[str]]: (is_valid, list_of_errors)
        """
        errors = self._validate_records()
        if not _is_valid_source_kind(self.source_kind):
            errors.append("metadata.source_kind must be a string or null")
        return not errors, errors

    def _validate_records(self) -> list[str]:
        errors = []
        # Validate all nodes
        for node_id, node in self.nodes.items():
            is_node_valid, node_errors = node.validate()
            if not is_node_valid:
                for error in node_errors:
                    errors.append(f"Node '{node_id}': {error}")

        # Validate all edges
        for edge_key, edge in self.edges.items():
            is_edge_valid, edge_errors = edge.validate()
            if not is_edge_valid:
                for error in edge_errors:
                    errors.append(
                        f"Edge {edge_key} ({edge.start_node}->{edge.end_node}): {error}"
                    )

        return errors

    # Export methods

    def export_json(
        self, include_metadata: bool = True, indent: None | int = None
    ) -> str:
        """
        Export the graph to JSON format compatible with BloodHound OpenGraph.

        Args:
          - include_metadata (bool): Whether to include metadata in the export

        Returns:
          - str: JSON string representation of the graph
        """
        graph_data = {
            "graph": {
                "nodes": [node.to_dict() for node in self.nodes.values()],
                "edges": [edge.to_dict() for edge in self.edges.values()],
            }
        }

        if include_metadata:
            if not _is_valid_source_kind(self.source_kind):
                raise ValueError("metadata.source_kind must be a string or null")
            if self.source_kind is not None:
                graph_data["metadata"] = {"source_kind": self.source_kind}

        return json.dumps(graph_data, indent=indent, allow_nan=False)

    def export_to_file(
        self, filename: str, include_metadata: bool = True, indent: None | int = None
    ) -> bool:
        """
        Export the graph to a JSON file or a ZIP with one JSON member.

        Args:
          - filename (str): Name of the file to write
          - include_metadata (bool): Whether to include metadata in the export

        Returns:
          - bool: True if export was successful, False otherwise
        """
        try:
            if os.fsdecode(filename).lower().endswith(".zip"):
                return self.export_zip(
                    filename, {"payload.json": self}, include_metadata, indent
                )
            json_data = self.export_json(include_metadata, indent)
            with open(filename, "w") as f:
                f.write(json_data)
            return True
        except (OSError, TypeError, ValueError):
            return False

    @staticmethod
    def export_zip(
        filename: str,
        payloads: dict[str, "OpenGraph"],
        include_metadata: bool = True,
        indent: int | None = None,
    ) -> bool:
        """Write named OpenGraph payloads to a flat data ZIP archive."""
        if not isinstance(payloads, dict) or not payloads:
            return False
        serialized = {}
        try:
            for name, graph in payloads.items():
                if not _is_zip_payload_name(name) or not isinstance(graph, OpenGraph):
                    return False
                if graph._validate_records():
                    return False
                serialized[name] = graph.export_json(include_metadata, indent)

            destination = Path(os.fsdecode(filename))
            with TemporaryDirectory(dir=destination.parent) as directory:
                staged = Path(directory) / "data.zip"
                with ZipFile(staged, "w", compression=ZIP_DEFLATED) as archive:
                    for name, payload in serialized.items():
                        archive.writestr(name, payload)
                staged.replace(destination)
            return True
        except (OSError, TypeError, ValueError):
            return False

    def export_to_dict(self) -> Dict:
        """
        Export the graph to a dictionary.
        """
        if not _is_valid_source_kind(self.source_kind):
            raise ValueError("metadata.source_kind must be a string or null")

        return {
            "graph": {
                "nodes": [node.to_dict() for node in self.nodes.values()],
                "edges": [edge.to_dict() for edge in self.edges.values()],
            },
            "metadata": {"source_kind": self.source_kind},
        }

    # Import methods

    def import_from_json(self, json_data: str) -> bool:
        """
        Load graph data from a JSON string.
        """
        return self.import_from_dict(json.loads(json_data))

    @classmethod
    def load_zip(cls, filename: str) -> dict[str, "OpenGraph"]:
        """Read a flat data ZIP as individual named graph payloads.

        Invalid archives or members raise ValueError. File errors propagate.
        """
        payloads = {}
        try:
            with ZipFile(os.fsdecode(filename), "r") as archive:
                for member in archive.infolist():
                    name = member.orig_filename
                    if not _is_zip_payload_name(name) or name in payloads:
                        raise ValueError(
                            f"Invalid or duplicate ZIP payload name: {name!r}"
                        )
                    graph = cls()
                    with archive.open(member) as stream:
                        try:
                            data = json.load(stream)
                        except ValueError as error:
                            raise ValueError(
                                f"Invalid JSON ZIP payload: {name!r}"
                            ) from error
                    if (
                        not graph.import_from_dict(data)
                        or not graph.validate_graph()[0]
                    ):
                        raise ValueError(f"Invalid OpenGraph ZIP payload: {name!r}")
                    payloads[name] = graph
        except (BadZipFile, RuntimeError, DecompressionError) as error:
            raise ValueError(f"Could not read OpenGraph data ZIP: {error}") from error
        if not payloads:
            raise ValueError("An OpenGraph data ZIP requires at least one JSON payload")
        return payloads

    def import_from_file(self, filename: str) -> bool:
        """Load a JSON file or merge compatible payloads from a data ZIP.

        A ZIP can merge into one graph when all its members share a source
        kind and have distinct node IDs and edge keys. Use load_zip to read
        archives whose members have independent metadata or overlapping records.
        """
        try:
            if os.fsdecode(filename).lower().endswith(".zip"):
                payloads = self.load_zip(filename)
                sources = {graph.source_kind for graph in payloads.values()}
                if len(sources) != 1:
                    return False
                nodes = {}
                edges = {}
                for graph in payloads.values():
                    if (
                        nodes.keys() & graph.nodes.keys()
                        or edges.keys() & graph.edges.keys()
                    ):
                        return False
                    nodes.update(graph.nodes)
                    edges.update(graph.edges)
                self.nodes.update(nodes)
                self.edges.update(edges)
                self.source_kind = sources.pop()
                return True

            with open(filename, "r", encoding="utf-8") as f:
                data = json.load(f)
            return self.import_from_dict(data)
        except (OSError, ValueError):
            return False

    def import_from_dict(self, data: Dict) -> bool:
        """
        Load a complete payload and merge its records into this graph.

        Both graph arrays are required. If the payload is invalid, the graph
        is left as it was. A successful import replaces the current source
        kind, clearing it when the payload omits it.
        """
        if not isinstance(data, dict):
            return False
        graph_data = data.get("graph")
        if not isinstance(graph_data, dict):
            return False
        node_records = graph_data.get("nodes")
        edge_records = graph_data.get("edges")
        if not isinstance(node_records, list) or not isinstance(edge_records, list):
            return False

        metadata = data.get("metadata", {})
        if not isinstance(metadata, dict) or metadata.keys() - {"source_kind"}:
            return False
        source_kind = metadata.get("source_kind")
        if not _is_valid_source_kind(source_kind):
            return False

        nodes = {}
        for record in node_records:
            node = Node.from_dict(record)
            if node is None:
                return False
            nodes[node.id] = node

        edges = {}
        for record in edge_records:
            edge = Edge.from_dict(record)
            if edge is None:
                return False
            try:
                edge_key = self._edge_key(edge)
            except ValueError:
                return False
            edges[edge_key] = edge

        self.nodes.update(nodes)
        self.edges.update(edges)
        self.source_kind = source_kind
        return True

    # Other methods

    def clear(self) -> None:
        """
        Clear all nodes and edges from the graph.
        """
        self.nodes.clear()
        self.edges.clear()

    def __len__(self) -> int:
        """
        Return the total number of nodes and edges.

        Returns:
            - int: Total number of nodes and edges
        """
        return len(self.nodes) + len(self.edges)

    def __repr__(self) -> str:
        return f"OpenGraph(nodes={len(self.nodes)}, edges={len(self.edges)}, source_kind='{self.source_kind}')"
