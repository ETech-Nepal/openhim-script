"""Self-check for the temporary TLS verification switch.

Run: venv/bin/python test_tls.py
"""

from types import SimpleNamespace
from unittest.mock import patch

from fhir_client import FhirClient


class Auth:
    use_dpop = False
    auth_scheme = "Bearer"

    def get_token(self):
        return "test-token"


config = SimpleNamespace(cdrs_url="https://example.test/transform/cdrs", verify_tls=False)
client = FhirClient(config, Auth())

with patch("fhir_client.requests.post") as post:
    client.post_rows([{"encounter_number": "TLS-TEST"}])

assert post.call_args.kwargs["verify"] is False
print("TLS self-check: configured verification flag is used")
