"""Orchestrates the dump. Two send modes:

  * default (raw): CDRS encounter rows in batches (BATCH_SIZE, at most 100) ->
    POST /transform/cdrs as application/json. The transform mediator validates and
    maps each row on its own and answers with one result per row, so a bad row
    fails alone and is retried on the next run.
  * --FHIR: group rows by patient -> build one transaction Bundle per patient
    (Patient + Encounters) client-side -> POST /fhir as application/fhir+json.

Both modes track progress in the sidecar table by encounter_number, so a re-run
continues from where it stopped.
"""

import json

from config import Config
from db import SourceDatabase
from fhir_client import FhirClient
from bundle import build_patient_bundle

# Keys the DB layer injects from config for the --FHIR mapper; not real CDRS
# columns, so they are stripped before a raw row goes on the wire.
_INJECTED_KEYS = ("organization_identifier_system", "organization_identifier_value")


class DumpRunner:
    def __init__(self, config: Config, db: SourceDatabase, fhir_client: FhirClient,
                 send_fhir: bool = False):
        self._config = config
        self._db = db
        self._fhir = fhir_client
        self._send_fhir = send_fhir

    def run(self) -> None:
        mode = "FHIR Bundles" if self._send_fhir else "raw rows"
        print(f"Pushing encounters to the HIE as {mode}"
              + (" [DRY RUN]" if self._config.dry_run else ""))

        done, total = self._db.sync_progress()
        print(f"Sync state: {done}/{total} encounter(s) already pushed.")

        rows = self._db.fetch_rows_to_sync()
        print(f"Found {len(rows)} encounter row(s) flagged to sync.")
        if not rows:
            return

        # Get a token once up front. If auth fails (bad creds, DNS, host down),
        # abort here with one clear message instead of failing per request.
        if not self._config.dry_run:
            try:
                self._fhir.ensure_token()
            except Exception as exc:  # noqa: BLE001
                print(f"\nAborting: could not get an access token from the HIE.\n  {exc}")
                return

        if self._send_fhir:
            sent, failed, synced_encounters = self._push_fhir(rows)
        else:
            sent, failed, synced_encounters = self._push_raw(rows)

        if synced_encounters and not self._config.dry_run:
            updated = self._db.mark_synced(synced_encounters)
            print(f"Recorded {updated} encounter(s) as synced.")

        done, total = self._db.sync_progress()
        remaining = total - done
        print(f"\nDone. sent={sent} failed={failed}")
        print(f"Progress: {done}/{total} encounter(s) pushed to the HIE, "
              f"{remaining} remaining. Re-run to continue from here.")

    # ── raw mode ──────────────────────────────────────────────────────────────
    def _push_raw(self, rows: list[dict]) -> tuple[int, int, list]:
        size = self._config.batch_size
        print(f"{len(rows)} row(s) -> POST /transform/cdrs (application/json), "
              f"{size} per request; the transform mediator maps each to Patient + Encounter.")
        sent = failed = 0
        synced: list = []
        for start in range(0, len(rows), size):
            batch = [{k: v for k, v in row.items() if k not in _INJECTED_KEYS}
                     for row in rows[start:start + size]]
            for enc in self._send_raw_batch(batch):
                if enc is None:
                    failed += 1
                else:
                    sent += 1
                    synced.append(enc)
        return sent, failed, synced

    def _send_raw_batch(self, batch: list[dict]) -> list:
        """Send one batch. Returns, per row, its encounter number if it landed, else None."""
        encs = [str(row["encounter_number"]) for row in batch]
        if self._config.dry_run:
            print(f"  [DRY] POST /transform/cdrs (application/json) -> {len(batch)} row(s)")
            print(json.dumps(batch, indent=2, default=str, ensure_ascii=False))
            return encs
        try:
            resp = self._fhir.post_rows(batch)
        except Exception as exc:  # noqa: BLE001
            print(f"  ✗ {len(batch)} row(s): {exc}")
            return [None] * len(batch)
        if resp.status_code != 200:
            print(f"  ✗ {len(batch)} row(s): {resp.status_code} - {self._explain(resp)}")
            return [None] * len(batch)
        results = {r.get("index"): r for r in resp.json().get("results", [])}
        landed: list = []
        for i, enc in enumerate(encs):
            r = results.get(i, {})
            status = r.get("status", 0)
            if 200 <= status < 300:
                print(f"  ✓ encounter {enc} -> {status}")
                self._report_entry_outcomes(r.get("response") or {})
                landed.append(enc)
            else:
                print(f"  ✗ encounter {enc}: {status} - {self._explain_error(r.get('error'))}")
                landed.append(None)
        return landed

    # ── --FHIR mode ───────────────────────────────────────────────────────────
    def _push_fhir(self, rows: list[dict]) -> tuple[int, int, list]:
        by_patient = self._group_by_patient(rows)
        print(f"{len(by_patient)} distinct patient(s) in this batch "
              f"(MAX_PATIENTS={self._config.max_patients or 'unlimited'}).")

        sent = failed = 0
        synced: list = []
        for pid, enc_rows in by_patient.items():
            bundle, stats = build_patient_bundle(enc_rows[0], enc_rows)
            label = f"patient {pid}: " + ", ".join(f"{n} {t}" for t, n in stats.items())
            n = sum(stats.values())

            if self._send_bundle(bundle, label):
                sent += n
                synced.extend(enc["encounter_number"] for enc in enc_rows)
            else:
                failed += n
        return sent, failed, synced

    @staticmethod
    def _group_by_patient(rows: list[dict]) -> dict[str, list[dict]]:
        grouped: dict[str, list[dict]] = {}
        for row in rows:
            grouped.setdefault(str(row["patient_id"]), []).append(row)
        return grouped

    def _send_bundle(self, bundle: dict, label: str) -> bool:
        """POST one patient's transaction Bundle. Returns True if it landed.

        The whole transaction succeeds or fails together: a 2xx means every entry
        was created or resolved (existing Patient/Encounter reused via ifNoneExist),
        a non-2xx rolls the whole bundle back."""
        n = len(bundle["entry"])
        if self._config.dry_run:
            print(f"  [DRY] POST /fhir (application/fhir+json) Bundle ({n} entries) -> {label}")
            print(json.dumps(bundle, indent=2, default=str, ensure_ascii=False))
            return True
        try:
            resp = self._fhir.post_bundle(bundle)
        except Exception as exc:  # noqa: BLE001
            print(f"  ✗ Bundle ({label}): {exc}")
            return False
        if resp.status_code in (200, 201):
            print(f"  ✓ Bundle ({label}) -> {resp.status_code}")
            self._report_entry_outcomes(self._json(resp))
            return True
        print(f"  ✗ Bundle ({label}): {resp.status_code} - {self._explain(resp)}")
        return False

    # ── shared reporting ──────────────────────────────────────────────────────
    @staticmethod
    def _json(resp) -> dict:
        try:
            return resp.json()
        except ValueError:
            return {}

    def _report_entry_outcomes(self, body: dict) -> None:
        for entry in body.get("entry", []):
            r = entry.get("response", {}) or {}
            status = r.get("status", "?")
            location = r.get("location", "")
            print(f"      - {status} {location}".rstrip())

    @staticmethod
    def _explain_error(error) -> str:
        """A failed row's error: a transform error ({error, issues}) or an OperationOutcome."""
        if not isinstance(error, dict):
            return str(error)[:1000]
        issues = error.get("issues") or error.get("issue") or []
        lines = [i.get("message") or i.get("diagnostics") or "" for i in issues if isinstance(i, dict)]
        return " | ".join(filter(None, [error.get("error"), *lines])) or json.dumps(error)[:1000]

    @staticmethod
    def _explain(resp) -> str:
        """Pull the human-readable reason out of a FHIR OperationOutcome."""
        try:
            oo = resp.json()
            if oo.get("resourceType") == "OperationOutcome":
                lines = []
                for issue in oo.get("issue", []):
                    text = issue.get("diagnostics") or (issue.get("details") or {}).get("text") or ""
                    lines.append(f"[{issue.get('severity')}/{issue.get('code')}] {text}".strip())
                if lines:
                    return " | ".join(lines)
        except ValueError:
            pass
        return resp.text[:1000]
