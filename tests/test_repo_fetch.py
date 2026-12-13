"""Fetching and unpacking a repository for the readiness page: strict, capped, never executes."""

import io
import zipfile

import httpx
import pytest

from readiness.project import check_repo
from ui import repo_fetch as F


def make_zip(files: dict[str, str], extra=None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
        if extra:
            extra(z)
    return buf.getvalue()


@pytest.mark.parametrize("text,expected", [
    ("https://github.com/owner/repo", ("owner", "repo")),
    ("github.com/owner/repo.git", ("owner", "repo")),
    ("https://github.com/owner/repo/tree/main/src", ("owner", "repo")),
    ("owner/my-repo_1.x", ("owner", "my-repo_1.x")),
])
def test_accepts_github_links(text, expected):
    assert F.parse_repo(text) == expected


@pytest.mark.parametrize("text", [
    "", "https://evil.example/owner/repo", "https://github.com.evil.com/a/b",
    "http://localhost:8000/a/b", "file:///etc/passwd", "owner", "../..", "a/b/c", "https://github.com/owner",
])
def test_refuses_everything_else(text):
    with pytest.raises(F.RepoError):
        F.parse_repo(text)


def test_extracts_and_checks_a_repo(tmp_path):
    z = make_zip({"proj-main/Dockerfile": "FROM python:latest\nCMD python app.py\n",
                  "proj-main/app.py": "print('hi')\n"})
    root = F.extract_zip(z, tmp_path)
    assert root.name == "proj-main"
    rules = {f.rule for f in check_repo(root).findings}
    assert any(r.startswith("DF") for r in rules)


def test_refuses_path_escape(tmp_path):
    z = make_zip({"proj/ok.txt": "x", "../../evil.txt": "x"})
    with pytest.raises(F.RepoError):
        F.extract_zip(z, tmp_path / "out")
    assert not (tmp_path / "evil.txt").exists()


def test_skips_symlinks(tmp_path):
    def add_link(z):
        info = zipfile.ZipInfo("proj/link")
        info.external_attr = (0o120777 << 16)
        z.writestr(info, "/etc/passwd")
    root = F.extract_zip(make_zip({"proj/a.txt": "x"}, add_link), tmp_path)
    assert (root / "a.txt").exists() and not (root / "link").exists()


def test_too_many_files(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "MAX_FILES", 3)
    z = make_zip({f"p/f{i}.txt": "x" for i in range(5)})
    with pytest.raises(F.RepoError):
        F.extract_zip(z, tmp_path)


def test_bad_zip(tmp_path):
    with pytest.raises(F.RepoError):
        F.extract_zip(b"not a zip", tmp_path)


def client_for(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_not_found_message():
    c = client_for(lambda req: httpx.Response(404))
    with pytest.raises(F.RepoError, match="not found"):
        F.download_zip("o", "r", c)


def test_download_size_cap(monkeypatch):
    monkeypatch.setattr(F, "MAX_ZIP_BYTES", 10)
    c = client_for(lambda req: httpx.Response(200, content=b"x" * 100))
    with pytest.raises(F.RepoError, match="too large"):
        F.download_zip("o", "r", c)


def test_fetch_repo_end_to_end():
    z = make_zip({"r-main/Dockerfile": "FROM python:3.12\nUSER app\nHEALTHCHECK CMD true\n"})
    seen = []

    def handler(req):
        seen.append(str(req.url))
        return httpx.Response(200, content=z)

    name, root = F.fetch_repo("https://github.com/o/r", client_for(handler))
    assert name == "o/r" and (root / "Dockerfile").exists()
    assert seen == ["https://codeload.github.com/o/r/zip/HEAD"]
