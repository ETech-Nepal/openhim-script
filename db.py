"""Source database access — reads the hospital's local `cdrs_sync.db` SQLite file.

The snapshot's `encounters` table is already the flat encounter+patient row the
mappers expect, so there is nothing to re-join — only column aliasing and
normalisation.

  * `'None'` normalisation. The exporter wrote absent values as strings
    ('None', 'NaT', '<NA>', 'null', ''). Scrubbed here, once, for every row.
  * Sync state. A sidecar table THIS script owns (`SYNC_TABLE`, default
    `hie_sync_state`, created inside cdrs_sync.db). One row per encounter_number
    pushed to the HIE; its absence means "unsynced". The DB's own `isSynced`
    column belongs to the CDRS app (EMR -> cdrs_sync.db) and is never touched.
"""

import sqlite3

from config import Config

_NULLISH = {"none", "null", "nat", "nan", "<na>", ""}

# encounters -> the row contract for both send modes. Column names already match,
# so this is a passthrough apart from the org identifier injected from config.
# department_type / department_name / is_consultant / is_doctor are required by
# the FHIR Intake mediator's raw-row validator (default, non-FHIR send mode).
_ENCOUNTER_COLUMNS = """
    encounter_number, organization_id, patient_id, request_id, department_id,
    department_type, department_name, is_consultant, is_doctor,
    registration_type, registration_number, patient_type, date_of_registration,
    visit_date_ad_time, follow_up_date, hospital_patient_number,
    first_name, last_name, sex, dob, phone_number, imis_id
"""


def _clean(value):
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return None if stripped.lower() in _NULLISH else stripped
    return value


def _clean_row(row: sqlite3.Row) -> dict:
    record = {key: _clean(row[key]) for key in row.keys()}
    # The intake contract is `YYYY-MM-DD HH:MM:SS.mmm`; a few exported rows drop
    # the milliseconds, so pad them here rather than loosen the mediator.
    visit = record.get("visit_date_ad_time")
    if isinstance(visit, str) and len(visit) == 19:
        record["visit_date_ad_time"] = visit + ".000"
    return record


class SourceDatabase:
    """Reads patients / encounters from the cdrs_sync.db snapshot."""

    def __init__(self, config: Config):
        self._config = config

    def _connect(self):
        conn = sqlite3.connect(self._config.sqlite_path)
        conn.row_factory = sqlite3.Row
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {self._config.sync_table} ("
            "  encounter_number TEXT NOT NULL PRIMARY KEY,"
            "  synced_at TEXT NOT NULL DEFAULT (datetime('now'))"
            ")"
        )
        return conn

    def _eligible_where(self) -> tuple[str, list]:
        """The rows this run is allowed to push, as (WHERE clause, params).

        Uses the sidecar table for "already pushed" — NOT the DB's isSynced column.
        """
        clauses = []
        params: list = []
        if self._config.patient_id:
            # Targeted re-push: ignore sync state so a fixed record can be resent.
            clauses.append("patient_id = ?")
            params.append(str(self._config.patient_id))
        else:
            clauses.append(
                f"encounter_number NOT IN (SELECT encounter_number FROM {self._config.sync_table})"
            )
        if not self._config.send_all:
            # Default: only patients with a real insurance number (JeMPI's
            # deterministic key). SEND_ALL=1 lifts this.
            clauses.append(
                "imis_id IS NOT NULL AND LOWER(imis_id) NOT IN "
                "('0', '', 'none', 'null', 'nat', 'nan', '<na>')"
            )
        if self._config.organization_id:
            clauses.append("organization_id = ?")
            params.append(str(self._config.organization_id))
        return " AND ".join(clauses), params

    def fetch_rows_to_sync(self) -> list[dict]:
        """Encounter rows eligible to push, for the next batch of patients.

        Limits to MAX_PATIENTS *distinct patients* (each with all their encounters),
        so re-running walks the backlog in fixed-size batches.
        """
        where, params = self._eligible_where()
        conn = self._connect()
        try:
            limit = self._config.max_patients
            if limit > 0:
                pids = [
                    r["patient_id"] for r in conn.execute(
                        f"SELECT DISTINCT patient_id FROM encounters WHERE {where} "
                        "ORDER BY patient_id LIMIT ?",
                        params + [limit],
                    ).fetchall()
                ]
                if not pids:
                    return []
                placeholders = ", ".join(["?"] * len(pids))
                rows = conn.execute(
                    f"SELECT {_ENCOUNTER_COLUMNS} FROM encounters WHERE {where} "
                    f"AND patient_id IN ({placeholders}) "
                    "ORDER BY patient_id, date_of_registration DESC",
                    params + pids,
                ).fetchall()
            else:
                rows = conn.execute(
                    f"SELECT {_ENCOUNTER_COLUMNS} FROM encounters WHERE {where} "
                    "ORDER BY patient_id, date_of_registration DESC",
                    params,
                ).fetchall()
        finally:
            conn.close()

        cleaned = []
        for row in rows:
            record = _clean_row(row)
            record["organization_identifier_system"] = self._config.organization_identifier_system
            record["organization_identifier_value"] = self._config.organization_identifier_value
            cleaned.append(record)
        return cleaned

    def mark_synced(self, encounter_numbers: list) -> int:
        """Record the given encounters as pushed, in the sidecar table
        (idempotent — a re-push of the same encounter is ignored)."""
        if not encounter_numbers:
            return 0
        conn = self._connect()
        try:
            cur = conn.executemany(
                f"INSERT OR IGNORE INTO {self._config.sync_table} (encounter_number) VALUES (?)",
                [(str(e),) for e in encounter_numbers],
            )
            conn.commit()
            return cur.rowcount
        finally:
            conn.close()

    def sync_progress(self) -> tuple[int, int]:
        """(encounters already pushed, encounters in scope) — read off the sidecar
        table, so it survives restarts and answers "where did we get to?"."""
        where = ""
        params: list = []
        if self._config.organization_id:
            where = " WHERE e.organization_id = ?"
            params.append(str(self._config.organization_id))
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT COUNT(*) AS total, "
                f"SUM(s.encounter_number IS NOT NULL) AS done "
                f"FROM encounters e "
                f"LEFT JOIN {self._config.sync_table} s "
                f"ON s.encounter_number = e.encounter_number{where}",
                params,
            ).fetchone()
        finally:
            conn.close()
        return int(row["done"] or 0), int(row["total"] or 0)
