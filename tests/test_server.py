import asyncio

import pytest
from fastmcp import Client
from mcp.types import TextContent, Tool

from fhir_mcp import server
from fhir_mcp.parser import (
    DEFAULT_SEARCH_LIMIT,
    KEY_DEFINITION,
    KEY_ELEMENT,
    KEY_ENTRY,
    KEY_KIND,
    KEY_NAME,
    KEY_PATH as KEY_ELEMENT_PATH,
    KEY_RESOURCE,
    KEY_RESOURCE_TYPE as KEY_STRUCTURE_RESOURCE_TYPE,
    KEY_SHORT,
    KEY_SNAPSHOT,
    KIND_RESOURCE,
    RESOURCE_TYPE_STRUCTURE_DEFINITION,
    FHIRIndex,
)

TOOL_RESOURCE = "get_resource_definition"
TOOL_BACKBONE = "get_backbone_element"
TOOL_SEARCH = "search_fhir_elements"

KEY_RESOURCE_TYPE = "resource_type"
KEY_PATH = "path"
KEY_KEYWORD = "keyword"
KEY_OFFSET = "offset"
KEY_LIMIT = "limit"

FHIR_PATIENT = "Patient"
FHIR_PATIENT_NAME = "Patient.name"
FHIR_PATIENT_CONTACT = "Patient.contact"
FHIR_PATIENT_MULTIPLE_BIRTH = "Patient.multipleBirth[x]"
FHIR_QUESTIONNAIRE = "Questionnaire"
FHIR_QUESTIONNAIRE_ITEM = "Questionnaire.item"
FHIR_QUESTIONNAIRE_NESTED_ITEM = "Questionnaire.item.item"
TYPE_HUMAN_NAME = "HumanName"


@pytest.fixture
def client(fhir_index: FHIRIndex, monkeypatch: pytest.MonkeyPatch) -> Client:
    monkeypatch.setattr(server, "load_index", lambda: fhir_index)
    return Client(server.mcp)


def test_list_tools(client: Client) -> None:
    async def list_tools() -> list[Tool]:
        async with client:
            return await client.list_tools()

    tools = asyncio.run(list_tools())
    assert {tool.name: tool.title for tool in tools} == {
        TOOL_RESOURCE: "Get FHIR Resource Definition",
        TOOL_BACKBONE: "Expand FHIR Backbone Element",
        TOOL_SEARCH: "Search FHIR Elements",
    }
    parameters = {
        TOOL_RESOURCE: {KEY_RESOURCE_TYPE},
        TOOL_BACKBONE: {KEY_RESOURCE_TYPE, KEY_PATH},
        TOOL_SEARCH: {KEY_KEYWORD, KEY_RESOURCE_TYPE, KEY_OFFSET, KEY_LIMIT},
    }
    for tool in tools:
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.idempotent_hint is True
        assert tool.annotations.open_world_hint is False
        assert tool.output_schema is None
        properties = tool.input_schema["properties"]
        assert set(properties) == parameters[tool.name]
        assert all(schema["description"] for schema in properties.values())


def test_server_instructions(client: Client) -> None:
    async def check_instructions() -> None:
        async with client:
            assert client.server_info is not None
            assert client.server_info.version == server.SERVER_VERSION
            instructions = client.instructions
            assert instructions is not None
            assert "FHIR R5 (5.0.0)" in instructions
            assert "omit infrastructure elements" in instructions
            assert instructions.index(TOOL_RESOURCE) < instructions.index(TOOL_BACKBONE)
            assert instructions.index(TOOL_BACKBONE) < instructions.index(TOOL_SEARCH)

    asyncio.run(check_instructions())


