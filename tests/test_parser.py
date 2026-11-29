import json
from pathlib import Path

import pytest

from fhir_mcp.parser import DEFINITIONS_PATH_ENV, KEY_ENTRY, FHIRIndex, load_index

FHIR_PATIENT = "Patient"
FHIR_PATIENT_NAME = "Patient.name"
FHIR_PATIENT_CONTACT = "Patient.contact"
FHIR_PATIENT_CONTACT_NAME = "Patient.contact.name"
FHIR_PATIENT_CONTACT_RELATIONSHIP = "Patient.contact.relationship"
FHIR_PATIENT_MULTIPLE_BIRTH = "Patient.multipleBirth[x]"
FHIR_QUESTIONNAIRE = "Questionnaire"
FHIR_QUESTIONNAIRE_ITEM = "Questionnaire.item"
FHIR_QUESTIONNAIRE_NESTED_ITEM = "Questionnaire.item.item"
TYPE_HUMAN_NAME = "HumanName"


def test_load_index(fhir_index: FHIRIndex) -> None:
    resources = fhir_index.list_resources()

    assert FHIR_PATIENT in resources
    assert resources == sorted(resources)


def test_load_index_uses_path_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle_path = tmp_path / "bundle.json"
    bundle_path.write_text(json.dumps({KEY_ENTRY: []}), encoding="utf-8")
    monkeypatch.setenv(DEFINITIONS_PATH_ENV, str(bundle_path))

    assert load_index().list_resources() == []


def test_load_index_reports_missing_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle_path = tmp_path / "missing.json"
    monkeypatch.setenv(DEFINITIONS_PATH_ENV, str(bundle_path))

    with pytest.raises(FileNotFoundError, match="FHIR definitions bundle not found") as error:
        load_index()
    assert str(bundle_path) in str(error.value)
    assert DEFINITIONS_PATH_ENV in str(error.value)


def test_load_index_reports_lfs_pointer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle_path = tmp_path / "bundle.json"
    bundle_path.write_text(
        "version https://git-lfs.github.com/spec/v1\n"
        f"oid sha256:{'0' * 64}\n"
        "size 45770841\n",
        encoding="utf-8",
    )
    monkeypatch.setenv(DEFINITIONS_PATH_ENV, str(bundle_path))

    with pytest.raises(ValueError, match="unhydrated Git LFS pointer"):
        load_index()


def test_get_resource_summary(fhir_index: FHIRIndex) -> None:
    name, description, elements = fhir_index.get_resource_summary(FHIR_PATIENT.lower())
    elements_by_path = {element.path: element for element in elements}

    assert name == FHIR_PATIENT
    assert description
    assert elements_by_path[FHIR_PATIENT_NAME].type_display == TYPE_HUMAN_NAME
    assert elements_by_path[FHIR_PATIENT_CONTACT].is_backbone
    assert all(path.count(".") == 1 for path in elements_by_path)


def test_get_backbone_children(fhir_index: FHIRIndex) -> None:
    description, children = fhir_index.get_backbone_children(FHIR_PATIENT, FHIR_PATIENT_CONTACT)
    children_by_path = {child.path: child for child in children}

    assert description
    assert children_by_path[FHIR_PATIENT_CONTACT_NAME].type_display == TYPE_HUMAN_NAME
    assert FHIR_PATIENT_CONTACT_RELATIONSHIP in children_by_path
    assert all(path.rsplit(".", 1)[0] == FHIR_PATIENT_CONTACT for path in children_by_path)


def test_search_elements(fhir_index: FHIRIndex) -> None:
    results = fhir_index.search_elements("MULTIPLE BIRTH")

    assert any(element.path == FHIR_PATIENT_MULTIPLE_BIRTH for element in results)


@pytest.mark.parametrize("path", [FHIR_QUESTIONNAIRE_NESTED_ITEM, "Questionnaire.item.item.item"])
def test_get_content_reference_children(fhir_index: FHIRIndex, path: str) -> None:
    _, target_children = fhir_index.get_backbone_children(FHIR_QUESTIONNAIRE, FHIR_QUESTIONNAIRE_ITEM)
    description, children = fhir_index.get_backbone_children(FHIR_QUESTIONNAIRE, path)

    assert description
    assert [child.path for child in children] == [
        f"{path}.{child.path.rsplit('.', 1)[-1]}" for child in target_children
    ]
    nested_item = next(child for child in children if child.path == f"{path}.item")
    assert nested_item.is_backbone
    assert nested_item.type_display == f"see {FHIR_QUESTIONNAIRE_ITEM}"
