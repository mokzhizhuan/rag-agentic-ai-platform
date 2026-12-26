#!/bin/bash
# Runs inside the Keycloak container. Called by scripts/self-hosted/network.ps1.
set -euo pipefail
kc() { /opt/keycloak/bin/kcadm.sh "$@" --config /tmp/kcadm.config; }
trap 'rm -f /tmp/kcadm.config' EXIT
kc config credentials --server http://localhost:8080/auth --realm master --user admin \
  --password "$(cat /run/secrets/keycloak_admin_password)" >/dev/null 2>&1 ||
  { echo "Keycloak rejected the saved admin password." >&2; exit 1; }

case "$1" in
  sync-address)
    id=$(kc get clients -r rag-app -q clientId=rag-frontend --fields id --format csv --noquotes)
    kc update "clients/$id" -r rag-app -s "baseUrl=$2/" -s "redirectUris=[\"$2/*\"]" -s "webOrigins=[\"$2\"]" \
      -s "attributes.\"post.logout.redirect.uris\"=$2/"
    ;;
  add-user)
    read -r password
    password=$(tr -cd 'a-f0-9' <<<"$password") # Windows PowerShell pipes a carriage return.
    [ ${#password} -ge 16 ] || { echo "No temporary password received." >&2; exit 1; }
    kc create users -r rag-app -s "username=$2" -s enabled=true
    kc set-password -r rag-app --username "$2" --new-password "$password" --temporary
    kc add-roles -r rag-app --uusername "$2" --rolename "$3"
    ;;
  add-role) kc add-roles -r rag-app --uusername "$2" --rolename "$3" ;;
  remove-role) kc remove-roles -r rag-app --uusername "$2" --rolename "$3" ;;
  # The ID that "manage.py access --revoke" needs.
  id) kc get users -r rag-app -q "username=$2" -q exact=true --fields id --format csv --noquotes ;;
  *) echo "Unknown action: $1" >&2; exit 2 ;;
esac
