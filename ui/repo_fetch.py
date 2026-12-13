"""Fetch a public GitHub repository as a zip and unpack it safely, so it can be checked.

Nothing from the repository is ever executed. Only github.com repositories are accepted, the
download and the unpacked size are capped, and unsafe zip entries are refused.
"""

from __future__ import annotations

import io
import re
import stat
import tempfile
import zipfile
from pathlib import Path

import httpx

MAX_ZIP_BYTES = 25_000_000
MAX_FILES = 5_000
MAX_TOTAL_BYTES = 100_000_000
MAX_FILE_BYTES = 2_000_000

_NAME = r"[A-Za-z0-9_.-]{1,100}"
_URL = re.compile(rf"^(?:https?://)?(?:www\.)?github\.com/({_NAME})/({_NAME}?)(?:\.git)?(?:/.*)?$")
_SHORT = re.compile(rf"^({_NAME})/({_NAME})$")


class RepoError(Exception):
    """A problem the person can fix, written to be shown as is."""


def parse_repo(text: str) -> tuple[str, str]:
    """Return (owner, repo) from a GitHub link or `owner/repo`. Anything else is refused."""
    text = text.strip()
    m = _URL.match(text) or _SHORT.match(text)
    if not m:
        raise RepoError("Enter a public GitHub link such as https://github.com/owner/repo")
    owner, repo = m.group(1), m.group(2).removesuffix(".git")
    if owner in {".", ".."} or repo in {".", ".."} or not repo:
        raise RepoError("That does not look like a repository link.")
    return owner, repo


def download_zip(owner: str, repo: str, client: httpx.Client | None = None) -> bytes:
    url = f"https://codeload.github.com/{owner}/{repo}/zip/HEAD"
    own = client is None
    client = client or httpx.Client(timeout=30.0, follow_redirects=True)
    try:
        with client.stream("GET", url) as r:
            if r.status_code == 404:
                raise RepoError("Repository not found. It must be public and the link must be correct.")
            if r.status_code >= 400:
                raise RepoError(f"GitHub answered with HTTP {r.status_code}. Try again in a minute.")
            data = bytearray()
            for chunk in r.iter_bytes():
                data += chunk
                if len(data) > MAX_ZIP_BYTES:
                    raise RepoError("That repository is too large for this demo (over 25 MB zipped).")
            return bytes(data)
    except httpx.HTTPError as exc:
        raise RepoError(f"Could not reach GitHub: {type(exc).__name__}.") from exc
    finally:
        if own:
            client.close()


def extract_zip(data: bytes, dest: Path) -> Path:
    """Unpack into dest and return the repository root inside it. Refuses unsafe archives."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise RepoError("GitHub did not return a valid archive.") from exc
    infos = zf.infolist()
    if len(infos) > MAX_FILES:
        raise RepoError(f"That repository has too many files for this demo (over {MAX_FILES}).")
    if sum(i.file_size for i in infos) > MAX_TOTAL_BYTES:
        raise RepoError("That repository is too large for this demo once unpacked.")
    dest = dest.resolve()
    for info in infos:
        name = info.filename
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode):
            continue  # never create links
        target = (dest / name).resolve()
        if not target.is_relative_to(dest):
            raise RepoError("The archive contains an unsafe path, so it was not unpacked.")
        if info.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif info.file_size <= MAX_FILE_BYTES:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(zf.read(info))
    roots = [p for p in dest.iterdir() if p.is_dir()]
    return roots[0] if len(roots) == 1 else dest


def fetch_repo(text: str, client: httpx.Client | None = None) -> tuple[str, Path]:
    """Download and unpack a public repo into a fresh temp folder. Returns ('owner/repo', root)."""
    owner, repo = parse_repo(text)
    data = download_zip(owner, repo, client)
    root = extract_zip(data, Path(tempfile.mkdtemp(prefix="repo-check-")))
    return f"{owner}/{repo}", root
