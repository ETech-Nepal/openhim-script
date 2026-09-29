"""Small value-normalisation helpers shared by the mappers."""

from datetime import date, datetime
from urllib.parse import quote


def to_str(val) -> str | None:
    """Trimmed non-empty string, else None."""
    if val is None:
        return None
    s = str(val).strip()
    return s or None


# Nepal has no DST; all hospital timestamps are local Nepal time.
NEPAL_UTC_OFFSET = "+05:45"


def to_iso_datetime(val) -> str | None:
    """A FHIR dateTime. When the value carries a time component it must also carry
    a timezone, so a naive 'YYYY-MM-DD HH:MM:SS[.fff]' gets the Nepal offset.

    Anything that isn't a real timestamp returns None rather than being passed
    through. Exporters emit their own spellings of "missing" (pandas writes NaT),
    and string-munging one of those produced "NaT+05:45" — which the server rejected,
    failing the whole patient's transaction. A value that cannot be parsed is not a
    date, so it is dropped at the boundary instead of being shipped as one.
    """
    s = to_str(val)
    if s is None:
        return None
    s = s.replace(" ", "T") if "T" not in s else s
    if "T" in s:
        time_part = s.split("T", 1)[1]
        has_tz = time_part.endswith("Z") or "+" in time_part or "-" in time_part
        if not has_tz:
            s += NEPAL_UTC_OFFSET
    return s if _parses_as_datetime(s) else None


def _parses_as_datetime(s: str) -> bool:
    try:
        datetime.fromisoformat(s.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def to_date(val) -> str | None:
    """birthDate is a plain date — drop any time component.

    Same contract as to_iso_datetime: unparseable in, None out."""
    s = to_str(val)
    if s is None:
        return None
    s = s.split(" ")[0].split("T")[0]
    try:
        date.fromisoformat(s)
    except ValueError:
        return None
    return s


def to_number(val):
    """Parse a numeric value -> int when whole, float otherwise, else None.

    Treats the EMR's literal 'NULL' / blank as absent so lab results and reference
    bounds only become FHIR Quantities when they are real numbers."""
    s = to_str(val)
    if s is None or s.upper() == "NULL":
        return None
    try:
        num = float(s)
    except ValueError:
        return None
    return int(num) if num.is_integer() else num


def to_fhir_gender(sex) -> str:
    return {"male": "male", "female": "female", "other": "other"}.get((to_str(sex) or "").lower(), "unknown")


def org_ref(row: dict):
    """A conditional reference to the facility by its NHFR identifier.

    `Organization?identifier=<system>|<value>` — HAPI resolves it to the real
    Organization (a server-assigned id) while processing the transaction Bundle.
    The dump doesn't need to know that id. system/value come from config via the
    DB layer; without them, fall back to the numeric organization_id.

    Only resolved inside a transaction Bundle — a bare single-resource POST would
    store it unresolved.

    The query is URL-encoded: HAPI's request validator crashes (HAPI-0331,
    StringIndexOutOfBounds) on a raw NP Core NHFR system, which has no path
    (http://nhfr.digitalhealth.gov.np). The encoded form resolves the same way.
    """
    system = to_str(row.get("organization_identifier_system"))
    value = to_str(row.get("organization_identifier_value"))
    if system and value:
        return {"reference": "Organization?identifier=" + quote(f"{system}|{value}", safe="")}
    org = to_str(row.get("organization_id"))
    return {"reference": f"Organization/{org}"} if org else None
