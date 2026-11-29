"""FHIR R5 StructureDefinition parser — no MCP dependency."""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

# ---------------------------------------------------------------------------
# JSON field-name constants
# ---------------------------------------------------------------------------
KEY_RESOURCE_TYPE = "resourceType"
KEY_SNAPSHOT = "snapshot"
KEY_ELEMENT = "element"
KEY_PATH = "path"
KEY_ID = "id"
KEY_CONTENT_REFERENCE = "contentReference"
KEY_MIN = "min"
KEY_MAX = "max"
KEY_TYPE = "type"
KEY_CODE = "code"
KEY_SHORT = "short"
KEY_DEFINITION = "definition"
KEY_BINDING = "binding"
KEY_STRENGTH = "strength"
KEY_VALUE_SET = "valueSet"
KEY_TARGET_PROFILE = "targetProfile"
KEY_ENTRY = "entry"
KEY_RESOURCE = "resource"
KEY_NAME = "name"
KEY_KIND = "kind"

# ---------------------------------------------------------------------------
# Type / URL constants
# ---------------------------------------------------------------------------
RESOURCE_TYPE_STRUCTURE_DEFINITION = "StructureDefinition"
KIND_RESOURCE = "resource"
TYPE_BACKBONE_ELEMENT = "BackboneElement"
TYPE_REFERENCE = "Reference"
POLYMORPHIC_MARKER = "[x]"
FHIR_STRUCTURE_URL_PREFIX = "http://hl7.org/fhir/StructureDefinition/"
FHIR_LOCAL_REFERENCE_PREFIX = "#"

# ---------------------------------------------------------------------------
# Filter / default constants
# ---------------------------------------------------------------------------
INFRASTRUCTURE_ELEMENT_NAMES: frozenset[str] = frozenset(
    {
        "id",
        "extension",
        "modifierExtension",
        "meta",
        "implicitRules",
        "language",
        "text",
        "contained",
    }
)

DEFAULT_SEARCH_LIMIT = 30

DEFINITIONS_REL_PATH = Path("definitions/definitions.json/profiles-resources.json")
PACKAGED_DEFINITIONS_PATH = ("data", DEFINITIONS_REL_PATH.name)
DEFINITIONS_PATH_ENV = "FHIR_MCP_DEFINITIONS_PATH"
LFS_POINTER_HEADER = "version https://git-lfs.github.com/spec/v1"


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------
class UnknownResourceError(KeyError):
    """The requested resource type is absent from the index."""


class BackbonePathError(ValueError):
    """The requested path cannot be expanded within the resource."""


@dataclass(frozen=True, slots=True)
class ElementInfo:
    path: str
    min: int
    max: str  # "1" or "*"
    type_display: str  # e.g. "Reference(Organization | Practitioner)"
    short: str
    is_backbone: bool
    is_polymorphic: bool
    binding_strength: str | None  # "required", "extensible", …
    binding_value_set: str | None


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

def _extract_target_names(target_profiles: list[str]) -> list[str]:
    """Strip the FHIR StructureDefinition URL prefix from target profiles."""
    return [
        url.removeprefix(FHIR_STRUCTURE_URL_PREFIX)
        for url in target_profiles
    ]


def _format_type(type_list: list[dict]) -> str:
    """Format a FHIR element *type* array into a human-readable string."""
    if not type_list:
        return ""

    parts: list[str] = []
    for t in type_list:
        code = t.get(KEY_CODE, "")
        if code == TYPE_REFERENCE:
            targets = _extract_target_names(t.get(KEY_TARGET_PROFILE, []))
            if targets:
                parts.append(f"Reference({' | '.join(targets)})")
            else:
                parts.append(TYPE_REFERENCE)
        else:
            parts.append(code)

    return " | ".join(parts)


