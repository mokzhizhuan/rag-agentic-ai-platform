"""Prepare and check the hardened staging server. Standard library only; run from anywhere.

    python3 deploy/staging/prepare.py setup rag-staging.example.com
    python3 deploy/staging/prepare.py check
    python3 deploy/staging/prepare.py manifest
"""
import argparse
import importlib.util
import json
import re
import secrets
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRIVATE, ENV = ROOT / "secrets/staging", ROOT / ".env.staging"
NAMES = ("django_secret_key", "postgres_password", "keycloak_admin_password")
FILES = ("--env-file", str(ENV), "-f", str(ROOT / "compose.self-hosted.yml"), "-f", str(ROOT / "compose.staging.yml"))
MEMORY = 8 * 1024 ** 3 - 600 * 1024 ** 2  # Left for the operating system and Docker itself.
ROOT_USERS = {"db": "drops to postgres at start", "ollama": "the image has no other account"}


def setup(host):
    if len(host) > 253 or not re.fullmatch(r"(?:(?!-)[a-z\d-]{1,63}(?<!-)\.)+[a-z]{2,63}|localhost", host):
        raise SystemExit("Pass a DNS name without https://, a port or a path.")
    PRIVATE.mkdir(parents=True, exist_ok=True)
    PRIVATE.chmod(0o700)  # Containers run as other accounts, so the files are readable and the folder is not.
    for name in NAMES:
        path = PRIVATE / f"{name}.txt"
        if not path.exists():
            path.write_text(secrets.token_hex(32), encoding="ascii")
        path.chmod(0o444)
    realm = json.loads((ROOT / "keycloak/rag-app-realm.json").read_text("utf-8"))
    realm.update(registrationAllowed=False, verifyEmail=False, resetPasswordAllowed=False, sslRequired="external", bruteForceProtected=True)
    client = next(c for c in realm["clients"] if c["clientId"] == "rag-frontend")
    client.update(baseUrl=f"https://{host}/", redirectUris=[f"https://{host}/*"], webOrigins=[f"https://{host}"])
    client["attributes"]["post.logout.redirect.uris"] = f"https://{host}/"
    target = PRIVATE / "realm.json"
    target.write_text(json.dumps(realm, indent=2) + "\n", "utf-8")
    target.chmod(0o644)  # Written again by every setup, so its owner must be able to change it.
    if not ENV.exists():
        ENV.write_text(f"RAG_HOST={host}\nCOMPOSE_PROFILES=bundled-ollama\n", "ascii")
    elif f"RAG_HOST={host}\n" not in ENV.read_text("ascii"):
        raise SystemExit(".env.staging names another host. Change RAG_HOST there first.")
    print("Prepared. No password was printed; they are in secrets/staging.")


def problems(config):
    """Everything in a rendered Compose configuration that breaks the rules for a public server."""
    found, services, networks = [], config["services"], config.get("networks", {})
    for name, s in services.items():
        def bad(text):
            found.append(f"{name}: {text}")
        ports = sorted(str(p.get("published")) for p in s.get("ports", []))
        if ports != (["443", "80"] if name == "gateway" else []):
            bad(f"publishes {ports or 'nothing'}")
        if s.get("privileged") or s.get("network_mode") or s.get("pid") or s.get("ipc") or s.get("devices"):
            bad("has access to the host")
        if any("docker.sock" in str(v) for v in s.get("volumes", [])):
            bad("can control Docker")
        if "no-new-privileges:true" not in s.get("security_opt", []) or s.get("cap_drop") != ["ALL"]:
            bad("keeps privileges it does not need")
        if not s.get("mem_limit") or not s.get("cpus") or not s.get("pids_limit"):
            bad("has no resource limits")
        if not s.get("user") and name not in ROOT_USERS and "keycloak" not in s.get("image", ""):
            bad("runs as root")
        if name != "migrate" and not s.get("healthcheck", {}).get("test"):
            bad("has no health check")
        for key, value in (s.get("environment") or {}).items():
            if value and re.search(r"PASSWORD|SECRET|API_KEY|TOKEN", key) and not key.endswith("_FILE"):
                bad(f"has {key} in its environment")
            if key == "RAG_ACCESS_MODE" and value != "enforce" or key == "RAG_ISOLATED_DEVELOPMENT" and value:
                bad("does not enforce roles")
        outside = [n for n in s.get("networks", {}) if not networks.get(n, {}).get("internal")]
        if outside and name not in ("gateway", "ollama"):
            bad(f"can reach the internet through {outside}")
    if {"db", "redis-cache", "redis-broker"} & {n for n, s in services.items() if set(s.get("networks", {})) & set(services["gateway"]["networks"])}:
        found.append("gateway: shares a network with stored data")
    routing = any((s.get("environment") or {}).get("RAG_RESEARCH_ROUTING") == "1" for s in services.values())
    if routing and int(services.get("ollama", {}).get("mem_limit") or 0) < 6 * 1024 ** 3:
        # Measured: the four models need 5.9 GB. With less, the system stops them and Standard answers fail.
        found.append("ollama: RAG_RESEARCH_ROUTING=1 needs a memory limit of at least 6 GB")
    total = sum(int(s.get("mem_limit") or 0) for n, s in services.items() if n != "migrate")
    if total > MEMORY:
        found.append(f"memory limits add up to {total // 1024 ** 2} MB")
    return found