@pytest.mark.parametrize(
    ("tool", "arguments", "expected_text"),
    [
        (TOOL_RESOURCE, {KEY_RESOURCE_TYPE: FHIR_PATIENT}, (FHIR_PATIENT, TYPE_HUMAN_NAME)),
        (
            TOOL_BACKBONE,
            {KEY_RESOURCE_TYPE: FHIR_PATIENT, KEY_PATH: FHIR_PATIENT_CONTACT},
            (FHIR_PATIENT_CONTACT, TYPE_HUMAN_NAME),
        ),
        (TOOL_SEARCH, {KEY_KEYWORD: "multiple birth"}, (FHIR_PATIENT_MULTIPLE_BIRTH,)),
        (
            TOOL_SEARCH,
            {KEY_KEYWORD: "zzyyxx-no-fhir-match"},
            ("No elements matched",),
        ),
        (
            TOOL_BACKBONE,
            {KEY_RESOURCE_TYPE: FHIR_QUESTIONNAIRE, KEY_PATH: FHIR_QUESTIONNAIRE_ITEM},
            ("item (0..*) : see Questionnaire.item", "use get_backbone_element to expand"),
        ),
        (
            TOOL_BACKBONE,
            {KEY_RESOURCE_TYPE: FHIR_QUESTIONNAIRE, KEY_PATH: FHIR_QUESTIONNAIRE_NESTED_ITEM},
            (FHIR_QUESTIONNAIRE_NESTED_ITEM, "linkId (1..1) : string"),
        ),
    ],
)
def test_call_tool(
    client: Client, tool: str, arguments: dict[str, str], expected_text: tuple[str, ...]
) -> None:
    async def call_tool() -> str:
        async with client:
            result = await client.call_tool_mcp(tool, arguments)
            assert result.is_error is False
            assert result.structured_content is None
            assert len(result.content) == 1
            content = result.content[0]
            assert isinstance(content, TextContent)
            return content.text

    response = asyncio.run(call_tool())

    for expected in expected_text:
        assert expected in response


@pytest.mark.parametrize(
    ("tool", "arguments", "expected_text"),
    [
        (
            TOOL_RESOURCE,
            {KEY_RESOURCE_TYPE: "Patinet"},
            "Unknown resource type 'Patinet'. Did you mean: Patient",
        ),
        (
            TOOL_BACKBONE,
            {KEY_RESOURCE_TYPE: "Patinet", KEY_PATH: FHIR_PATIENT_CONTACT},
            "Did you mean: Patient",
        ),
        (
            TOOL_BACKBONE,
            {KEY_RESOURCE_TYPE: FHIR_PATIENT, KEY_PATH: "Patient.nonexistent"},
            "Path 'Patient.nonexistent' not found in Patient",
        ),
        (
            TOOL_BACKBONE,
            {KEY_RESOURCE_TYPE: FHIR_PATIENT, KEY_PATH: FHIR_PATIENT_NAME},
            "Path 'Patient.name' is not a BackboneElement",
        ),
        (TOOL_SEARCH, {KEY_KEYWORD: ""}, "Search keyword must not be blank"),
        (TOOL_SEARCH, {KEY_KEYWORD: " \t\n"}, "Search keyword must not be blank"),
        (
            TOOL_SEARCH,
            {KEY_KEYWORD: "name", KEY_RESOURCE_TYPE: "Patinet"},
            "Unknown resource type 'Patinet'. Did you mean: Patient",
        ),
        (
            TOOL_SEARCH,
            {KEY_KEYWORD: "name", KEY_LIMIT: 0},
            "Input should be greater than or equal to 1",
        ),
        (
            TOOL_SEARCH,
            {KEY_KEYWORD: "name", KEY_LIMIT: 101},
            "Input should be less than or equal to 100",
        ),
        (
            TOOL_SEARCH,
            {KEY_KEYWORD: "name", KEY_OFFSET: -1},
            "Input should be greater than or equal to 0",
        ),
    ],
)
def test_tool_error(
    client: Client, tool: str, arguments: dict[str, str | int], expected_text: str
) -> None:
    async def call_tool() -> None:
        async with client:
            result = await client.call_tool_mcp(tool, arguments)
            assert result.is_error is True
            assert len(result.content) == 1
            content = result.content[0]
            assert isinstance(content, TextContent)
            assert expected_text in content.text
            assert "Available resources" not in content.text

    asyncio.run(call_tool())


