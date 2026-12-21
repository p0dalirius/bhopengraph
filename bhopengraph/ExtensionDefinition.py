"""Definitions for structured OpenGraph extensions."""

import json
import re
from copy import deepcopy
from typing import TYPE_CHECKING

from bhopengraph.Edge import RESERVED_KIND_PREFIX, validate_kind

if TYPE_CHECKING:
    from bhopengraph.OpenGraph import OpenGraph

_VERSION_PATTERN = re.compile(
    r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)
_COLOR_PATTERN = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")


def _nonempty_string(value):
    return isinstance(value, str) and bool(value.strip())


class ExtensionDefinition:
    """Author a definition and validate payloads for a structured extension.

    The constructor accepts the definition sections as dictionaries and lists
    with the same keys as the BloodHound JSON format. The definition is exported
    separately from the graph data payload.
    """

    def __init__(
        self,
        schema: dict,
        node_kinds: list[dict],
        relationship_kinds: list[dict],
        environments: list[dict] | None = None,
        *,
        relationship_findings: list[dict] | None = None,
    ):
        self.schema = deepcopy(schema)
        self.node_kinds = deepcopy(node_kinds)
        self.relationship_kinds = deepcopy(relationship_kinds)
        self.environments = deepcopy(environments)
        self.relationship_findings = deepcopy(relationship_findings)

    @classmethod
    def from_dict(cls, data: dict) -> "ExtensionDefinition":
        """Build a definition from its JSON representation."""
        if not isinstance(data, dict):
            raise ValueError("Extension definition must be an object")
        for section in ("environments", "relationship_findings"):
            if section in data and not isinstance(data[section], list):
                raise ValueError(f"{section} must be an array")
        try:
            return cls(**data)
        except TypeError as error:
            raise ValueError(f"Invalid extension definition fields: {error}") from error

    def to_dict(self) -> dict:
        """Return a detached copy of the definition."""
        data = {
            "schema": self.schema,
            "node_kinds": self.node_kinds,
            "relationship_kinds": self.relationship_kinds,
        }
        if self.environments is not None:
            data["environments"] = self.environments
        if self.relationship_findings is not None:
            data["relationship_findings"] = self.relationship_findings
        return deepcopy(data)

    def export_json(self, indent: int | None = None) -> str:
        """Serialize the validated definition for installation in BloodHound."""
        valid, errors = self.validate()
        if not valid:
            raise ValueError("; ".join(errors))
        return json.dumps(self.to_dict(), indent=indent, allow_nan=False)

    def validate(self) -> tuple[bool, list[str]]:
        """Validate definition metadata, kinds, and environment references."""
        if not isinstance(self.schema, dict):
            return False, ["schema must be an object"]

        errors = []
        for field in ("name", "display_name", "version", "namespace"):
            if not _nonempty_string(self.schema.get(field)):
                errors.append(f"schema.{field} must be a non-empty string")

        version = self.schema.get("version")
        if _nonempty_string(version):
            matched = _VERSION_PATTERN.fullmatch(version)
            if not matched or (
                matched[1]
                and any(
                    part.isdecimal() and len(part) > 1 and part.startswith("0")
                    for part in matched[1].split(".")
                )
            ):
                errors.append("schema.version must use the vMAJOR.MINOR.PATCH format")
        namespace = self.schema.get("namespace")
        prefix = f"{namespace}_"
        if prefix.lower().startswith(RESERVED_KIND_PREFIX):
            errors.append("schema.namespace uses the reserved tag prefix")

        names = set()
        node_names = set()
        for section in ("node_kinds", "relationship_kinds"):
            definitions = getattr(self, section)
            if not isinstance(definitions, list):
                errors.append(f"{section} must be an array")
                continue
            if section == "node_kinds" and not definitions:
                errors.append("node_kinds requires at least one node kind")
            for index, definition in enumerate(definitions):
                path = f"{section}[{index}]"
                if not isinstance(definition, dict):
                    errors.append(f"{path} must be an object")
                    continue
                name = definition.get("name")
                if (
                    not _nonempty_string(name)
                    or not name.startswith(prefix)
                    or not name[len(prefix) :].strip()
                ):
                    errors.append(
                        f"{path}.name must start with {prefix!r} and have a suffix"
                    )
                elif name in names:
                    errors.append(f"{path}.name {name!r} is already declared")
                else:
                    names.add(name)
                    if section == "node_kinds":
                        node_names.add(name)

                for field, value_type in (("description", str), ("info", dict)):
                    if field in definition and not isinstance(
                        definition[field], value_type
                    ):
                        errors.append(f"{path}.{field} must be a {value_type.__name__}")

                if section == "node_kinds":
                    if not _nonempty_string(definition.get("display_name")):
                        errors.append(f"{path}.display_name must be a non-empty string")
                    if "is_display_kind" in definition and not isinstance(
                        definition["is_display_kind"], bool
                    ):
                        errors.append(f"{path}.is_display_kind must be a boolean")
                    if "icon" in definition and not isinstance(definition["icon"], str):
                        errors.append(f"{path}.icon must be a string")
                    if "color" in definition:
                        color = definition["color"]
                        if not isinstance(color, str) or not _COLOR_PATTERN.fullmatch(
                            color
                        ):
                            errors.append(
                                f"{path}.color must be a #RGB or #RRGGBB color"
                            )
                else:
                    if isinstance(name, str) and validate_kind(name):
                        errors.append(f"{path}.name is not a valid edge kind")
                    if "is_traversable" in definition and not isinstance(
                        definition["is_traversable"], bool
                    ):
                        errors.append(f"{path}.is_traversable must be a boolean")

        errors.extend(self._validate_environments(node_names, names))
        if self.relationship_findings is not None and (
            not isinstance(self.relationship_findings, list)
            or any(not isinstance(item, dict) for item in self.relationship_findings)
        ):
            errors.append("relationship_findings must be an array of objects")
        return not errors, errors

    def _validate_environments(
        self, node_names: set[str], kind_names: set[str]
    ) -> list[str]:
        if self.environments is None:
            return []
        if not isinstance(self.environments, list):
            return ["environments must be an array"]

        errors = []
        seen = set()
        for index, environment in enumerate(self.environments):
            path = f"environments[{index}]"
            if not isinstance(environment, dict):
                errors.append(f"{path} must be an object")
                continue
            kind = environment.get("environment_kind")
            if not isinstance(kind, str) or kind not in node_names:
                errors.append(f"{path}.environment_kind must name a declared node kind")
            elif kind in seen:
                errors.append(f"{path}.environment_kind {kind!r} is already declared")
            else:
                seen.add(kind)
            source_kind = environment.get("source_kind")
            if not _nonempty_string(source_kind):
                errors.append(f"{path}.source_kind must be a non-empty string")
            elif source_kind in kind_names:
                errors.append(f"{path}.source_kind conflicts with a declared kind")
            principals = environment.get("principal_kinds")
            if not isinstance(principals, list) or any(
                not isinstance(kind, str) or kind not in node_names
                for kind in principals
            ):
                errors.append(
                    f"{path}.principal_kinds must be an array of declared node kinds"
                )
        return errors

    def validate_graph(
        self, graph: "OpenGraph", *, enterprise: bool = False
    ) -> tuple[bool, list[str]]:
        """Check graph records against this structured definition.

        Set enterprise=True to also check environment links for the
        environment and principal kinds declared in the definition.
        """
        valid, errors = self.validate()
        if not valid:
            return False, errors

        valid, errors = graph.validate_graph()
        if not valid:
            return False, errors

        node_names = {definition["name"] for definition in self.node_kinds}
        relationship_names = {
            definition["name"] for definition in self.relationship_kinds
        }
        source_kinds = {entry["source_kind"] for entry in self.environments or []}
        source_kinds.add(graph.source_kind)
        known_node_kinds = node_names | source_kinds
        prefix = f"{self.schema['namespace']}_"
        for node in graph.nodes.values():
            if node_names.isdisjoint(node.kinds):
                errors.append(f"Node {node.id!r} requires a declared extension kind")
            for kind in node.kinds:
                if kind.startswith(prefix) and kind not in known_node_kinds:
                    errors.append(
                        f"Node {node.id!r} uses undeclared extension kind {kind!r}"
                    )
        for edge in graph.edges.values():
            if edge.kind not in relationship_names:
                errors.append(
                    f"Edge kind {edge.kind!r} is not declared by the extension"
                )
            for endpoint in (edge.start, edge.end):
                if (
                    endpoint.kind.startswith(prefix)
                    and endpoint.kind not in known_node_kinds
                ):
                    errors.append(
                        f"Edge endpoint kind {endpoint.kind!r} is not declared"
                    )

        if enterprise:
            errors.extend(self._validate_environment_links(graph))
        return not errors, errors

    def _validate_environment_links(self, graph: "OpenGraph") -> list[str]:
        if not self.environments:
            return ["Enterprise validation requires an environment definition"]

        environment_kinds = {entry["environment_kind"] for entry in self.environments}
        target_kinds = {}
        for entry in self.environments:
            for principal in entry["principal_kinds"]:
                target_kinds.setdefault(principal, set()).add(entry["environment_kind"])

        errors = []
        for node in graph.nodes.values():
            kinds = set(node.kinds)
            allowed_kinds = set()
            for kind in kinds:
                allowed_kinds.update(target_kinds.get(kind, ()))
            if kinds & environment_kinds:
                allowed_kinds.update(environment_kinds)
                collected = node.get_property("collected") if node.properties else None
                if collected is not None and not isinstance(collected, bool):
                    errors.append(
                        f"Environment node {node.id!r} requires boolean collected"
                    )
            if allowed_kinds:
                environment_id = (
                    node.get_property("environmentid") if node.properties else None
                )
                target = (
                    graph.nodes.get(environment_id)
                    if isinstance(environment_id, str)
                    else None
                )
                if target is None or allowed_kinds.isdisjoint(target.kinds):
                    errors.append(
                        f"Node {node.id!r} requires environmentid referencing a declared environment node"
                    )
        return errors