def _make_element_info(raw: dict, path: str | None = None) -> ElementInfo:
    """Convert a raw FHIR element dict into an `ElementInfo`."""
    if path is None:
        path = raw.get(KEY_PATH, "")
    type_list: list[dict] = raw.get(KEY_TYPE, [])
    binding = raw.get(KEY_BINDING, {})
    reference = raw.get(KEY_CONTENT_REFERENCE)

    is_backbone = bool(reference) or any(
        t.get(KEY_CODE) == TYPE_BACKBONE_ELEMENT for t in type_list
    )
    is_polymorphic = POLYMORPHIC_MARKER in path

    return ElementInfo(
        path=path,
        min=raw.get(KEY_MIN, 0),
        max=raw.get(KEY_MAX, "0"),
        type_display=(
            f"see {reference.removeprefix(FHIR_LOCAL_REFERENCE_PREFIX)}"
            if reference
            else _format_type(type_list)
        ),
        short=raw.get(KEY_SHORT, ""),
        is_backbone=is_backbone,
        is_polymorphic=is_polymorphic,
        binding_strength=binding.get(KEY_STRENGTH),
        binding_value_set=binding.get(KEY_VALUE_SET),
    )


def _get_direct_children(
    elements: list[dict], parent_path: str
) -> list[dict]:
    """Return elements exactly one dot-level deeper than *parent_path*."""
    prefix = parent_path + "."
    depth = prefix.count(".")
    return [
        el
        for el in elements
        if el.get(KEY_PATH, "").startswith(prefix)
        and el[KEY_PATH].count(".") == depth
    ]


def _leaf_name(path: str) -> str:
    """Return the last segment of a dotted path."""
    return path.rsplit(".", maxsplit=1)[-1]