@pytest.fixture
def search_client(monkeypatch: pytest.MonkeyPatch) -> Client:
    resources = {
        FHIR_PATIENT: [
            {KEY_ELEMENT_PATH: "Patient.first", KEY_DEFINITION: "needle"},
            {KEY_ELEMENT_PATH: "Patient.second", KEY_SHORT: "needle"},
            {KEY_ELEMENT_PATH: "Patient.needleZ", KEY_DEFINITION: "needle"},
            {KEY_ELEMENT_PATH: "Patient.needleA"},
            {KEY_ELEMENT_PATH: "Patient.id", KEY_SHORT: "pageMatch"},
            {KEY_ELEMENT_PATH: "Patient.pageMatch0.extension"},
            *[
                {KEY_ELEMENT_PATH: f"Patient.pageMatch{i}"}
                for i in range(DEFAULT_SEARCH_LIMIT)
            ],
        ],
        "Observation": [{KEY_ELEMENT_PATH: "Observation.pageMatch"}],
    }
    index = FHIRIndex(
        {
            KEY_ENTRY: [
                {
                    KEY_RESOURCE: {
                        KEY_STRUCTURE_RESOURCE_TYPE: RESOURCE_TYPE_STRUCTURE_DEFINITION,
                        KEY_KIND: KIND_RESOURCE,
                        KEY_NAME: name,
                        KEY_SNAPSHOT: {KEY_ELEMENT: elements},
                    }
                }
                for name, elements in resources.items()
            ]
        }
    )
    monkeypatch.setattr(server, "load_index", lambda: index)
    return Client(server.mcp)


@pytest.mark.parametrize(
    ("arguments", "expected_paths", "next_offset"),
    [
        (
            {KEY_KEYWORD: "pageMatch", KEY_RESOURCE_TYPE: "patient"},
            [f"Patient.pageMatch{i}" for i in range(DEFAULT_SEARCH_LIMIT)],
            None,
        ),
        (
            {KEY_KEYWORD: "pageMatch"},
            [f"Patient.pageMatch{i}" for i in range(DEFAULT_SEARCH_LIMIT)],
            DEFAULT_SEARCH_LIMIT,
        ),
        (
            {KEY_KEYWORD: "pageMatch", KEY_LIMIT: 100},
            [f"Patient.pageMatch{i}" for i in range(DEFAULT_SEARCH_LIMIT)]
            + ["Observation.pageMatch"],
            None,
        ),
        (
            {KEY_KEYWORD: "needle"},
            ["Patient.needleZ", "Patient.needleA", "Patient.second", "Patient.first"],
            None,
        ),
        (
            {KEY_KEYWORD: "needle", KEY_LIMIT: 1},
            ["Patient.needleZ"],
            1,
        ),
        (
            {KEY_KEYWORD: "needle", KEY_OFFSET: 1, KEY_LIMIT: 2},
            ["Patient.needleA", "Patient.second"],
            3,
        ),
        (
            {KEY_KEYWORD: "needle", KEY_OFFSET: 3, KEY_LIMIT: 2},
            ["Patient.first"],
            None,
        ),
    ],
)
def test_search_results(
    search_client: Client,
    arguments: dict[str, str | int],
    expected_paths: list[str],
    next_offset: int | None,
) -> None:
    async def search() -> str:
        async with search_client:
            result = await search_client.call_tool(TOOL_SEARCH, arguments)
            assert len(result.content) == 1
            content = result.content[0]
            assert isinstance(content, TextContent)
            return content.text

    response = asyncio.run(search())
    paths = [
        line.split()[0]
        for line in response.splitlines()
        if line.startswith(("  Patient.", "  Observation."))
    ]
    assert paths == expected_paths
    if next_offset is None:
        assert "More matches available" not in response
    else:
        assert f"Repeat the search with offset={next_offset}." in response
