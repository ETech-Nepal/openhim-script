"""Runtime configuration, loaded from environment variables.

Hospital-side variant of dump_script_hie: one hospital's own cdrs_sync.db
SQLite file -> OpenHIM `/ingest` (FHIR Intake mediator) -> NP FHIR Orchestrator
-> JeMPI -> HAPI. Two send modes (see main.py --FHIR): raw CDRS rows (default,
the mediator maps them) or client-mapped FHIR transaction Bundles.
No MySQL path, no Observation/DiagnosticReport, no pharmacy.
"""

import os
from dataclasses import dataclass

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))

try:
    from dotenv import load_dotenv

    load_dotenv(os.path.join(PROJECT_DIR, ".env"))
except ImportError:
    print("WARNING: python-dotenv not installed; .env will NOT be auto-loaded. "
          "Run `pip install -r requirements.txt`.")


@dataclass(frozen=True)
class Config:
    # Keycloak / HIE auth (private_key_jwt)
    keycloak_url: str
    realm: str
    client_id: str
    # OpenHIM `/ingest` endpoint (FHIR Intake mediator). Both send modes POST here:
    # raw rows as application/json, client-mapped Bundles as application/fhir+json.
    ingest_url: str
    verify_tls: bool
    private_key_file: str

    # Dump behaviour
    dry_run: bool
    max_patients: int   # 0 = no limit; else push at most this many distinct patients
    patient_id: str     # push only this one patient (ignores isSynced) for a targeted re-push
    send_all: bool       # SEND_ALL=1 drops the "must have an insurance number" filter

    # Organization scoping. References (assigner / managingOrganization /
    # serviceProvider) point at the Organization by its NHFR facility identifier,
    # resolved by the server inside the transaction.
    organization_id: int
    organization_identifier_system: str
    organization_identifier_value: str

    # Source: the hospital's cdrs_sync.db snapshot
    sqlite_path: str
    # Sidecar table THIS script owns (created inside cdrs_sync.db). One row per
    # encounter_number already pushed to the HIE — our own bookmark. The DB's
    # `isSynced` column belongs to the CDRS app (EMR -> cdrs_sync.db) and is
    # never read or written here.
    sync_table: str

    @property
    def token_url(self) -> str:
        return f"{self.keycloak_url}/realms/{self.realm}/protocol/openid-connect/token"

    @staticmethod
    def _resolve_path(value: str) -> str:
        return value if os.path.isabs(value) else os.path.join(PROJECT_DIR, value)

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            keycloak_url=os.getenv("KEYCLOAK_URL", "http://localhost:8083"),
            realm=os.getenv("KEYCLOAK_REALM", "openhie"),
            client_id=os.getenv("KEYCLOAK_CLIENT_ID", "hospital-1"),
            ingest_url=os.getenv("INGEST_URL", "http://localhost:5001/ingest"),
            verify_tls=os.getenv("VERIFY_TLS", "1") != "0",
            private_key_file=cls._resolve_path(os.getenv("PRIVATE_KEY_FILE", "private_key.pem")),
            dry_run=os.getenv("DRY_RUN", "0") == "1",
            max_patients=int(os.getenv("MAX_PATIENTS", "10")),
            patient_id=os.getenv("PATIENT_ID", ""),
            send_all=os.getenv("SEND_ALL", "0") == "1",
            organization_id=int(os.getenv("ORGANIZATION_ID", "0")),
            organization_identifier_system=os.getenv("ORGANIZATION_IDENTIFIER_SYSTEM", ""),
            organization_identifier_value=os.getenv("ORGANIZATION_IDENTIFIER_VALUE", ""),
            sqlite_path=cls._resolve_path(os.getenv("SQLITE_PATH", "cdrs_sync.db")),
            sync_table=os.getenv("SYNC_TABLE", "hie_sync_state"),
        )
