"""Back up a self-hosted stack, check a backup, and restore it into an EMPTY stack. Standard library, Docker Compose and gpg.

    python3 scripts/operations/backup.py create  FOLDER --passphrase-file FILE -- docker compose --env-file ... -f ...
    python3 scripts/operations/backup.py verify  FOLDER --passphrase-file FILE
    python3 scripts/operations/backup.py restore FOLDER --passphrase-file FILE -- docker compose --env-file ... -f ...

Covers both databases (documents, passages, vectors, conversations, runs, usage, audit history, accounts and roles) and the
private files. Does NOT cover the secrets folder, .env files, models, Redis or certificates: keep the first two separately.

Everything is encrypted before it reaches the disk. "create" stops the services that write and starts them again, also after
an error. "restore" refuses a stack that already holds tables or files, and never deletes anything.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WRITERS = ("gateway", "backend", "celery-worker", "keycloak")
DATABASES = ("ragdb", "keycloak")
FILES = {**{f"{name}.dump.gpg": name for name in DATABASES}, "media.tar.gpg": "media"}
MEDIA = "/var/lib/rag/media"
KEYS = 'export DJANGO_SECRET_KEY="$(cat /run/secrets/django_secret_key)" POSTGRES_PASSWORD="$(cat /run/secrets/postgres_password)"; exec "$@"'


class Problem(SystemExit):
    pass


def digest(path):
    found = hashlib.sha256()
    with path.open("rb") as source:
        while block := source.read(1 << 20):
            found.update(block)
    return found.hexdigest()


class Stack:
    def __init__(self, command):
        if not command:
            raise Problem('Give the Compose command of the stack after "--".')
        self.command = command

    def words(self, *words):
        return [*self.command, *words]

    def __call__(self, *words, check=True):
        done = subprocess.run(self.words(*words), capture_output=True, text=True)
        if check and done.returncode:
            raise Problem(f"{' '.join(words[:3])} failed: {done.stderr.strip()[-400:]}")
        return done.stdout.strip()

    def sql(self, database, query):
        return self("exec", "-T", "db", "psql", "-U", "raguser", "-d", database, "-AtXc", query)


def gpg(passphrase, home, *words):
    return ["gpg", "--homedir", home, "--batch", "--yes", "--pinentry-mode", "loopback", "--passphrase-file", str(passphrase), *words]


def pipe(first, second, target=None):
    """first | second > target. Both have to succeed."""
    with open(target, "xb") if target else open(os.devnull, "wb") as out, tempfile.TemporaryFile() as said:
        a = subprocess.Popen(first, stdout=subprocess.PIPE, stderr=said, stdin=subprocess.DEVNULL)
        b = subprocess.Popen(second, stdin=a.stdout, stdout=out, stderr=said)
        a.stdout.close()
        codes = b.wait(), a.wait()
        if any(codes):
            said.seek(0)
            raise Problem(f"Stopped: {said.read()[-400:].decode(errors='replace').strip()}")


def counts(stack):
    """Rows per table. Names of tables and numbers, nothing else."""
    query = "select string_agg(format('select %L, count(*) from %I', tablename, tablename), ' union all ') from pg_tables where schemaname = 'public'"
    inner = stack.sql("ragdb", query)
    return dict((line.split("|")[0], int(line.split("|")[1])) for line in stack.sql("ragdb", inner).splitlines()) if inner else {}


def create(folder, passphrase, home, stack):
    began = time.time()
    try:
        folder.mkdir(mode=0o700, parents=True)
    except FileExistsError:
        raise Problem("This folder already exists. Choose a new one, so no backup is overwritten.") from None
    running = [s for s in stack("ps", "--services", "--status", "running").splitlines() if s in WRITERS]
    if "db" not in stack("ps", "--services", "--status", "running").splitlines():
        raise Problem("The database of this stack is not running.")
    try:
        if running:
            stack("stop", *running)
        stopped = time.time()
        for name in DATABASES:
            pipe(stack.words("exec", "-T", "db", "pg_dump", "-U", "raguser", "-Fc", name), gpg(passphrase, home, "--symmetric", "--cipher-algo", "AES256"), folder / f"{name}.dump.gpg")
        pipe(stack.words("run", "--rm", "--no-deps", "-T", "backend", "tar", "-cf", "-", "-C", MEDIA, "."), gpg(passphrase, home, "--symmetric", "--cipher-algo", "AES256"), folder / "media.tar.gpg")
        files = int(stack("run", "--rm", "--no-deps", "-T", "backend", "sh", "-c", f"find {MEDIA} -type f | wc -l"))
        manifest = dict(format=1, taken=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stopped)), sha256={n: digest(folder / n) for n in FILES}, rows=counts(stack), media_files=files)
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", "utf-8")
    finally:
        if running:
            stack("up", "-d", "--no-deps", "--wait", *[s for s in ("keycloak", "backend", "celery-worker", "gateway") if s in running])
    print(f"Saved {len(manifest['rows'])} tables and {files} files, as of {manifest['taken']}. People could not work for {time.time() - stopped:.0f} seconds, {time.time() - began:.0f} in total.")


def verify(folder, passphrase, home):
    """Every file unchanged, readable with this passphrase and complete. Returns the manifest."""
    try:
        manifest = json.loads((folder / "manifest.json").read_text("utf-8"))
        wrong = [n for n in FILES if digest(folder / n) != manifest["sha256"][n]]
    except (OSError, ValueError, KeyError) as error:
        raise Problem(f"This is not a complete backup: {type(error).__name__}") from None
    if wrong:
        raise Problem("Changed or damaged, do not use: " + ", ".join(wrong))
    for name in FILES:
        done = subprocess.run(gpg(passphrase, home, "--decrypt", str(folder / name)), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if done.returncode:
            raise Problem(f"{name} cannot be opened. Wrong passphrase?")
    return manifest


def restore(folder, passphrase, home, stack):
    manifest, began = verify(folder, passphrase, home), time.time()     # Before anything in the stack is touched.
    if active := [s for s in stack("ps", "--services", "--status", "running").splitlines() if s in WRITERS]:
        raise Problem(f"Refused: {', '.join(active)} run in this stack. Restore only into a new, empty one.")
    stack("up", "-d", "--wait", "db")
    for name in DATABASES:
        if stack.sql(name, "select count(*) from pg_tables where schemaname = 'public'") != "0":
            raise Problem(f"Refused: the database {name} of this stack is not empty. Nothing was changed.")
    if stack("run", "--rm", "--no-deps", "-T", "backend", "sh", "-c", f"find {MEDIA} -type f | head -1"):
        raise Problem("Refused: this stack already has private files. Nothing was changed.")
    for name in DATABASES:
        pipe(gpg(passphrase, home, "--decrypt", str(folder / f"{name}.dump.gpg")), stack.words("exec", "-T", "db", "pg_restore", "-U", "raguser", "--exit-on-error", "--single-transaction", "-d", name))
    pipe(gpg(passphrase, home, "--decrypt", str(folder / "media.tar.gpg")), stack.words("run", "--rm", "--no-deps", "-T", "backend", "tar", "-xf", "-", "-C", MEDIA))
    if counts(stack) != manifest["rows"]:
        raise Problem("The restored tables do not have the saved numbers of rows. Do not start this stack.")
    stack("run", "--rm", "--no-deps", "-T", "migrate", "python", "manage.py", "migrate", "--noinput")
    print(stack("run", "--rm", "--no-deps", "-T", "migrate", "python", "manage.py", "check_restore"))
    stack("run", "--rm", "--no-deps", "-T", "migrate", "python", "manage.py", "access", "--forget-all")  # A role removed since must not start work.
    print(f"Restored the state of {manifest['taken']} in {time.time() - began:.0f} seconds. Nobody's stored role counts until they sign in again. Start the stack, then check it as two people.")


def main(given=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("create", "verify", "restore"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--passphrase-file", type=Path, required=True, help="A file with a long passphrase. Keep a copy somewhere else")
    given = list(given or ())
    split = given.index("--") if "--" in given else len(given)
    args, compose = parser.parse_args(given[:split]), given[split + 1:]
    if not args.passphrase_file.is_file() or len(args.passphrase_file.read_text().strip()) < 16:
        raise Problem("The passphrase file needs at least 16 characters.")
    with tempfile.TemporaryDirectory() as home:
        if args.action == "verify":
            manifest = verify(args.folder, args.passphrase_file, home)
            print(f"Complete and readable: {len(manifest['rows'])} tables and {manifest['media_files']} files, as of {manifest['taken']}.")
        elif args.action == "create":
            create(args.folder, args.passphrase_file, home, Stack(compose))
        else:
            restore(args.folder, args.passphrase_file, home, Stack(compose))


if __name__ == "__main__":
    main(sys.argv[1:])
