"""Read-only source providers. Each lists files and reads one; neither can write."""
import base64
import hashlib
import ipaddress
import os
import re
import socket
import stat
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlsplit

import requests

from config.secret_manager import _read_secret

SUFFIXES = (".pdf", ".docx", ".txt", ".md", ".csv", ".xlsx", ".png", ".jpg", ".jpeg")
MAX_FILE = 10 * 1024 * 1024
MAX_ENTRIES = 5000
MAX_DEPTH = 12
MAX_PAGES = 100


class SourceError(Exception):
    """code is shown to the owner; it never holds a path, address or reply text."""
    retry, denied, wait = False, False, None

    def __init__(self, code, wait=None):
        super().__init__(code)
        self.code, self.wait = code, wait


class Denied(SourceError):
    denied = True


class Temporary(SourceError):
    retry = True


@dataclass
class Entry:
    id: str
    version: str
    size: int


@dataclass
class Listing:
    entries: list
    complete: bool = True
    state: dict = field(default_factory=dict)
    unchanged: bool = False


def _supported(name):
    return Path(name).suffix.lower() in SUFFIXES and not any(p.startswith(".") for p in name.split("/")) and len(name) <= 500


class Folder:
    """Files below one directory. Links are never followed, at any level."""

    def __init__(self, source):
        self.root = source["path"]

    def _directory(self):
        try:
            return os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except PermissionError:
            raise Denied("access_denied") from None
        except OSError:
            raise Temporary("source_unavailable") from None

    def list(self, state):
        entries, complete, waiting = [], True, [("", self._directory(), 0)]
        try:
            while waiting:
                prefix, handle, depth = waiting.pop()
                try:
                    with os.scandir(handle) as found:
                        for item in sorted(found, key=lambda i: i.name):
                            name = prefix + item.name
                            if item.is_symlink() or item.name.startswith("."):
                                continue
                            if item.is_dir(follow_symlinks=False):
                                if depth >= MAX_DEPTH:
                                    complete = False
                                    continue
                                try:
                                    waiting.append((name + "/", os.open(item.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=handle), depth + 1))
                                except OSError:
                                    complete = False
                            elif item.is_file(follow_symlinks=False) and _supported(name):
                                if len(entries) >= MAX_ENTRIES:
                                    return Listing(entries, complete=False)
                                info = item.stat(follow_symlinks=False)
                                entries.append(Entry(name, f"{info.st_size}-{info.st_mtime_ns}", info.st_size))
                except OSError:
                    complete = False
                finally:
                    os.close(handle)
        finally:
            for _, handle, _ in waiting:
                os.close(handle)
        return Listing(sorted(entries, key=lambda e: e.id), complete)

    def read(self, entry):
        parts = entry.id.split("/")
        if any(p in ("", ".", "..") or "\x00" in p for p in parts):
            raise SourceError("invalid_name")
        handle = self._directory()
        try:
            for part in parts[:-1]:
                deeper = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=handle)
                os.close(handle)
                handle = deeper
            opened = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=handle)
            with os.fdopen(opened, "rb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise SourceError("not_a_file")
                return stream.read(MAX_FILE + 1)
        except PermissionError:
            raise SourceError("file_denied") from None
        except OSError:
            raise SourceError("file_unavailable") from None
        finally:
            os.close(handle)


class Repository:
    """One branch of one Git repository, through the GitHub REST format (also used by GitHub Enterprise and Gitea)."""

    def __init__(self, source):
        self.base = source["url"].rstrip("/")
        address = urlsplit(self.base)
        if (address.scheme != "https" and not source.get("private_network") or address.scheme not in ("http", "https") or address.username
                or address.query or address.fragment or not address.hostname or not re.fullmatch(r"[\w.-]+/[\w.-]+", source["repository"])
                or ".." in source["repository"]):
            raise SourceError("source_misconfigured")
        self.host, self.port = address.hostname, address.port or (443 if address.scheme == "https" else 80)
        self.private, self.repository, self.branch = bool(source.get("private_network")), source["repository"], source["branch"]
        self.token = _read_secret(source["secret"]) if source.get("secret") else ""
        if source.get("secret") and not self.token:
            raise SourceError("credential_missing")

    def _check_address(self):
        """An administrator's address must not lead to this machine, its network or a cloud's metadata service by accident."""
        try:
            found = {ipaddress.ip_address(row[4][0].split("%")[0]) for row in socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)}
        except (OSError, ValueError):
            raise Temporary("source_unavailable") from None
        for ip in found:
            if ip.is_link_local or ip.is_multicast or ip.is_unspecified or not (ip.is_global or self.private):
                raise SourceError("address_not_allowed")

    def _get(self, path, state=None):
        self._check_address()
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "rag-workspace"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if state:
            headers["If-None-Match"] = state
        try:
            with requests.get(f"{self.base}/repos/{self.repository}/{path}", headers=headers, timeout=(5, 20), allow_redirects=False, stream=True) as reply:
                code = reply.status_code
                wait = reply.headers.get("Retry-After", "")
                wait = min(int(wait), 3600) if wait.isdigit() else None
                if code == 304:
                    return None, state
                if code == 429 or code == 403 and (wait or reply.headers.get("X-RateLimit-Remaining") == "0"):
                    raise Temporary("source_busy", wait)
                if code in (401, 403, 404):
                    raise Denied("access_denied")
                if 300 <= code < 400:
                    raise SourceError("redirect_refused")
                if code >= 500:
                    raise Temporary("source_unavailable", wait)
                if code != 200:
                    raise SourceError("source_error")
                body = b""
                for part in reply.iter_content(65536):
                    body += part
                    if len(body) > 2 * MAX_FILE:
                        raise SourceError("reply_too_large")
                import json
                return json.loads(body), reply.headers.get("ETag", "")
        except requests.RequestException:
            raise Temporary("source_unavailable") from None
        except ValueError:
            raise Temporary("source_error") from None

    def list(self, state):
        data, tag = self._get(f"git/trees/{quote(self.branch, safe='')}?recursive=1", state.get("etag"))
        if data is None:
            return Listing([], unchanged=True, state=state)
        try:
            commit, rows, page = str(data["sha"]) if "sha" in data else "", list(data["tree"]), 1
            if commit and commit == state.get("commit"):
                return Listing([], unchanged=True, state=state)
            # Gitea sends long listings in pages. Asking by commit keeps them from one moment even if someone pushes meanwhile.
            while data.get("truncated") and "page" in data and re.fullmatch(r"[0-9a-f]{40,64}", commit) and page < MAX_PAGES and data["tree"]:
                page += 1
                data, _ = self._get(f"git/trees/{commit}?recursive=1&page={page}")
                rows += data["tree"]
            files = [Entry(r["path"], r["sha"], int(r.get("size", 0))) for r in rows
                     if r["type"] == "blob" and r["mode"] in ("100644", "100755") and re.fullmatch(r"[0-9a-f]{40,64}", r["sha"]) and _supported(r["path"])
                     and not any(p in ("", ".", "..") for p in r["path"].split("/"))]
            complete = data.get("truncated") is False and len(files) <= MAX_ENTRIES
        except (KeyError, TypeError, ValueError):
            raise Temporary("source_error") from None
        return Listing(sorted(files, key=lambda e: e.id)[:MAX_ENTRIES], complete, {"etag": tag, "commit": commit} if complete else {})

    def read(self, entry):
        data, _ = self._get(f"git/blobs/{entry.version}")
        try:
            content = base64.b64decode(data["content"], validate=False)
        except (KeyError, TypeError, ValueError):
            raise Temporary("source_error") from None
        if len(entry.version) == 40 and hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest() != entry.version:
            raise Temporary("content_mismatch")
        return content


PROVIDERS = {"folder": Folder, "repository": Repository}


def connect(source):
    return PROVIDERS[source["kind"]](source)
