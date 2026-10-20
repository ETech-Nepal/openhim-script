"""NP Core FHIR systems / profiles (mirror of the mediator's src/fhir/fhir.constants.ts).

Patient + Encounter only — the lab-report / observation systems from
dump_script_hie are dropped here.
"""


class NpFhir:
    # NP Core 1.0.0 (canonical http://fhir.digitalhealth.gov.np/core).
    PATIENT_PROFILE = "http://fhir.digitalhealth.gov.np/core/StructureDefinition/np-core-patient"
    ENCOUNTER_PROFILE = "http://fhir.digitalhealth.gov.np/core/StructureDefinition/np-core-encounter"

    # Platform-local systems: NP Core does not define these, so they stay under mohp.gov.np.
    HOSPITAL_MRN_SYSTEM = "http://mohp.gov.np/fhir/NamingSystem/hospital-mrn"
    # Health-insurance (BIMA) membership number. NOT the Nepal Health ID (the HIE
    # mints that from the MPI golden record). The mediator lifts this VALUE into
    # JeMPI's `national_id` field for deterministic dedup (`eq(national_id)`).
    # NP Core NepalHealthInsurance NamingSystem (HIB).
    BIMA_INSURANCE_SYSTEM = "http://hib.gov.np"
    IDENTIFIER_TYPE_SYSTEM = "http://terminology.hl7.org/CodeSystem/v2-0203"
    NP_IDENTIFIER_TYPE_SYSTEM = "http://fhir.digitalhealth.gov.np/core/CodeSystem/np-core-identifier-type"

    ACT_ENCOUNTER_CODE_SYSTEM = "http://terminology.hl7.org/CodeSystem/v3-ActCode"

    # NP Core np-enc-1: the encounter number is namespaced under the facility's NHFR code.
    ENCOUNTER_SYSTEM_BASE = "http://nhfr.digitalhealth.gov.np/"

    @classmethod
    def encounter_system(cls, row: dict) -> str:
        return cls.ENCOUNTER_SYSTEM_BASE + str(row["organization_identifier_value"])
    REQUEST_ID_SYSTEM = "http://mohp.gov.np/fhir/NamingSystem/request-id"
    REGISTRATION_NUMBER_SYSTEM = "http://mohp.gov.np/fhir/NamingSystem/registration-number"

    ENCOUNTER_TYPE_SYSTEM = "http://fhir.digitalhealth.gov.np/core/CodeSystem/encounter-type"
    # CDRS patient_type -> NP Core encounter-type
    ENCOUNTER_TYPE_BY_PATIENT_TYPE = {"new": ("new-visit", "New visit"), "old": ("follow-up", "Follow-up visit")}

