# fhir-docs-mcp

An MCP server for looking up **FHIR R5 (5.0.0)** resource definitions. It bundles the official HL7 StructureDefinition data for all 162 R5 resources and serves it locally.

## Tools

| Tool | Parameters | What it does |
|------|------------|--------------|
| `get_resource_definition` | `resource_type` | Lists a resource's top-level elements, with cardinalities, types, and value set bindings where present. |
| `get_backbone_element` | `resource_type`, `path` (full dotted path) | Lists child elements of a BackboneElement or expands a `contentReference` such as `Questionnaire.item.item`. |
| `search_fhir_elements` | `keyword` (non-blank), optional `resource_type`, `offset` (default 0), `limit` (default 30, range 1–100) | Searches all resources or a single resource, ranking path matches first, then short descriptions, then definitions. Use `offset` to skip ranked matches. |

The tools omit infrastructure elements and advertise MCP read-only, idempotent, and closed-world annotations. Invalid inputs are returned as MCP tool errors. Unknown resource types include did-you-mean suggestions when close matches exist.

### Example output

**`get_resource_definition("Patient")`**

```text
============================================================
  Patient
============================================================

Information about an individual or animal receiving health care services

----------------------------------------
  Elements
----------------------------------------

  identifier (0..*) : Identifier
      An identifier for this patient

  active (0..1) : boolean
      Whether this patient's record is in active use

  name (0..*) : HumanName
      A name associated with the patient

  telecom (0..*) : ContactPoint
      A contact detail for the individual

  gender (0..1) : code
      male | female | other | unknown
      binding: required (http://hl7.org/fhir/ValueSet/administrative-gender|5.0.0)

…
```

**`get_backbone_element("Patient", "Patient.contact")`**

```text
============================================================
  Patient  —  Patient.contact
============================================================

A contact party (e.g. guardian, partner, friend) for the patient

----------------------------------------
  Child elements
----------------------------------------

  relationship (0..*) : CodeableConcept
      The kind of relationship
      binding: extensible (http://hl7.org/fhir/ValueSet/patient-contactrelationship)

  name (0..1) : HumanName
      A name associated with the contact person

  telecom (0..*) : ContactPoint
      A contact detail for the person

  address (0..1) : Address
      Address for the contact person

  gender (0..1) : code
      male | female | other | unknown
      binding: required (http://hl7.org/fhir/ValueSet/administrative-gender|5.0.0)

  organization (0..1) : Reference(Organization)
      Organization that is associated with the contact

  period (0..1) : Period
      The period during which this contact person or organization is valid to be contacted relating to this patient
```

**`search_fhir_elements("contact", resource_type="Patient", limit=2)`**

```text
Search results for 'contact' (2 matches):

  Patient.contact (0..*) : BackboneElement
      A contact party (e.g. guardian, partner, friend) for the patient

  Patient.contact.relationship (0..*) : CodeableConcept
      The kind of relationship


(More matches available. Repeat the search with offset=2.)
```

## Setup

Requires Python 3.11+. The install includes the FHIR definitions bundle. Set `FHIR_MCP_DEFINITIONS_PATH` to the path of a local `profiles-resources.json` to override it.

For a Git-based install, have Git LFS installed. Run with `uvx`, or install with pip and run `fhir-mcp`.

```bash
uvx --lfs --from git+https://github.com/ExpatCare/fhir-docs-mcp.git fhir-mcp
```

```bash
git lfs install
python -m pip install git+https://github.com/ExpatCare/fhir-docs-mcp.git
fhir-mcp
```

### Add to Claude Code

```bash
claude mcp add fhir-r5 -- uvx --lfs --from git+https://github.com/ExpatCare/fhir-docs-mcp.git fhir-mcp
```

### Add to Claude Desktop

Add this to your Claude Desktop config (`~/Library/Application Support/Claude/claude_desktop_config.json` on macOS):

```json
{
  "mcpServers": {
    "fhir-r5": {
      "command": "uvx",
      "args": ["--lfs", "--from", "git+https://github.com/ExpatCare/fhir-docs-mcp.git", "fhir-mcp"]
    }
  }
}
```

### Development

Clone the repository with Git LFS installed, then fetch the bundle, install dependencies with [uv](https://docs.astral.sh/uv/), and run the tests:

```bash
git clone https://github.com/ExpatCare/fhir-docs-mcp.git
cd fhir-docs-mcp
git lfs pull
uv sync
uv run pytest
```

Run the MCP Inspector to test the tools interactively:

```bash
uv run fastmcp dev inspector src/fhir_mcp/server.py:mcp
```

## License

MIT
