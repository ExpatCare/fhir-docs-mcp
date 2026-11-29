import pytest

from fhir_mcp.parser import FHIRIndex, load_index


@pytest.fixture(scope="session")
def fhir_index() -> FHIRIndex:
    return load_index()
