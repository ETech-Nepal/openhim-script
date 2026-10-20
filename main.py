"""Entry point — wires the components together and runs the dump.

Usage:
    pip install -r requirements.txt
    cp .env.example .env    # then edit: KEYCLOAK_CLIENT_ID, PRIVATE_KEY_FILE,
                            # ORGANIZATION_* , SQLITE_PATH

    DRY_RUN=1 python3 main.py          # preview what would be sent
    python3 main.py                    # default: POST raw CDRS rows to /transform/cdrs
                                       #   (the transform mediator maps them)
    python3 main.py --FHIR             # map to FHIR client-side, POST Bundles to /fhir
"""

import argparse
import os

from config import Config
from auth import HieAuthClient
from fhir_client import FhirClient
from db import SourceDatabase
from runner import DumpRunner


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--FHIR", dest="send_fhir", action="store_true",
        help="Map rows to FHIR transaction Bundles client-side and POST them as "
             "application/fhir+json. Default (no flag): POST raw CDRS rows as "
             "application/json to /transform/cdrs and let the transform mediator map them.",
    )
    parser.add_argument(
        "--all", dest="send_all", action="store_true",
        help="Also push patients with no insurance number (imis_id). Same as "
             "SEND_ALL=1. Default: only insured patients (JeMPI's deterministic key).",
    )
    args = parser.parse_args()

    if args.send_all:
        os.environ["SEND_ALL"] = "1"
    config = Config.from_env()
    auth = HieAuthClient(config)
    fhir_client = FhirClient(config, auth)
    db = SourceDatabase(config)
    DumpRunner(config, db, fhir_client, send_fhir=args.send_fhir).run()


if __name__ == "__main__":
    main()
