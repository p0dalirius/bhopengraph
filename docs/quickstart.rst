Quickstart
==========

This guide will help you get started with bhopengraph quickly. We'll create a simple graph with a few nodes and edges to demonstrate the basic functionality.

Basic Example
------------

Here's a minimal example that creates a simple graph with two nodes and one edge:

.. code-block:: python

   from bhopengraph.OpenGraph import OpenGraph
   from bhopengraph.Node import Node
   from bhopengraph.Edge import Edge
   from bhopengraph.Properties import Properties

   # Create an OpenGraph instance
   graph = OpenGraph(source_kind="Base")

   # Create nodes
   bob_node = Node(
       id="123",
       kinds=["Person", "Base"],
       properties=Properties(
           displayname="bob",
           property="a",
           name="BOB"
       )
   )

   alice_node = Node(
       id="234",
       kinds=["Person", "Base"],
       properties=Properties(
           displayname="alice",
           property="b",
           name="ALICE"
       )
   )

   # Add nodes to graph
   graph.add_node(bob_node)
   graph.add_node(alice_node)

   # Create edge: Bob knows Alice
   knows_edge = Edge(
       start_node=bob_node.id,
       end_node=alice_node.id,
       kind="Knows"
   )

   # Add edge to graph
   graph.add_edge(knows_edge)

   # Export to file
   graph.export_to_file("minimal_example.json")

This creates a JSON file that follows the BloodHound OpenGraph schema.

Key Concepts
-----------

**OpenGraph**: The main container that holds all nodes and edges.

**Node**: Represents an entity in your graph (like a person, computer, or group).

**Edge**: Represents a relationship between two nodes.

**Properties**: Contains metadata about nodes or edges.

Working with Nodes
-----------------

Nodes can have multiple types (kinds) and various properties:

.. code-block:: python

   # Create a computer node
   computer_node = Node(
       id="COMP001",
       kinds=["Computer", "Base"],
       properties=Properties(
           displayname="DESKTOP-COMP001",
           name="DESKTOP-COMP001",
           operatingsystem="Windows 10",
           primarygroup="DOMAIN COMPUTERS"
       )
   )

Working with Edges
-----------------

Edges define relationships between nodes:

.. code-block:: python

   # Create an "AdminTo" relationship
   admin_edge = Edge(
       start_node="USER001",
       end_node="COMP001",
       kind="AdminTo"
   )

   # Create a "MemberOf" relationship
   member_edge = Edge(
       start_node="USER001",
       end_node="ADMINS",
       kind="MemberOf"
   )

Exporting Your Graph
-------------------

You can write the graph to a JSON file or get the JSON string directly:

.. code-block:: python

   # Export as JSON (default)
   graph.export_to_file("my_graph.json")

   # Export with custom formatting
   graph.export_to_file("my_graph.json", indent=2)

   # Get the JSON string directly
   json_string = graph.export_json()

ZIP Data Archives
-----------------

Export a single payload by passing a ``.zip`` path to
``graph.export_to_file()``. To package several graphs, pass a mapping from
flat JSON filenames to graphs.

.. code-block:: python

   OpenGraph.export_zip("graphs.zip", {"inventory.json": graph})
   graphs = OpenGraph.load_zip("graphs.zip")
   inventory = graphs["inventory.json"]

``load_zip()`` preserves each member's source metadata and records.
``import_from_file()`` can also load a ZIP into one graph when its members
share a source kind and have distinct records.

Next Steps
----------

* Check out the :doc:`examples/index` for more complex examples
* Read the :doc:`api/index` for detailed API documentation

The examples in the :doc:`examples/index` section provide more detailed scenarios and use cases.
