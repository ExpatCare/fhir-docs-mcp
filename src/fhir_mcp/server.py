"""FHIR R5 MCP server — exposes StructureDefinition look-up tools."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from difflib import get_close_matches
from importlib.metadata import version
from typing import Annotated

from fastmcp import Context, FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field

from fhir_mcp.parser import (
    DEFAULT_SEARCH_LIMIT,
    BackbonePathError,
    ElementInfo,
    FHIRIndex,
    UnknownResourceError,
    load_index,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
SERVER_NAME = "fhir-r5"
SERVER_VERSION = version("fhir-docs-mcp")
SERVER_INSTRUCTIONS = (
    "This server contains FHIR R5 (5.0.0) definitions only. "
    "Start with get_resource_definition to list a resource's top-level elements, "
    "then use get_backbone_element for nested BackboneElements and content references. "
    "Use search_fhir_elements to discover elements by keyword. "
    "Resource and BackboneElement listings omit infrastructure elements."
)
CTX_KEY_INDEX = "fhir_index"

TOOL_ANNOTATIONS = {
    "readOnlyHint": True,
    "idempotentHint": True,
    "openWorldHint": False,
}
TOOL_TITLE_RESOURCE = "Get FHIR Resource Definition"
TOOL_TITLE_BACKBONE = "Expand FHIR Backbone Element"
TOOL_TITLE_SEARCH = "Search FHIR Elements"
TOOL_DESC_RESOURCE = (
    "Return the top-level element list for a FHIR R5 resource type "
    "(e.g. 'Patient', 'Observation'). BackboneElement fields can be "
    "expanded with get_backbone_element."
)
TOOL_DESC_BACKBONE = (
    "Expand a BackboneElement or content reference within a FHIR R5 resource. "
    "Provide the resource type and the full dotted path "
    "(e.g. resource_type='Patient', path='Patient.contact')."
)
TOOL_DESC_SEARCH = (
    "Search FHIR R5 resource elements by keyword in their name or dotted path, "
    "short description, or definition, ranked in that order. "
    "Use resource_type to restrict the search and offset and limit to page through matches."
)
PARAM_DESC_RESOURCE_TYPE = "FHIR R5 resource type, such as Patient or Observation."
PARAM_DESC_PATH = "Full dotted element path, such as Patient.contact."
PARAM_DESC_KEYWORD = "Non-blank keyword to match in element paths, descriptions, or definitions."
PARAM_DESC_SEARCH_RESOURCE = "Restrict results to this FHIR R5 resource type, such as Patient."
PARAM_DESC_SEARCH_OFFSET = "Number of ranked matches to skip."
PARAM_DESC_SEARCH_LIMIT = "Maximum number of matches to return for this page."
MAX_SEARCH_LIMIT = 100

BACKBONE_HINT = "  \u2192 use get_backbone_element to expand"
SEARCH_NO_MATCHES = "No elements matched '{keyword}'."
SEARCH_HEADER = "Search results for '{keyword}' ({count} matches):"
SEARCH_ELEMENT_LINE = "  {path} ({min}..{max}) : {type_display}"
SEARCH_SHORT_LINE = "\n      {short}"
TRUNCATION_NOTE = "\n(More matches available. Repeat the search with offset={next_offset}.)"
UNKNOWN_RESOURCE = "Unknown resource type '{resource_type}'."
RESOURCE_SUGGESTIONS = " Did you mean: {names}?"
BLANK_KEYWORD = "Search keyword must not be blank."

HEADER_SEP = "=" * 60
SECTION_SEP = "-" * 40


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def _format_element_line(el: ElementInfo) -> str:
    """Format a single element as a compact text line."""
    leaf = el.path.rsplit(".", maxsplit=1)[-1]
    cardinality = f"{el.min}..{el.max}"
    line = f"  {leaf} ({cardinality}) : {el.type_display}"
    if el.short:
        line += f"\n      {el.short}"
    if el.binding_strength:
        line += f"\n      binding: {el.binding_strength}"
        if el.binding_value_set:
            line += f" ({el.binding_value_set})"
    if el.is_backbone:
        line += f"\n     {BACKBONE_HINT}"
    return line


def _format_resource_summary(
    name: str, description: str, elements: list[ElementInfo]
) -> str:
    """Format full resource summary as text."""
    lines = [
        HEADER_SEP,
        f"  {name}",
        HEADER_SEP,
        "",
        description,
        "",
        SECTION_SEP,
        "  Elements",
        SECTION_SEP,
        "",
    ]
    for el in elements:
        lines.append(_format_element_line(el))
        lines.append("")
    return "\n".join(lines)


def _format_backbone_summary(
    resource_type: str,
    path: str,
    parent_short: str,
    children: list[ElementInfo],
) -> str:
    """Format backbone element children as text."""
    lines = [
        HEADER_SEP,
        f"  {resource_type}  \u2014  {path}",
        HEADER_SEP,
        "",
        parent_short,
        "",
        SECTION_SEP,
        "  Child elements",
        SECTION_SEP,
        "",
    ]
    for el in children:
        lines.append(_format_element_line(el))
        lines.append("")
    return "\n".join(lines)


def _format_search_results(
    keyword: str, results: list[ElementInfo], next_offset: int | None
) -> str:
    """Format search results as text."""
    if not results:
        return SEARCH_NO_MATCHES.format(keyword=keyword)

    lines = [SEARCH_HEADER.format(keyword=keyword, count=len(results)), ""]
    for el in results:
        line = SEARCH_ELEMENT_LINE.format(
            path=el.path, min=el.min, max=el.max, type_display=el.type_display
        )
        if el.short:
            line += SEARCH_SHORT_LINE.format(short=el.short)
        lines.append(line)
        lines.append("")

    if next_offset is not None:
        lines.append(TRUNCATION_NOTE.format(next_offset=next_offset))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Lifespan — load FHIR data once at startup
# ---------------------------------------------------------------------------

@asynccontextmanager
async def fhir_lifespan(server: FastMCP) -> AsyncIterator[dict]:
    index = load_index()
    yield {CTX_KEY_INDEX: index}


# ---------------------------------------------------------------------------
# MCP server instance
# ---------------------------------------------------------------------------
mcp = FastMCP(
    SERVER_NAME,
    version=SERVER_VERSION,
    instructions=SERVER_INSTRUCTIONS,
    lifespan=fhir_lifespan,
)


def _get_index(ctx: Context) -> FHIRIndex:
    return ctx.lifespan_context[CTX_KEY_INDEX]


def _unknown_resource_error(index: FHIRIndex, resource_type: str) -> ToolError:
    names_by_lowercase = {name.lower(): name for name in index.list_resources()}
    matches = get_close_matches(resource_type.lower(), names_by_lowercase, n=3)
    message = UNKNOWN_RESOURCE.format(resource_type=resource_type)
    if matches:
        names = ", ".join(names_by_lowercase[match] for match in matches)
        message += RESOURCE_SUGGESTIONS.format(names=names)
    return ToolError(message)


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------

@mcp.tool(
    title=TOOL_TITLE_RESOURCE,
    description=TOOL_DESC_RESOURCE,
    annotations=TOOL_ANNOTATIONS,
    output_schema=None,
)
def get_resource_definition(
    resource_type: Annotated[str, Field(description=PARAM_DESC_RESOURCE_TYPE)],
    ctx: Context,
) -> str:
    """Return the top-level structure of a FHIR R5 resource."""
    index = _get_index(ctx)
    try:
        name, description, elements = index.get_resource_summary(resource_type)
    except UnknownResourceError:
        raise _unknown_resource_error(index, resource_type) from None
    return _format_resource_summary(name, description, elements)


@mcp.tool(
    title=TOOL_TITLE_BACKBONE,
    description=TOOL_DESC_BACKBONE,
    annotations=TOOL_ANNOTATIONS,
    output_schema=None,
)
def get_backbone_element(
    resource_type: Annotated[str, Field(description=PARAM_DESC_RESOURCE_TYPE)],
    path: Annotated[str, Field(description=PARAM_DESC_PATH)],
    ctx: Context,
) -> str:
    """Expand a BackboneElement to show its child elements."""
    index = _get_index(ctx)
    try:
        parent_short, children = index.get_backbone_children(resource_type, path)
    except UnknownResourceError:
        raise _unknown_resource_error(index, resource_type) from None
    except BackbonePathError as exc:
        raise ToolError(str(exc)) from None
    return _format_backbone_summary(resource_type, path, parent_short, children)


@mcp.tool(
    title=TOOL_TITLE_SEARCH,
    description=TOOL_DESC_SEARCH,
    annotations=TOOL_ANNOTATIONS,
    output_schema=None,
)
def search_fhir_elements(
    keyword: Annotated[str, Field(description=PARAM_DESC_KEYWORD)],
    ctx: Context,
    resource_type: Annotated[str | None, Field(description=PARAM_DESC_SEARCH_RESOURCE)] = None,
    offset: Annotated[int, Field(ge=0, description=PARAM_DESC_SEARCH_OFFSET)] = 0,
    limit: Annotated[
        int, Field(ge=1, le=MAX_SEARCH_LIMIT, description=PARAM_DESC_SEARCH_LIMIT)
    ] = DEFAULT_SEARCH_LIMIT,
) -> str:
    """Search for FHIR elements by keyword."""
    if not keyword.strip():
        raise ToolError(BLANK_KEYWORD)
    index = _get_index(ctx)
    try:
        results = index.search_elements(
            keyword, limit=limit + 1, resource_type=resource_type, offset=offset
        )
    except UnknownResourceError as exc:
        raise _unknown_resource_error(index, exc.args[0]) from None
    next_offset = offset + limit if len(results) > limit else None
    return _format_search_results(keyword, results[:limit], next_offset)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    mcp.run(transport="stdio")
