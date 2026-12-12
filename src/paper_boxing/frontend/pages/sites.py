# SPDX-FileCopyrightText: 2026 Gary Frattarola <garyf@parkviewlab.ai>
#
# SPDX-License-Identifier: MIT OR Apache-2.0

"""`/`: the sites. Create one, copy or open its public address, open its page,
pick the port 80 site, and delete it after typing its slug back.

Each card has a "Port 80" check box while the backend runs with the port 80
site enabled. The boxes act as radio buttons: checking one makes that site the
port 80 site and the list redraws with the others unchecked; unchecking the
checked one clears the pick, and port 80 then lists every site."""

from __future__ import annotations

from nicegui import ui

from paper_boxing.common.client import BackendError
from paper_boxing.common.naming import slug_from_name
from paper_boxing.common.routes import site_url
from paper_boxing.common.schema import Site
from paper_boxing.frontend import auth, backend, layout


async def page() -> None:
    token = auth.session_token()
    client = backend.client()
    public_sites_url = backend.config().public_sites_url

    with layout.frame("Sites"):
        with ui.card().classes("w-full"):
            ui.label("Create a site").classes("text-lg")
            ui.label(
                "The site\u2019s address will be based on the display name. Once created, this address can\u2019t be changed."
            ).classes("text-grey-7")
            with ui.row().classes("items-center gap-3 w-full"):
                name = ui.input("Display name").props("outlined dense").classes("grow").mark("site-name")
                preview = ui.label().classes("font-mono text-grey-7").mark("slug-preview")
                ui.button("Create", icon="add", on_click=lambda: create()).mark("create-site")

            def show_preview() -> None:
                text = (name.value or "").strip()
                if not text:
                    preview.text = ""
                    return
                try:
                    preview.text = f"/{slug_from_name(text)}/"
                except ValueError:
                    preview.text = "no slug can be derived from that name"

            name.on_value_change(show_preview)

            async def create() -> None:
                text = (name.value or "").strip()
                if not text:
                    ui.notify("Enter a display name for the site.", type="warning")
                    return
                try:
                    site = await client.create_site(token, text)
                except BackendError as e:
                    layout.report_error(e)
                    return
                name.value = ""
                ui.notify(f"Site '{site.name}' created at /{site.slug}/", type="positive")
                await site_list.refresh()

        @ui.refreshable
        async def site_list() -> None:
            try:
                sites = await client.list_sites(token)
                port_80_enabled = (await client.get_port_80_site(token)).enabled
            except BackendError as e:
                layout.report_error(e)
                return
            if not sites:
                ui.label("No sites yet.").classes("text-grey-7").mark("no-sites")
                return
            for site in sites:
                site_row(site, port_80_enabled=port_80_enabled)

        async def pick_port_80(site: Site, checked: bool) -> None:
            if checked == site.port_80:
                return  # the redraw setting the box, not a click
            try:
                if checked:
                    await client.set_port_80_site(token, site.slug)
                    ui.notify(f"'{site.name}' is now also served on port 80", type="positive")
                else:
                    await client.clear_port_80_site(token)
                    ui.notify("No site on port 80; port 80 now lists every site", type="positive")
            except BackendError as e:
                layout.report_error(e)
            await site_list.refresh()

        def site_row(site: Site, *, port_80_enabled: bool) -> None:
            url = site_url(public_sites_url, site.slug)
            with (
                ui.card().classes("w-full").mark("site-row", f"site-{site.slug}"),
                ui.row().classes("items-center justify-between w-full"),
            ):
                with ui.column().classes("gap-1"):
                    ui.link(site.name, f"/sites/{site.slug}").classes("text-lg no-underline")
                    with ui.row().classes("items-center gap-2"):
                        ui.link(url, url, new_tab=True).classes("font-mono text-sm")
                        ui.button(
                            icon="content_copy", on_click=lambda: layout.copy_to_clipboard(url, "URL")
                        ).props("flat dense round").tooltip("Copy the address").mark("copy-url")
                    ui.label(
                        f"{site.file_count} files, {layout.human_bytes(site.bytes)}, "
                        f"created {layout.when(site.created_at)}"
                    ).classes("text-sm text-grey-7")
                with ui.row().classes("items-center gap-2"):
                    if port_80_enabled:
                        ui.checkbox(
                            "Port 80",
                            value=site.port_80,
                            on_change=lambda e: pick_port_80(site, bool(e.value)),
                        ).tooltip("Also serve this site at the root of port 80; one site at a time").mark(
                            "port-80", f"port-80-{site.slug}"
                        )
                    ui.button(
                        "Open", icon="open_in_new", on_click=lambda: ui.navigate.to(url, new_tab=True)
                    ).props("flat no-caps")
                    ui.button(
                        "Manage", icon="folder", on_click=lambda: ui.navigate.to(f"/sites/{site.slug}")
                    ).props("flat no-caps")
                    ui.button(
                        "Delete", icon="delete", color="negative", on_click=lambda: confirm_delete(site)
                    ).props("flat no-caps").mark("delete-site")

        async def confirm_delete(site: Site) -> None:
            with layout.confirmation(
                f"Delete the site '{site.name}' and every file in it?",
                "This cannot be undone. Type the site's slug to confirm:",
            ) as dialog:
                ui.label(site.slug).classes("font-mono")
                typed = (
                    ui.input("Slug").props("outlined dense autofocus").classes("w-full").mark("confirm-slug")
                )
                layout.confirmation_buttons(
                    dialog, "Delete site", lambda: dialog.submit(typed.value or ""), "confirm-delete-site"
                )
            confirm = await dialog
            dialog.delete()
            if confirm is None:
                return
            try:
                await client.delete_site(token, site.slug, confirm=confirm.strip())
            except BackendError as e:
                layout.report_error(e)
                return
            ui.notify(f"Site '{site.name}' deleted", type="positive")
            await site_list.refresh()

        await site_list()