def advice(config):
    """What is allowed and still likely to go wrong."""
    services = config["services"]
    small = int(services.get("ollama", {}).get("mem_limit") or 0) < 4 * 1024 ** 3
    mapped = any("1" in ((s.get("environment") or {}).get("OLLAMA_EMBED_MAPPED"), (s.get("environment") or {}).get("RAG_RESEARCH_COMPACT")) for s in services.values())
    # Measured: 60 to 180 MB were left. In one of two tests the chat model could not be loaded in 4 of 6 starts, and Standard answers failed.
    return ["Advice: set OLLAMA_EMBED_MAPPED=1 in .env.staging. With less than 4 GB for Ollama the chat model may not start without it."] if small and not mapped else []


def rendered():
    result = subprocess.run(["docker", "compose", *FILES, "config", "--format", "json"], capture_output=True, text=True, cwd=ROOT)
    if result.returncode:
        raise SystemExit(result.stderr.strip() or "Docker Compose could not read the files.")
    return json.loads(result.stdout)


def manifest(config):
    """What another deployment of the same Python code has to provide. Names only, never values."""
    services, order = config["services"], []
    for folder in sorted((ROOT / "backend").rglob("migrations")):
        steps = [p.stem for p in sorted(folder.glob("[0-9]*.py"))]
        if steps:
            order.append(dict(app=folder.parent.name, count=len(steps), latest=steps[-1]))
    application = services["backend"]
    rules = importlib.util.spec_from_file_location("rbac_policy", ROOT / "backend/core/rbac_policy.py")
    policy = importlib.util.module_from_spec(rules)
    rules.loader.exec_module(policy)
    decision = (ROOT / "docs/operations/RELEASE-DECISION.md").read_text("utf-8")
    settings = re.findall(r"^\| `([A-Z_]+)`(?:[^|]*)\| ([^|]+) \|", (ROOT / "docs/ADVANCED-AI-ENGINEERING.md").read_text("utf-8"), re.M)
    return dict(
        schema=1, note="Generated by deploy/staging/prepare.py manifest. Describes this repository only; no other repository was read or changed.",
        commit=subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip(),
        images={n: s.get("image") or "built from this repository" for n, s in sorted(services.items())},
        environment=sorted(application.get("environment") or {}), secrets=sorted(config.get("secrets", {})),
        volumes=sorted(config.get("volumes", {})), database="PostgreSQL 16 with pgvector", migrations=order,
        migration_command="python manage.py migrate --noinput", feature_defaults={name: value.strip().strip("`") for name, value in settings},
        memory_limits_mb={n: int(s["mem_limit"]) // 1024 ** 2 for n, s in sorted(services.items()) if s.get("mem_limit")},
        interfaces=dict(
            api={route: row["methods"] for route, row in sorted(policy.ROUTES.items())}, roles=policy.ROLES,
            identity=dict(protocol="OpenID Connect, RS256 access tokens", claims=["sub", "iss", "aud", "exp", "iat", "realm_access.roles"]),
            health=["api/health/live/", "api/health/ready/"], background="Celery worker with beat, one process",
            billing="none: plans, payments and renewals belong to Cedar"),
        release_blockers={place: re.findall(r"^- \[ \] (.+)$", re.sub(r"\[([^\]\n]{2,})\]\([^)]*\)", r"\1", decision).split(f"## Open before {place}", 1)[1].split("\n## ", 1)[0], re.M)
                          for place in ("private staging", "public production")},
        published_ports=sorted(f"{n}:{p['published']}/{p.get('protocol', 'tcp')}" for n, s in services.items() for p in s.get("ports", [])))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("setup").add_argument("host", type=str.lower)
    actions.add_parser("check")
    actions.add_parser("manifest")
    args = parser.parse_args()
    if args.action == "setup":
        return setup(args.host)
    if args.action == "manifest":
        return print(json.dumps(manifest(rendered()), indent=2))
    config = rendered()
    found = problems(config)
    print(*advice(config), sep="\n", end="\n" if advice(config) else "")
    print("\n".join(found) or "The configuration follows the rules for a public server. Nothing was started.")
    raise SystemExit(bool(found))


if __name__ == "__main__":
    main()