# ---------------------------------------------------------------------------
# FHIRIndex
# ---------------------------------------------------------------------------
class FHIRIndex:
    """In-memory index over FHIR R5 StructureDefinitions."""

    def __init__(self, bundle: dict) -> None:
        self._resources: dict[str, dict] = {}
        self._resource_names: dict[str, str] = {}

        for entry in bundle.get(KEY_ENTRY, []):
            resource = entry.get(KEY_RESOURCE, {})
            if (
                resource.get(KEY_RESOURCE_TYPE) == RESOURCE_TYPE_STRUCTURE_DEFINITION
                and resource.get(KEY_KIND) == KIND_RESOURCE
                and resource.get(KEY_SNAPSHOT)
            ):
                name: str = resource[KEY_NAME]
                key = name.lower()
                self._resources[key] = resource
                self._resource_names[key] = name

    # -- public API --------------------------------------------------------

    def list_resources(self) -> list[str]:
        """Return sorted list of canonical resource names."""
        return sorted(self._resource_names.values())

    def get_resource_summary(
        self, resource_type: str
    ) -> tuple[str, str, list[ElementInfo]]:
        """Return *(canonical_name, root_definition, top_level_elements)*.

        Top-level elements are depth-1 only; infrastructure elements are
        filtered out. Raises ``UnknownResourceError`` if *resource_type* is unknown.
        """
        key = resource_type.lower()
        if key not in self._resources:
            raise UnknownResourceError(resource_type)

        sd = self._resources[key]
        canonical = self._resource_names[key]
        elements = sd[KEY_SNAPSHOT][KEY_ELEMENT]

        root_def = elements[0].get(KEY_SHORT, "") if elements else ""

        children = _get_direct_children(elements, canonical)
        infos = [
            _make_element_info(el)
            for el in children
            if _leaf_name(el[KEY_PATH]) not in INFRASTRUCTURE_ELEMENT_NAMES
        ]
        return canonical, root_def, infos

    def get_backbone_children(
        self, resource_type: str, path: str
    ) -> tuple[str, list[ElementInfo]]:
        """Return *(parent_short_desc, direct_children)* for an expandable element.

        Raises ``UnknownResourceError`` for unknown resources and
        ``BackbonePathError`` for paths that cannot be expanded.
        """
        key = resource_type.lower()
        if key not in self._resources:
            raise UnknownResourceError(resource_type)

        sd = self._resources[key]
        elements = sd[KEY_SNAPSHOT][KEY_ELEMENT]

        # Follow references at each step so paths created by a previous
        # expansion can themselves be expanded.
        by_path = {el[KEY_PATH]: el for el in elements}
        resolved_path = ""
        for segment in path.split("."):
            resolved_path = f"{resolved_path}.{segment}" if resolved_path else segment
            parent = by_path.get(resolved_path)
            if parent is None:
                raise BackbonePathError(f"Path '{path}' not found in {resource_type}")
            if reference := parent.get(KEY_CONTENT_REFERENCE):
                target_id = reference.removeprefix(FHIR_LOCAL_REFERENCE_PREFIX)
                target = next(
                    (el for el in elements if el.get(KEY_ID) == target_id), None
                )
                if target is None:
                    raise BackbonePathError(
                        f"Path '{path}' references missing element '{target_id}'"
                    )
                resolved_path = target[KEY_PATH]

        parent_info = _make_element_info(parent)
        if not parent_info.is_backbone:
            raise BackbonePathError(f"Path '{path}' is not a {TYPE_BACKBONE_ELEMENT}")

        children = _get_direct_children(elements, resolved_path)
        infos = [
            _make_element_info(el, f"{path}.{_leaf_name(el[KEY_PATH])}")
            for el in children
            if _leaf_name(el[KEY_PATH]) not in INFRASTRUCTURE_ELEMENT_NAMES
        ]
        return parent_info.short, infos

    def search_elements(
        self,
        keyword: str,
        limit: int = DEFAULT_SEARCH_LIMIT,
        *,
        resource_type: str | None = None,
        offset: int = 0,
    ) -> list[ElementInfo]:
        """Search by path, short description, and definition, in that order.

        Matches within a tier stay in bundle order. The offset applies to the
        ranked, filtered results. Raises ``UnknownResourceError`` for an unknown
        resource filter.
        """
        resources: Iterable[dict] = self._resources.values()
        if resource_type is not None:
            key = resource_type.lower()
            if key not in self._resources:
                raise UnknownResourceError(resource_type)
            resources = (self._resources[key],)

        kw = keyword.lower()
        path_matches: list[dict] = []
        short_matches: list[dict] = []
        definition_matches: list[dict] = []

        for sd in resources:
            for el in sd[KEY_SNAPSHOT][KEY_ELEMENT]:
                path = el.get(KEY_PATH, "")
                if _leaf_name(path) in INFRASTRUCTURE_ELEMENT_NAMES:
                    continue
                if kw in path.lower():
                    path_matches.append(el)
                elif kw in el.get(KEY_SHORT, "").lower():
                    short_matches.append(el)
                elif kw in el.get(KEY_DEFINITION, "").lower():
                    definition_matches.append(el)

        matches = path_matches + short_matches + definition_matches
        return [_make_element_info(el) for el in matches[offset : offset + limit]]


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def load_index(base_dir: Path | None = None) -> FHIRIndex:
    """Load the FHIR R5 profiles-resources bundle and return a `FHIRIndex`.

    An explicit *base_dir* uses the repository layout. Otherwise, use
    FHIR_MCP_DEFINITIONS_PATH if set, then the packaged bundle or source checkout.
    """
    override = os.environ.get(DEFINITIONS_PATH_ENV)
    if base_dir is not None:
        path = base_dir / DEFINITIONS_REL_PATH
    elif override is not None:
        path = Path(override)
    else:
        path = files(__package__).joinpath(*PACKAGED_DEFINITIONS_PATH)
        if not path.is_file():
            # Editable installs import directly from src/fhir_mcp.
            checkout_path = Path(__file__).resolve().parents[2] / DEFINITIONS_REL_PATH
            if checkout_path.is_file():
                path = checkout_path

    try:
        with path.open(encoding="utf-8") as bundle_file:
            if bundle_file.read(len(LFS_POINTER_HEADER)) == LFS_POINTER_HEADER:
                raise ValueError(
                    f"FHIR definitions bundle at {path} is an unhydrated Git LFS "
                    f"pointer. Run 'git lfs pull' in the checkout or set "
                    f"{DEFINITIONS_PATH_ENV} to a hydrated bundle."
                )
            bundle_file.seek(0)
            return FHIRIndex(json.load(bundle_file))
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            f"FHIR definitions bundle not found at {path}. "
            f"Set {DEFINITIONS_PATH_ENV} to an existing bundle file."
        ) from exc
