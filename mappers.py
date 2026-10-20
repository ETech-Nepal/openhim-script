"""DB-row -> NP Core FHIR resource mapping (mirror of the fhir-middleware mappers).

Hospital-side variant: Patient + Encounter only.
"""

from fhir_constants import NpFhir
from utils import to_str, to_iso_datetime, to_date, to_fhir_gender, org_ref


class PatientMapper:
    @staticmethod
    def identity(row: dict) -> tuple[str, str, dict]:
        """The Patient's canonical (system, value, type-coding) identifier.

        The hospital MRN — the only identifier this EMR actually owns. Encounters
        reference the Patient by this same system|value, so both must come from here.

        Deliberately NOT the Nepal Health ID: the HIE mints that itself, 1:1 with the
        MPI golden record it resolves this patient to. imis_id is emitted separately,
        under its own system, by map()."""
        return (
            NpFhir.HOSPITAL_MRN_SYSTEM,
            to_str(row.get("hospital_patient_number")) or str(row["patient_id"]),
            {"system": NpFhir.IDENTIFIER_TYPE_SYSTEM, "code": "MR", "display": "Medical record number"},
        )

    @classmethod
    def map(cls, row: dict) -> dict:
        pid = str(row["patient_id"])
        ref = org_ref(row)

        system, value, type_coding = cls.identity(row)
        ident = {
            "use": "official",
            "type": {"coding": [type_coding]},
            "system": system,
            "value": value,
        }
        if ref:
            ident["assigner"] = ref
        identifiers = [ident]

        # BIMA / insurance membership number, under its own system. The mediator
        # lifts this VALUE into JeMPI's `national_id` for deterministic dedup.
        # '0' is CDRS's "not insured" placeholder, not a membership number — treated
        # as absent, exactly like the placeholder phone number.
        imis_id = to_str(row.get("imis_id"))
        if imis_id and imis_id != "0":
            # Shape fixed by NP Core's nepal-health-insurance-id profile.
            identifiers.append({
                "use": "official",
                "type": {"coding": [{"system": NpFhir.NP_IDENTIFIER_TYPE_SYSTEM, "code": "health-insurance-id"}]},
                "system": NpFhir.BIMA_INSURANCE_SYSTEM,
                "value": imis_id,
            })

        given = [g for g in (to_str(row.get("first_name")),) if g]

        patient = {
            "resourceType": "Patient",
            "id": pid,
            "meta": {"profile": [NpFhir.PATIENT_PROFILE]},
            "identifier": identifiers,
            "name": [{
                "use": "official",
                "family": to_str(row.get("last_name")) or "Unknown",
                "given": given or ["Unknown"],
            }],
            "gender": to_fhir_gender(row.get("sex")),
            "active": True,
        }

        phone = to_str(row.get("phone_number"))
        if phone:
            patient["telecom"] = [{"system": "phone", "value": phone, "use": "mobile"}]

        dob = to_date(row.get("dob"))
        if dob:
            patient["birthDate"] = dob

        if ref:
            patient["managingOrganization"] = ref

        # No casteEthnicity extension: CDRS has no caste column, and the profile
        # makes it optional. A hardcoded placeholder would mislabel every patient.
        return patient


class EncounterMapper:
    @classmethod
    def map(cls, row: dict) -> dict:
        eid = str(row["encounter_number"])
        ref = org_ref(row)
        p_system, p_value, _ = PatientMapper.identity(row)

        identifiers = [cls._identifier(NpFhir.encounter_system(row), eid, "official", ref)]
        if to_str(row.get("request_id")):
            identifiers.append(cls._identifier(NpFhir.REQUEST_ID_SYSTEM, to_str(row["request_id"]), "secondary", ref))
        if to_str(row.get("registration_number")):
            identifiers.append(cls._identifier(NpFhir.REGISTRATION_NUMBER_SYSTEM, to_str(row["registration_number"]), "secondary", ref))

        encounter = {
            "resourceType": "Encounter",
            "id": eid,
            "meta": {"profile": [NpFhir.ENCOUNTER_PROFILE]},
            "identifier": identifiers,
            # No admission/discharge columns in this table -> OPD registration only.
            "status": "arrived",
            "class": {"system": NpFhir.ACT_ENCOUNTER_CODE_SYSTEM, "code": "AMB", "display": "ambulatory"},
            # Reference the Patient by identifier (system|value); bundle.py rewrites
            # this to the in-transaction urn:uuid placeholder.
            "subject": {"reference": f"Patient?identifier={p_system}|{p_value}"},
        }

        name = " ".join(p for p in (to_str(row.get("first_name")), to_str(row.get("last_name"))) if p)
        if name:
            encounter["subject"]["display"] = name

        period_start = to_iso_datetime(row.get("visit_date_ad_time")) or to_iso_datetime(row.get("date_of_registration"))
        if period_start:
            encounter["period"] = {"start": period_start}

        # Coded only with NP Core's encounter-type (new or follow-up visit). The CDRS
        # registration and patient types have no published CodeSystem, so they travel
        # as text: an unknown CodeSystem makes the platform's validator query an
        # external terminology server for every code.
        types = []
        pt = (to_str(row.get("patient_type")) or "").lower()
        if pt in NpFhir.ENCOUNTER_TYPE_BY_PATIENT_TYPE:
            code, display = NpFhir.ENCOUNTER_TYPE_BY_PATIENT_TYPE[pt]
            types.append({"coding": [{"system": NpFhir.ENCOUNTER_TYPE_SYSTEM, "code": code, "display": display}],
                          "text": to_str(row["patient_type"])})
        elif pt:
            types.append({"text": to_str(row["patient_type"])})
        if to_str(row.get("registration_type")):
            types.append({"text": to_str(row["registration_type"])})
        if types:
            encounter["type"] = types

        # Encounter.location omitted: the HIE has no matching Location resources.

        if ref:
            encounter["serviceProvider"] = ref

        # follow_up_date is not sent: NP Core 1.0.0 defines no extension for it, and the
        # platform refuses unknown extensions. Raw mode (cdrs-v1) does not carry it either.

        return encounter

    @staticmethod
    def _identifier(system: str, value, use: str, ref) -> dict:
        i = {"use": use, "system": system, "value": str(value)}
        if ref:
            i["assigner"] = ref
        return i
