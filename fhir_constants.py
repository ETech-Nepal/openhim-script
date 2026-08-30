"""NP Core FHIR systems / profiles (mirror of the mediator's src/fhir/fhir.constants.ts).

Patient + Encounter only — the lab-report / observation systems from
dump_script_hie are dropped here.
"""


class NpFhir:
    PATIENT_PROFILE = "http://mohp.gov.np/fhir/StructureDefinition/np-core-patient"
    ENCOUNTER_PROFILE = "http://mohp.gov.np/fhir/StructureDefinition/np-core-encounter"

    HEALTH_ID_SYSTEM = "http://mohp.gov.np/fhir/NamingSystem/nepal-health-id"
    HOSPITAL_MRN_SYSTEM = "http://mohp.gov.np/fhir/NamingSystem/hospital-mrn"
    # Health-insurance (BIMA) membership number. NOT the Nepal Health ID (the HIE
    # mints that from the MPI golden record). The mediator lifts this VALUE into
    # JeMPI's `national_id` field for deterministic dedup (`eq(national_id)`).
    BIMA_INSURANCE_SYSTEM = "http://mohp.gov.np/fhir/NamingSystem/bima-insurance-number"
    IDENTIFIER_TYPE_SYSTEM = "http://terminology.hl7.org/CodeSystem/v2-0203"
    NP_IDENTIFIER_TYPE_SYSTEM = "http://mohp.gov.np/fhir/CodeSystem/np-core-identifier-type"

    CASTE_ETHNICITY_EXT = "http://mohp.gov.np/fhir/StructureDefinition/caste-ethnicity"
    CASTE_ETHNICITY_SYSTEM = "http://mohp.gov.np/fhir/CodeSystem/nepal-caste-ethnicity"

    ACT_ENCOUNTER_CODE_SYSTEM = "http://terminology.hl7.org/CodeSystem/v3-ActCode"

    ENCOUNTER_NUMBER_SYSTEM = "http://mohp.gov.np/fhir/NamingSystem/encounter-number"
    REQUEST_ID_SYSTEM = "http://mohp.gov.np/fhir/NamingSystem/request-id"
    REGISTRATION_NUMBER_SYSTEM = "http://mohp.gov.np/fhir/NamingSystem/registration-number"

    REGISTRATION_TYPE_SYSTEM = "http://mohp.gov.np/fhir/CodeSystem/registration-type"
    PATIENT_TYPE_SYSTEM = "http://mohp.gov.np/fhir/CodeSystem/patient-type"

    FOLLOWUP_DATE_EXT = "http://mohp.gov.np/fhir/StructureDefinition/encounter-followup-date"
