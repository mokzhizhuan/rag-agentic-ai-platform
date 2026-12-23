"""Render the Cedar realm from the shared workspace roles and clients."""

import argparse
import json
from pathlib import Path
import re


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hostname", help="Public DNS hostname for Cedar Workspace")
    args = parser.parse_args()

    hostname = args.hostname.lower()
    if len(hostname) > 253 or not re.fullmatch(
        r"(?:(?!-)[a-z\d-]{1,63}(?<!-)\.)+[a-z]{2,63}", hostname
    ):
        parser.error("Provide a DNS hostname without a scheme, port, or path.")

    root = Path(__file__).resolve().parents[1]
    realm = json.loads((root / "keycloak/rag-app-realm.json").read_text(encoding="utf-8"))
    # Cedar does not mount the RAG Workspace theme.
    realm.pop("loginTheme", None)
    realm.pop("accountTheme", None)
    origin = f"https://{hostname}"
    realm.update(displayName="Cedar Workspace", sslRequired="external", registrationAllowed=False)
    frontend = next(client for client in realm["clients"] if client["clientId"] == "rag-frontend")
    frontend.update(name="Cedar Workspace", redirectUris=[f"{origin}/*"], webOrigins=[origin])
    frontend["attributes"]["post.logout.redirect.uris"] = f"{origin}/"

    output = root / "secrets/cedar-realm.json"
    output.parent.mkdir(mode=0o700, exist_ok=True)
    output.write_text(json.dumps(realm, indent=2) + "\n", encoding="utf-8")
    output.chmod(0o644)
    print(f"Wrote {output.relative_to(root)} for {origin}")


if __name__ == "__main__":
    main()
