"""Keycloak private_key_jwt + DPoP authentication (see example_script.py)."""

import os
import time
import uuid
import base64
import hashlib

import jwt
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from config import Config

# Seconds to backdate JWT iat/nbf, absorbing clock drift between this host and
# Keycloak so it doesn't reject the assertion as "issued in the future".
# Overridable via env for hosts with larger, un-syncable offsets.
CLOCK_SKEW_LEEWAY = int(os.getenv("CLOCK_SKEW_LEEWAY", "60"))


class HieAuthClient:
    """Issues DPoP-bound access tokens for the HIE FHIR gateway.

    Holds the client signing key (loaded from the .pem) plus an ephemeral
    DPoP key generated per process. The access token is cached and refreshed
    before expiry so long-running dumps don't 401 mid-way.
    """

    def __init__(self, config: Config):
        self._config = config
        if not os.path.exists(config.private_key_file):
            raise FileNotFoundError(
                f"Client private key not found at {config.private_key_file}. "
                "Place your .pem in the project folder (or set PRIVATE_KEY_FILE) and re-run."
            )
        with open(config.private_key_file, "r") as f:
            self._client_private_key = serialization.load_pem_private_key(f.read().encode(), password=None)
        self._dpop_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self._use_dpop = os.getenv("USE_DPOP", "0") == "1"
        self._token: str | None = None
        self._expires_at: float = 0

    @property
    def use_dpop(self) -> bool:
        """Whether tokens are DPoP-bound. Drives the Authorization scheme on
        FHIR calls: DPoP <token> when on, Bearer <token> when off."""
        return self._use_dpop

    @property
    def auth_scheme(self) -> str:
        return "DPoP" if self._use_dpop else "Bearer"

    # ---- DPoP / JWK helpers -------------------------------------------------
    @staticmethod
    def _int_to_base64url(val: int) -> str:
        val_bytes = val.to_bytes((val.bit_length() + 7) // 8, byteorder="big")
        return base64.urlsafe_b64encode(val_bytes).decode("utf-8").rstrip("=")

    def _jwk(self) -> dict:
        numbers = self._dpop_private_key.public_key().public_numbers()
        return {
            "kty": "RSA",
            "alg": "RS256",
            "use": "sig",
            "n": self._int_to_base64url(numbers.n),
            "e": self._int_to_base64url(numbers.e),
        }

    def _client_assertion(self) -> str:
        # Backdate iat by CLOCK_SKEW_LEEWAY so a few seconds of drift between this
        # host and Keycloak doesn't trigger "Token was issued in the future".
        now = int(time.time()) - CLOCK_SKEW_LEEWAY
        payload = {
            "iss": self._config.client_id,
            "sub": self._config.client_id,
            "aud": self._config.token_url,
            "iat": now,
            "nbf": now,
            "exp": now + CLOCK_SKEW_LEEWAY + 300,
            "jti": str(uuid.uuid4()),
        }
        return jwt.encode(payload, self._client_private_key, algorithm="RS256",
                          headers={"alg": "RS256", "typ": "JWT"})

    def build_dpop(self, htm: str, htu: str, access_token: str | None = None) -> str:
        now = int(time.time()) - CLOCK_SKEW_LEEWAY
        payload = {"htu": htu, "htm": htm, "iat": now, "jti": str(uuid.uuid4())}
        if access_token is not None:
            ath = hashlib.sha256(access_token.encode()).digest()
            payload["ath"] = base64.urlsafe_b64encode(ath).decode("utf-8").rstrip("=")
        headers = {"typ": "dpop+jwt", "alg": "RS256", "jwk": self._jwk()}
        return jwt.encode(payload, self._dpop_private_key, algorithm="RS256", headers=headers)

    # ---- Token --------------------------------------------------------------
    def get_token(self) -> str:
        if self._token and time.time() < self._expires_at - 30:
            return self._token

        data = {
            "grant_type": "client_credentials",
            "client_id": self._config.client_id,
            "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
            "client_assertion": self._client_assertion(),
        }

        # DPoP is optional per the HIE docs (only private_key_jwt is required).
        # Default OFF so a proxy "DPoP HTTP URL mismatch" can't block the flow;
        # set USE_DPOP=1 once the correct htu is sorted out. When on, the `htu`
        # must match the URL Keycloak believes it received — if TLS is terminated
        # at a proxy that may be http://, hence the DPOP_HTU_TOKEN override.
        headers = {}
        if self._use_dpop:
            htu = os.getenv("DPOP_HTU_TOKEN", self._config.token_url)
            headers["DPoP"] = self.build_dpop("POST", htu)

        # Don't follow redirects: on a 301/302 requests downgrades POST -> GET,
        # and the token endpoint only allows POST, so the redirect surfaces as a
        # confusing 405. Catch it here and point at the real (usually https) URL.
        resp = requests.post(self._config.token_url, data=data, headers=headers,
                             allow_redirects=False)
        if resp.is_redirect or resp.status_code in (301, 302, 303, 307, 308):
            location = resp.headers.get("Location", "<no Location header>")
            raise RuntimeError(
                f"Token endpoint redirected ({resp.status_code}) to: {location}\n"
                f"  Requested: {self._config.token_url}\n"
                "  Fix: set KEYCLOAK_URL to the redirect target's scheme/host "
                "(usually https://) so the POST isn't downgraded to GET."
            )
        if resp.status_code != 200:
            raise RuntimeError(f"Token request failed: {resp.status_code} - {resp.text}")
        body = resp.json()
        self._token = body["access_token"]
        self._expires_at = time.time() + int(body.get("expires_in", 300))
        return self._token
