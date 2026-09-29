"""Assemble a per-patient FHIR transaction Bundle (Patient + Encounters).

One Bundle carries a patient and all their encounters. Encounters reference the
Patient through an internal `urn:uuid` fullUrl, so the server resolves it within
the transaction. Each entry is a conditional create (`ifNoneExist`), so an
already-present Patient/Encounter is reused (not duplicated, not an error).
"""

import uuid

from fhir_constants import NpFhir
from mappers import PatientMapper, EncounterMapper
from utils import to_str


def _entry(resource: dict, url: str, if_none_exist: str, full_url: str | None = None) -> dict:
    entry = {
        "resource": resource,
        "request": {"method": "POST", "url": url, "ifNoneExist": if_none_exist},
    }
    if full_url:
        entry["fullUrl"] = full_url
        resource.pop("id", None)  # let the server mint the id; keep the urn unambiguous
    return entry


def build_patient_bundle(patient_row: dict, enc_rows: list[dict]) -> tuple[dict, dict]:
    """Return (transaction Bundle, stats) for one patient.

    stats counts the resources of each type placed in the bundle, for reporting.
    """
    pid = str(patient_row["patient_id"])
    patient_full_url = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, f'cdrs-patient/{pid}')}"

    patient = PatientMapper.map(patient_row)
    p_system, p_value, _ = PatientMapper.identity(patient_row)
    patient_cond = f"identifier={p_system}|{p_value}"

    entries = [_entry(patient, "Patient", patient_cond, patient_full_url)]
    stats = {"Patient": 1, "Encounter": 0}

    for enc_row in enc_rows:
        enc_no = str(enc_row["encounter_number"])
        enc_full_url = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, f'cdrs-encounter/{enc_no}')}"

        encounter = EncounterMapper.map(enc_row)
        # Point the encounter at the in-bundle Patient placeholder instead of the
        # conditional Patient?identifier= search the mapper emits by default.
        encounter["subject"]["reference"] = patient_full_url
        enc_cond = f"identifier={NpFhir.encounter_system(enc_row)}|{enc_no}"
        entries.append(_entry(encounter, "Encounter", enc_cond, enc_full_url))
        stats["Encounter"] += 1

    bundle = {"resourceType": "Bundle", "type": "transaction", "entry": entries}
    return bundle, stats
