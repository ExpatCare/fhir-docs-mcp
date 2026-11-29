import asyncio

import pytest
from fastmcp import Client

from fhir_mcp import server
from fhir_mcp.parser import FHIRIndex

TOOL_RESOURCE = "get_resource_definition"
TOOL_BACKBONE = "get_backbone_element"
TOOL_SEARCH = "search_fhir_elements"

KEY_RESOURCE_TYPE = "resource_type"
KEY_PATH = "path"
KEY_KEYWORD = "keyword"

FHIR_PATIENT = "Patient"
FHIR_PATIENT_CONTACT = "Patient.contact"
FHIR_PATIENT_MULTIPLE_BIRTH = "Patient.multipleBirth[x]"
TYPE_HUMAN_NAME = "HumanName"


@pytest.fixture
def client(fhir_index: FHIRIndex, monkeypatch: pytest.MonkeyPatch) -> Client:
    monkeypatch.setattr(server, "load_index", lambda: fhir_index)
    return Client(server.mcp)


def test_list_tools(client: Client) -> None:
    async def list_tool_names() -> set[str]:
        async with client:
            return {tool.name for tool in await client.list_tools()}

    assert asyncio.run(list_tool_names()) == {TOOL_RESOURCE, TOOL_BACKBONE, TOOL_SEARCH}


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
    ],
)
def test_call_tool(
    client: Client, tool: str, arguments: dict[str, str], expected_text: tuple[str, ...]
) -> None:
    async def call_tool() -> str:
        async with client:
            result = await client.call_tool(tool, arguments)
            assert isinstance(result.data, str)
            return result.data

    response = asyncio.run(call_tool())

    for expected in expected_text:
        assert expected in response
