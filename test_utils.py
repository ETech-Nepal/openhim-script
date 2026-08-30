"""Self-check for the value normalisers.

Run: python3 test_utils.py   (no framework — asserts, exits non-zero on failure)

The cases that matter are the junk ones: exporters spell "missing" in their own
dialects (pandas NaT, '<NA>', 'None'), and these helpers used to string-munge them
straight into FHIR values like "NaT+05:45" — which the server rejects, failing an
entire patient's transaction. Anything unparseable must come out as None.
"""

from utils import to_iso_datetime, to_date, to_number, org_ref, to_fhir_gender

# --- real timestamps survive, and get a timezone when they lack one -------------
assert to_iso_datetime("2026-06-15 00:08:21.377") == "2026-06-15T00:08:21.377+05:45"
assert to_iso_datetime("2026-06-15T00:08:21.377+05:45") == "2026-06-15T00:08:21.377+05:45"
assert to_iso_datetime("2026-06-15T00:08:21Z") == "2026-06-15T00:08:21Z"
assert to_iso_datetime("2026-06-15") == "2026-06-15"  # date-only is a valid FHIR dateTime

# --- junk becomes absent, never a malformed value -------------------------------
for junk in ("NaT", "None", "<NA>", "null", "", "   ", "not a date", None):
    assert to_iso_datetime(junk) is None, f"to_iso_datetime({junk!r}) should be None"
    assert to_date(junk) is None, f"to_date({junk!r}) should be None"

# --- dates -----------------------------------------------------------------------
assert to_date("2009-07-03") == "2009-07-03"
assert to_date("2009-07-03 00:00:00.000") == "2009-07-03"
assert to_date("2009-13-45") is None  # parseable-looking, but not a real date

# --- numbers ---------------------------------------------------------------------
assert to_number("93.8") == 93.8
assert to_number("140") == 140 and isinstance(to_number("140"), int)
assert to_number("NON REACTIVE") is None
assert to_number("NULL") is None

# --- gender ----------------------------------------------------------------------
assert to_fhir_gender("Male") == "male"
assert to_fhir_gender(None) == "unknown"

# --- organization reference: conditional, by NHFR identifier --------------------
row = {"organization_identifier_system": "http://mohp.gov.np/fhir/NamingSystem/nhfr",
       "organization_identifier_value": "3130400221", "organization_id": "3"}
assert org_ref(row) == {"reference": "Organization?identifier=http://mohp.gov.np/fhir/NamingSystem/nhfr|3130400221"}
# Without the configured identifier it falls back to the numeric id.
assert org_ref({"organization_id": "3"}) == {"reference": "Organization/3"}
assert org_ref({}) is None

print("utils self-check: all assertions passed")
