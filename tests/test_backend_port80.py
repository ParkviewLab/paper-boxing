# SPDX-FileCopyrightText: 2026 Gary Frattarola <garyf@parkviewlab.ai>
#
# SPDX-License-Identifier: MIT OR Apache-2.0

"""The port 80 site's link on disk (backend/port80.py): what start-up makes of
it in each state it may be found in, what a pick and a clear write, and that
the link stays relative and leaves no temporary file behind."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests._backend_helpers import backend_app, backend_config, bearer, create_site, login

URL = "/api/v1/port-80-site"


def _client(data: Path, *, enabled: bool = True) -> TestClient:
    return TestClient(backend_app(backend_config(data, port_80_site=enabled)), base_url="http://localhost")


def _link(data: Path) -> Path:
    return data / "port-80-site"


def _leftovers(data: Path) -> list[str]:
    return sorted(p.name for p in data.iterdir() if p.name.endswith(".tmp"))


def test_a_fresh_start_creates_the_cleared_link(tmp_path: Path) -> None:
    data = tmp_path / "data"
    with _client(data):
        assert os.readlink(_link(data)) == "sites"
        assert _link(data).resolve() == (data / "sites").resolve()


def test_a_pick_points_the_link_at_the_site_and_a_clear_points_it_back(tmp_path: Path) -> None:
    data = tmp_path / "data"
    with _client(data) as c:
        s = login(c)
        slug = create_site(c, s, "Alpha")
        assert c.put(URL, json={"slug": slug}, headers=bearer(s)).status_code == 200
        assert os.readlink(_link(data)) == f"sites/{slug}"
        assert c.delete(URL, headers=bearer(s)).status_code == 200
        assert os.readlink(_link(data)) == "sites"
        assert _leftovers(data) == []


def test_a_temporary_link_left_by_a_crash_is_cleared_at_start_up(tmp_path: Path) -> None:
    data = tmp_path / "data"
    (data / "staging").mkdir(parents=True)
    os.symlink("sites/gone", data / "staging" / "port-80-site.deadbeef.tmp")
    with _client(data):
        assert list((data / "staging").iterdir()) == []
        assert os.readlink(_link(data)) == "sites"


def test_the_pick_survives_a_restart(tmp_path: Path) -> None:
    data = tmp_path / "data"
    with _client(data) as c:
        s = login(c)
        slug = create_site(c, s, "Alpha")
        assert c.put(URL, json={"slug": slug}, headers=bearer(s)).status_code == 200
    with _client(data) as c:
        assert c.get(URL, headers=bearer(login(c))).json() == {"enabled": True, "slug": slug}
        assert os.readlink(_link(data)) == f"sites/{slug}"


@pytest.mark.parametrize("target", ["sites/gone", "/etc", "elsewhere", "sites/Not A Slug"])
def test_start_up_clears_a_link_that_is_not_a_site(tmp_path: Path, target: str) -> None:
    data = tmp_path / "data"
    data.mkdir()
    os.symlink(target, _link(data))
    with _client(data) as c:
        assert os.readlink(_link(data)) == "sites"
        assert c.get(URL, headers=bearer(login(c))).json()["slug"] is None


def test_start_up_leaves_something_that_is_not_a_link_alone(tmp_path: Path) -> None:
    data = tmp_path / "data"
    (data / "port-80-site").mkdir(parents=True)
    (data / "port-80-site" / "keep.txt").write_text("mine")
    with _client(data) as c:
        assert (data / "port-80-site" / "keep.txt").read_text() == "mine"
        assert c.get(URL, headers=bearer(login(c))).json()["slug"] is None


def test_a_disabled_start_removes_the_link(tmp_path: Path) -> None:
    data = tmp_path / "data"
    with _client(data) as c:
        s = login(c)
        slug = create_site(c, s, "Alpha")
        assert c.put(URL, json={"slug": slug}, headers=bearer(s)).status_code == 200
    with _client(data, enabled=False) as c:
        assert not os.path.lexists(_link(data))
        assert c.get(URL, headers=bearer(login(c))).json() == {"enabled": False, "slug": None}


def test_deleting_the_picked_site_points_the_link_back(tmp_path: Path) -> None:
    data = tmp_path / "data"
    with _client(data) as c:
        s = login(c)
        slug = create_site(c, s, "Alpha")
        assert c.put(URL, json={"slug": slug}, headers=bearer(s)).status_code == 200
        resp = c.delete(f"/api/v1/sites/{slug}", params={"confirm": slug}, headers=bearer(s))
        assert resp.status_code == 204
        assert os.readlink(_link(data)) == "sites"


def test_the_link_is_not_listed_among_the_sites(tmp_path: Path) -> None:
    data = tmp_path / "data"
    with _client(data) as c:
        s = login(c)
        create_site(c, s, "Alpha")
        assert [x["slug"] for x in c.get("/api/v1/sites", headers=bearer(s)).json()["sites"]] == ["alpha"]
        assert sorted(p.name for p in (data / "sites").iterdir()) == ["alpha"]
