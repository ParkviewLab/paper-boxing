# SPDX-FileCopyrightText: 2026 Gary Frattarola <garyf@parkviewlab.ai>
#
# SPDX-License-Identifier: MIT OR Apache-2.0

"""The port 80 site (docs/architecture.md, "The port 80 site").

One site may also be served at the root of port 80. The pick is a relative
symbolic link, `<data_dir>/port-80-site`, beside `sites/` and outside it,
which the site server's second server block uses as its `root`. The link
points at `sites/<slug>` while a site is picked, and at `sites` while none
is, so that port 80 then lists every site as the site server's own port
does. It is the only record of the pick, read back with `readlink`, and the
one symbolic link the backend writes; `storage.py`'s refusal of links inside
`sites/` is untouched.

A change replaces the link in one step: a new link is made under a
per-request temporary name and renamed over the old one, which is atomic on
Linux, so nginx sees the old target or the new one. The link is one file for
the whole stack, so changes take a lock of their own, the pick lock. A path
that also needs a site's lock (setting the pick, deleting a site) takes the
pick lock first and the site's lock second, always in that order.

With the feature off (`PAPER_BOXING_PORT_80_SITE=false`), the backend
removes the link at start-up, so the second server block answers 404, and
refuses every change.
"""

from __future__ import annotations

import asyncio
import logging
import os
import secrets
import stat
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from paper_boxing.backend.db import Database
from paper_boxing.backend.storage import SiteLocks
from paper_boxing.common.errors import ApiError
from paper_boxing.common.naming import validate_slug
from paper_boxing.common.routes import PORT_80_DISABLED_MESSAGE
from paper_boxing.common.schema import ErrorCode, Port80Site

logger = logging.getLogger(__name__)

SITES = "sites"


class Port80:
    """The pick of the port 80 site, kept as the link at `link`, which sits in the data directory beside
    `sites/`."""

    def __init__(
        self, link: Path, staging_dir: Path, *, enabled: bool, db: Database, locks: SiteLocks
    ) -> None:
        self._link = link
        self._staging_dir = staging_dir
        self._enabled = enabled
        self._db = db
        self._site_locks = locks
        self._lock = asyncio.Lock()

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def link(self) -> Path:
        return self._link

    # ---- reading ----

    def _target(self) -> str | None:
        """The link's target as written, or None when there is no link (or something else is there)."""
        try:
            if not stat.S_ISLNK(os.lstat(self._link).st_mode):
                return None
            return os.readlink(self._link)
        except (FileNotFoundError, NotADirectoryError):
            return None

    def picked(self) -> str | None:
        """The slug of the picked site, or None when none is picked or the feature is off."""
        if not self._enabled:
            return None
        target = self._target()
        if target is None or not target.startswith(f"{SITES}/"):
            return None
        slug = target[len(SITES) + 1 :]
        try:
            validate_slug(slug)
        except ValueError:
            return None
        return slug

    def state(self) -> Port80Site:
        return Port80Site(enabled=self._enabled, slug=self.picked())

    # ---- writing ----

    def _point_at(self, target: str) -> None:
        """Replace the link with one to `target`, relative to the data directory, in one rename. The new link
        is made in staging, on the same filesystem, so a crash before the rename leaves it where start-up
        clears it; its target, written as text, resolves from wherever the link ends up."""
        temporary = self._staging_dir / f"{self._link.name}.{secrets.token_hex(4)}.tmp"
        os.symlink(target, temporary)
        try:
            os.replace(temporary, self._link)
        except BaseException:
            with suppress(OSError):
                temporary.unlink()
            raise

    def _refuse_if_disabled(self) -> None:
        if not self._enabled:
            raise ApiError(409, ErrorCode.FEATURE_DISABLED, PORT_80_DISABLED_MESSAGE)

    @asynccontextmanager
    async def hold(self) -> AsyncIterator[None]:
        """The pick lock. A caller that also needs a site's lock takes this one first."""
        async with self._lock:
            yield

    async def set(self, slug: str) -> Port80Site:
        """Pick `slug`, which must be an existing site: under the pick lock, then the site's lock."""
        self._refuse_if_disabled()
        async with self._lock, self._site_locks.hold(slug):
            if self._db.site_by_slug(slug) is None:
                raise ApiError(404, ErrorCode.NOT_FOUND, f"no site {slug!r}")
            self._point_at(f"{SITES}/{slug}")
        return self.state()

    async def clear(self) -> Port80Site:
        """Clear the pick: port 80 then lists every site."""
        self._refuse_if_disabled()
        async with self._lock:
            self._point_at(SITES)
        return self.state()

    def forget_if_picked(self, slug: str) -> None:
        """Called with the pick lock held, while a site is deleted: clear the pick if it is that site."""
        if self.picked() == slug:
            self._point_at(SITES)
            logger.info("port 80 site cleared: site=%s is being deleted", slug)

    # ---- start-up ----

    def reconcile(self) -> None:
        """Bring the link to a valid state at start-up, logging what changed.

        On: a link to an existing site, or the cleared link to `sites`; anything else that is a
        link (dangling, elsewhere), or no link at all, becomes the cleared link. Off: the link is
        removed. Something at the link's path that is not a link is never removed; it is logged,
        and port 80 then serves whatever it is.
        """
        try:
            mode = os.lstat(self._link).st_mode
        except (FileNotFoundError, NotADirectoryError):
            mode = None
        if mode is not None and not stat.S_ISLNK(mode):
            logger.error(
                "%s exists and is not a symbolic link; it is left alone, and the port 80 site cannot be changed",
                self._link,
            )
            return
        if not self._enabled:
            if mode is not None:
                self._link.unlink()
                logger.info("port 80 site disabled: removed %s", self._link)
            return
        target = self._target()
        if target == SITES:
            return
        slug = self.picked()
        if slug is not None and self._db.site_by_slug(slug) is not None:
            return
        self._point_at(SITES)
        if target is None:
            logger.info("port 80 site: created %s -> %s (nothing picked)", self._link, SITES)
        else:
            logger.warning("port 80 site: %s pointed at %r, not a site; cleared", self._link, target)
