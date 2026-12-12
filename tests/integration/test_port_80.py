# SPDX-FileCopyrightText: 2026 Gary Frattarola <garyf@parkviewlab.ai>
#
# SPDX-License-Identifier: MIT OR Apache-2.0

"""The port 80 site through the real stack: with nothing picked, port 80 lists
every site as port 35841 does; a pick, made through the REST API, serves that
site at the root of port 80 byte for byte, with its folders and nginx's types,
while port 35841 still serves it at its own address; a new pick shows at once;
deleting the picked site and clearing the pick both bring the listing back.
The link itself is inspected in the backend container."""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Iterator

import httpx
import pytest

from paper_boxing.common.routes import build_path
from tests.integration.conftest import PORT_80, SITES, TIMEOUT, Rest, docker_exec

pytestmark = pytest.mark.integration

PAGE = b"<!doctype html><title>port 80</title><p>served at the root</p>"


def _get(url: str) -> httpx.Response:
    return httpx.get(url, timeout=TIMEOUT, follow_redirects=False)


def _set(admin: Rest, slug: str) -> None:
    resp = admin.http.put(build_path("set_port_80_site"), json={"slug": slug})
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"enabled": True, "slug": slug}


def _clear(admin: Rest) -> None:
    resp = admin.http.delete(build_path("clear_port_80_site"))
    assert resp.status_code == 200, resp.text


def _link() -> str:
    return docker_exec("readlink", "/data/port-80-site").strip()


@pytest.fixture(scope="module")
def two_sites(admin: Rest) -> Iterator[tuple[str, str]]:
    suffix = secrets.token_hex(3)
    alpha = admin.create_site(f"Port 80 A {suffix}")["slug"]
    beta = admin.create_site(f"Port 80 B {suffix}")["slug"]
    admin.upload(alpha, "index.html", PAGE)
    admin.upload(alpha, "docs/NOTES", b"plain text\n")
    admin.upload(beta, "index.html", b"<p>beta</p>")
    try:
        yield alpha, beta
    finally:
        _clear(admin)
        admin.delete_site_if_present(alpha)
        admin.delete_site_if_present(beta)


def test_with_nothing_picked_port_80_lists_every_site(admin: Rest, two_sites: tuple[str, str]) -> None:
    _clear(admin)
    assert _link() == "sites"
    alpha, beta = two_sites
    listing = _get(f"{PORT_80}/")
    assert listing.status_code == 200
    assert f'href="{alpha}/"' in listing.text and f'href="{beta}/"' in listing.text


def test_a_pick_serves_the_site_at_the_root_of_port_80(admin: Rest, two_sites: tuple[str, str]) -> None:
    alpha, _ = two_sites
    _set(admin, alpha)
    assert _link() == f"sites/{alpha}"
    root = _get(f"{PORT_80}/")
    assert root.status_code == 200
    assert hashlib.sha256(root.content).hexdigest() == hashlib.sha256(PAGE).hexdigest()
    notes = _get(f"{PORT_80}/docs/NOTES")
    assert notes.status_code == 200 and notes.headers["content-type"].startswith("text/plain")
    folder = _get(f"{PORT_80}/docs")
    assert folder.status_code == 301 and folder.headers["location"] == "/docs/"
    assert _get(f"{SITES}/{alpha}/").content == PAGE


def test_a_new_pick_shows_at_once(admin: Rest, two_sites: tuple[str, str]) -> None:
    _, beta = two_sites
    _set(admin, beta)
    assert _get(f"{PORT_80}/").content == b"<p>beta</p>"


def test_deleting_the_picked_site_brings_the_listing_back(admin: Rest, two_sites: tuple[str, str]) -> None:
    alpha, beta = two_sites
    _set(admin, beta)
    admin.delete_site(beta)
    assert _link() == "sites"
    listing = _get(f"{PORT_80}/")
    assert listing.status_code == 200 and f'href="{alpha}/"' in listing.text
