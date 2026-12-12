# SPDX-FileCopyrightText: 2026 Gary Frattarola <garyf@parkviewlab.ai>
#
# SPDX-License-Identifier: MIT OR Apache-2.0

"""The port 80 site, against both implementations of the contract: reading,
picking, swapping and clearing the pick; `port_80` on every site; deleting the
picked site; an unknown site; and the refusal while the feature is off."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from paper_boxing.common.fake_backend import create_fake_backend
from tests._backend_helpers import ADMIN, backend_app, backend_config
from tests.contract.conftest import Actors, bearer

URL = "/api/v1/port-80-site"


def _site(api: TestClient, session: str, name: str) -> str:
    resp = api.post("/api/v1/sites", json={"name": name}, headers=bearer(session))
    assert resp.status_code == 201, resp.text
    return resp.json()["slug"]


def _flags(api: TestClient, session: str) -> dict[str, bool]:
    resp = api.get("/api/v1/sites", headers=bearer(session))
    assert resp.status_code == 200, resp.text
    return {s["slug"]: s["port_80"] for s in resp.json()["sites"]}


def test_nothing_is_picked_at_first(api: TestClient, actors: Actors) -> None:
    resp = api.get(URL, headers=bearer(actors.read_only))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"enabled": True, "slug": None}


def test_pick_swap_and_clear(api: TestClient, actors: Actors) -> None:
    s = actors.session
    alpha, beta = _site(api, s, "Alpha"), _site(api, s, "Beta")

    resp = api.put(URL, json={"slug": alpha}, headers=bearer(actors.read_write))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"enabled": True, "slug": alpha}
    assert _flags(api, s) == {alpha: True, beta: False}
    assert api.get(f"/api/v1/sites/{alpha}", headers=bearer(s)).json()["port_80"] is True

    resp = api.put(URL, json={"slug": beta}, headers=bearer(s))
    assert resp.json() == {"enabled": True, "slug": beta}
    assert _flags(api, s) == {alpha: False, beta: True}

    resp = api.delete(URL, headers=bearer(actors.read_write))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"enabled": True, "slug": None}
    assert _flags(api, s) == {alpha: False, beta: False}


def test_clearing_when_nothing_is_picked_is_harmless(api: TestClient, actors: Actors) -> None:
    resp = api.delete(URL, headers=bearer(actors.session))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"enabled": True, "slug": None}


@pytest.mark.parametrize("slug", ["no-such-site", "Not A Slug", "../etc"])
def test_an_unknown_site_is_not_found(api: TestClient, actors: Actors, slug: str) -> None:
    resp = api.put(URL, json={"slug": slug}, headers=bearer(actors.session))
    assert resp.status_code == 404, resp.text
    assert resp.json()["error"]["code"] == "not_found"
    assert api.get(URL, headers=bearer(actors.session)).json()["slug"] is None


def test_deleting_the_picked_site_clears_the_pick(api: TestClient, actors: Actors) -> None:
    s = actors.session
    alpha, beta = _site(api, s, "Alpha"), _site(api, s, "Beta")
    assert api.put(URL, json={"slug": alpha}, headers=bearer(s)).status_code == 200
    assert api.delete(f"/api/v1/sites/{beta}", params={"confirm": beta}, headers=bearer(s)).status_code == 204
    assert api.get(URL, headers=bearer(s)).json()["slug"] == alpha
    assert (
        api.delete(f"/api/v1/sites/{alpha}", params={"confirm": alpha}, headers=bearer(s)).status_code == 204
    )
    assert api.get(URL, headers=bearer(s)).json() == {"enabled": True, "slug": None}


@pytest.fixture(params=["fake", "real"])
def disabled(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[TestClient]:
    """A backend running with PAPER_BOXING_PORT_80_SITE=false."""
    if request.param == "fake":
        app = create_fake_backend(admin=ADMIN, port_80_site=False)
    else:
        app = backend_app(backend_config(tmp_path / "data", port_80_site=False))
    with TestClient(app, base_url="http://localhost") as client:
        yield client


def test_while_disabled_changes_are_refused(disabled: TestClient) -> None:
    login = disabled.post("/api/v1/auth/login", json={"username": ADMIN[0], "password": ADMIN[1]})
    s = login.json()["token"]
    slug = _site(disabled, s, "Alpha")

    resp = disabled.get(URL, headers=bearer(s))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"enabled": False, "slug": None}
    for resp in (
        disabled.put(URL, json={"slug": slug}, headers=bearer(s)),
        disabled.put(URL, json={"slug": "no-such-site"}, headers=bearer(s)),
        disabled.delete(URL, headers=bearer(s)),
    ):
        assert resp.status_code == 409, resp.text
        assert resp.json()["error"]["code"] == "feature_disabled"
        assert "PAPER_BOXING_PORT_80_SITE" in resp.json()["error"]["message"]
    assert _flags(disabled, s) == {slug: False}
