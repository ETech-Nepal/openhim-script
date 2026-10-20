"""HTTP client for sending data through OpenHIM (`/transform/cdrs`, `/fhir`)."""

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

    def post_rows(self, rows: list[dict]) -> requests.Response:
        """POST raw CDRS encounter rows (up to 100) to `/transform/cdrs` as
        `application/json`.

        The transform mediator validates and maps each row on its own (Patient through
        the identity mediator, Encounter to HAPI; facility from the token) and answers
        200 with one result per row: {"results": [{"index", "status", "response" |
        "error"}]}."""
        url = self._config.cdrs_url
        return requests.post(url, headers=self._headers("application/json", url),
                             data=json.dumps(rows, default=str),
                             verify=self._config.verify_tls)

    def post_bundle(self, bundle: dict) -> requests.Response:
        """POST a client-mapped FHIR transaction Bundle to `/fhir` as
        `application/fhir+json`.

        The transform mediator registers the Patient through the identity mediator,
        points the urn:uuid references at it, and posts the Encounters to HAPI as one
        transaction honouring each entry's `ifNoneExist`, so an already-present
        Encounter is reused rather than duplicated."""
        url = self._config.fhir_url
        return requests.post(url, headers=self._headers("application/fhir+json", url),
                             data=json.dumps(bundle),
                             verify=self._config.verify_tls)
