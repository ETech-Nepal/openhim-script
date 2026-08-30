"""HTTP client for sending data to the OpenHIM FHIR Intake mediator (`/ingest`)."""

import json

import requests

from config import Config
from auth import HieAuthClient


class FhirClient:
    def __init__(self, config: Config, auth: HieAuthClient):
        self._config = config
        self._auth = auth

    def ensure_token(self) -> None:
        """Fetch (and cache) an access token up front, so a token/DNS failure
        aborts the run cleanly instead of failing once per resource."""
        self._auth.get_token()

    def _headers(self, content_type: str, url: str) -> dict:
        token = self._auth.get_token()
        headers = {
            "Authorization": f"{self._auth.auth_scheme} {token}",
            "Content-Type": content_type,
            "Accept": "application/fhir+json",
        }
        if self._auth.use_dpop:
            headers["DPoP"] = self._auth.build_dpop("POST", url, access_token=token)
        return headers

    def post_raw(self, row: dict) -> requests.Response:
        """POST one raw CDRS encounter row to `/ingest` as `application/json`.

        The FHIR Intake mediator validates the row, derives the facility from the
        authenticated client (X-OpenHIM-ClientID), builds a Patient + Encounter
        transaction Bundle, and forwards it through the NP FHIR Orchestrator."""
        url = self._config.ingest_url
        return requests.post(url, headers=self._headers("application/json", url),
                             data=json.dumps(row, default=str),
                             verify=self._config.verify_tls)

    def post_bundle(self, bundle: dict) -> requests.Response:
        """POST a client-mapped FHIR transaction Bundle to `/ingest` as
        `application/fhir+json`.

        The mediator passes supported FHIR through unmutated to the orchestrator,
        which processes every entry atomically — resolving the internal urn:uuid
        references and honouring each entry's per-entry `ifNoneExist`, so an
        already-present Patient/Encounter is reused rather than rejected."""
        url = self._config.ingest_url
        return requests.post(url, headers=self._headers("application/fhir+json", url),
                             data=json.dumps(bundle),
                             verify=self._config.verify_tls)
