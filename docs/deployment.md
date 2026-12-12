<!--
SPDX-FileCopyrightText: 2026 Gary Frattarola <garyf@parkviewlab.ai>

SPDX-License-Identifier: MIT OR Apache-2.0
-->

# Deployment

How to run the paper-boxing stack, with `docker compose` or as a Portainer stack, and how to build its images from a checkout. It is written for any reader of the public repository and names no private host or secret: `<host>` stands for the name or address at which your LAN reaches the Docker host, `<token>` for an agent token you created, `<project>` for the compose project or Portainer stack name, and `lab-host.local` is the placeholder for a concrete host name where an example needs one; substitute your own. An integration tier brings a stack built from this tree up on every pull request and exercises the behaviour the examples below show. The compose file, its inline nginx configuration included, runs as a Portainer CE 2.45 stack created from the file through Portainer's API; the editor and repository routes below have not been walked through as written.

The deployment model, stated plainly (the README says the same): a home lab's private LAN, plain HTTP, no TLS, no lockout after failed sign-ins. Passwords and tokens travel unencrypted between a browser or an agent and the stack. Do not expose the ports to the internet.

## The four services

The four services, their images, ports and roles are the README's table ([`../README.md`](../README.md#status)). The three paper-boxing images are built from one commit by the `Release` workflow; their tags and platforms are in the README's [Releasing](../README.md#releasing). A deployment names one version for the whole stack; the frontend and the MCP server are clients of the backend's API and are only tested against the backend of the same version, so mixing versions is not supported. Each image listens inside the container on the same number it publishes (35843, 35840, 35842), so the port mappings are same-number; nginx listens on 80 inside, published as 35841, and on 8080 inside, published as 80, for the port 80 site ([Port 80](#port-80)).

All state lives in one volume, mounted at `/data` in the backend and read-only in the site server: `sites/<slug>/...` is the served tree, `staging/` holds uploads in progress (on the same filesystem, so a finished upload moves into place by rename), and `paper-boxing.sqlite3` holds accounts, sessions, tokens, site metadata and an index of the files, and `port-80-site`, a symbolic link, records the port 80 site ([Port 80](#port-80)). The MCP server holds no state of its own. The frontend holds no files and no database; its one state is the per-browser session store (see [Running with docker compose](#running-with-docker-compose)).

## Building the images

One `Dockerfile`, three targets. From a checkout:

```bash
docker build --target backend  -t paper-boxing-backend  .
docker build --target frontend -t paper-boxing-frontend .
docker build --target mcp      -t paper-boxing-mcp      .
```

The three targets share the base stage (the uv image with `pyproject.toml` and `uv.lock` copied in) and uv's download cache, which is mounted into each build; their dependency layers differ, because each target installs a different extra. The same build runs through compose with the override the integration tier uses, which tags the images `paper-boxing-<service>:local` so that a pulled image is never shadowed, and starts the stack from them with the tier's settings:

```bash
docker compose -f docker-compose.yml -f tests/integration/compose.build.yml \
  --env-file tests/integration/integration.env up -d --build --wait
```

`--wait` returns once every container with a health check is healthy; the same arguments with `build` in place of `up -d --build --wait` build the images without starting anything. `PAPER_BOXING_INTEGRATION=1 uv run pytest -m integration -q` then runs the integration tier against that stack, at `127.0.0.1` unless `PAPER_BOXING_INTEGRATION_HOST` names another host or address, and `down -v` with the same `-f` and `--env-file` arguments removes it, volume included. The values in `integration.env` are for that stack only.

## The compose file, service by service

[`docker-compose.yml`](../docker-compose.yml) is a copy-and-edit example. Every operator setting is a `${...}` variable read from a `.env` file beside the compose file, or from the stack's environment in Portainer, so the file itself is used unchanged. Two variables are secrets and have no default: compose refuses to start until they are set. [`.env.example`](../.env.example) lists every variable the compose file reads; the README's Configuration tables give every variable the services read, with its default.

| Variable | Read by | Secret | What it is |
|---|---|---|---|
| `PAPER_BOXING_PUBLIC_SITES_URL` | backend, frontend, mcp | no | the site server as people and links reach it, `http://<host>:35841`; every site's URL is built from it, so it is part of every link placed elsewhere and does not change afterwards. Unset, the file's placeholder `http://CHANGE-ME:35841` is used and the UI shows unusable links |
| `PAPER_BOXING_ADMIN_USERNAME` | backend | no | the first account, created at the first start only when no account exists, under the rules of any account (`POST /api/v1/users` in [`api.md`](api.md#routes)) |
| `PAPER_BOXING_ADMIN_PASSWORD` | backend | yes, required | its password, under the same rules as any account's ([`api.md`](api.md#routes)). Ignored once any account exists, so it may be removed from the stack after the first sign-in |
| `PAPER_BOXING_MAX_UPLOAD_MB` | backend | no | the size cap of one uploaded file, in MiB |
| `PAPER_BOXING_SESSION_DAYS` | backend | no | the sliding expiry of a UI session, in days |
| `PAPER_BOXING_PORT_80_SITE` | backend | no | `true` by default: one site, picked in the UI or by an agent, is also served at the root of port 80. `false` turns the feature off: no check boxes, every change through the routes and the tools is refused as `409 feature_disabled`, and port 80 answers 404. It does not free port 80; for that, delete the `"80:8080"` line under the `sites` service's `ports` as well |
| `PAPER_BOXING_STORAGE_SECRET` | frontend | yes, required | a long random string that signs the per-browser session cookie; `openssl rand -hex 32` makes one. Changing it signs everyone out |
| `PAPER_BOXING_MCP_MAX_FILE_MB` | mcp | no | the largest file a tool call carries, in MiB; larger files go through the REST API |
| `PAPER_BOXING_MCP_ALLOWED_HOSTS` | mcp | no | the `Host` values with which agents connect, comma-separated; `<host>:*` matches any port. A request with another Host gets 421 (DNS-rebinding protection). The file's default keeps `localhost` and `127.0.0.1` (not `[::1]`, which the code default includes) and adds a `CHANGE-ME:35842` placeholder |
| `PAPER_BOXING_MCP_ALLOWED_ORIGINS` | mcp | no | browser origins allowed on `/mcp` and for CORS; empty keeps the loopback defaults. Only a browser-based MCP client sends an Origin; Claude Code and other non-browser clients send none and pass |

Two settings are fixed in the file because they describe the stack itself: `PAPER_BOXING_DATA_DIR=/data` in the backend, and `PAPER_BOXING_BACKEND_URL=http://backend:35843` in the frontend and the MCP server, which reach the backend by its service name on the compose network. The backend's port is published as well, so that an agent can `PUT` a file larger than the MCP cap straight to the REST API with the same token; nothing else needs it from outside. `PAPER_BOXING_MCP_ENABLE_TRANSPORT_SECURITY` (in the README's table, default `true`) is not passed by the compose file, so the stack always validates `Host` and `Origin`; turning it off means adding the variable to the `mcp` service's environment.

`backend` publishes 35843 and mounts the data volume at `/data`. `frontend` publishes 35840 and `mcp` 35842, and both are started once the backend is healthy (`depends_on` with `condition: service_healthy`). The health checks are `HEALTHCHECK` instructions in the Dockerfile, one per image, each probing its own `/health` every 15 seconds; `depends_on` waits on the backend's. A container is healthy at its first successful probe, a few seconds after it starts; its start period (10 seconds for the backend and the MCP server, 15 for the frontend) is the window in which a failed probe does not count against the three retries, not a delay before health. `sites` publishes 35841, and 80 for the port 80 site (8080 inside the container), and has no health check; `ps` shows it as `Up`. The three Python services also carry `extra_hosts: host.docker.internal:host-gateway`, which resolves `host.docker.internal` inside each container to the Docker host on Linux, where Docker does not provide the name as Docker Desktop does.

The data volume is a named volume, `paper-boxing-data`, by default; Docker names it `<project>_paper-boxing-data`, where the project is the directory holding the compose file, or the stack's name in Portainer, and `docker volume ls` shows it. It survives `docker compose down`; only `down -v` deletes it. The bind-mount alternative is in the file as a comment: a host directory (`mkdir -p /srv/paper-boxing`) in place of the named volume in the backend's `volumes` and, read-only, in the site server's. Its files can be browsed and backed up from the host; they appear root-owned there, because the containers run as root.

### The nginx configuration

`sites` is a stock `nginx:stable-alpine` whose configuration is inline in the compose file, as a Compose `configs` entry with `content` mounted at `/etc/nginx/conf.d/default.conf`; so the stack is one file that can be pasted into Portainer's editor. Inline `content` was introduced in Docker Compose 2.23.1 (the [Compose file reference for `configs`](https://docs.docker.com/reference/compose-file/configs/) says so under `content`); in Portainer, what counts is the Compose that Portainer bundles for its stack deployer, not the `docker compose` on the host. If a Portainer rejects the file for that reason, fall back to a file on the host: write the whole `content` (the `map { ... }` block and the `server { ... }` block after it) to `/srv/paper-boxing/nginx-default.conf` with a single `$` wherever the compose file writes `$$` (`$server_port`, `$site_root`, `$uri`; the doubling is compose's escaping and does not apply to a plain file), remove the `configs:` block from the `sites` service and the top-level `configs:` section, and add `- /srv/paper-boxing/nginx-default.conf:/etc/nginx/conf.d/default.conf:ro` to the `sites` service's `volumes`. The whole data volume is mounted read-only and `root` points at its `sites/` tree on 80 inside the container, and on 8080 at the `port-80-site` link into that tree, so nothing beside that tree (the database, the staging area) is reachable over HTTP, and the mount works on every Docker version (a volume `subpath` would need Docker 26). The root of the site server itself, `http://<host>:35841/`, is the `sites/` folder, and `autoindex` lists the site folders there too. The site server has no authentication: anyone who can reach port 35841 can list every site and read every file, and anyone who can reach port 80 reads the port 80 site, or every site while none is picked; that is the accepted model for a private LAN, stated here as the northstar asks. Whoever wants port 35841's root closed adds `location = / { if ($server_port = 80) { return 404; } }` to the inline configuration (written `$$server_port` there), which leaves port 80's root, the port 80 site's page, open; nothing can be uploaded at the root to hide the listing, because the root is not a site.

What the directives do: `index index.html` serves a site's or a folder's `index.html` at its address; `autoindex on` (with `autoindex_exact_size off` and `autoindex_localtime on`) makes nginx list a folder that has none, which is what one wants of a site of a few hand-made pages before it has an index; `try_files $uri $uri/ =404` keeps a missing path a 404; `add_header Cache-Control "no-cache"` makes a replaced file show at once (the browser revalidates through the `ETag` on every request); `types`, placed after the `include` of the stock `mime.types` in the same block so that it extends the table rather than replacing it, adds `application/javascript` for `.mjs` and `.cjs`, `application/manifest+json` for `.webmanifest`, and `text/plain; charset=utf-8` for source code, configuration, data and plain-text files (the block is the list; `tests/_site_server_types.py` is the check on it), so that the browser displays them instead of downloading them; and `location ~ "/\.?[^/.]+$"`, beside `location /` and with the same `try_files`, matches a request whose last path segment has no dot (or is a dot-file with no further dot) and answers it with its own `default_type "text/plain; charset=utf-8"`, so a file with no extension (`README`, `LICENSE`, `Makefile`, `Dockerfile`, an extensionless script, a bare `.gitignore`) displays too, whilst a folder asked for without its slash still redirects to it and is listed. The server block sets no `default_type` of its own, so an extension in no table, stock or added (`.tar.gz`, `.ttf`, `.sqlite`, `.map`), keeps nginx's stock `application/octet-stream` and downloads as before. The bytes served are unchanged by all of this; only the `Content-Type` header is. Four entries (`txt`, `ts`, `pl`, `pm`) override the stock table's `text/plain`, `video/mp2t` and `application/x-perl` on purpose, and nginx reports each as a `duplicate extension` warning at start-up, which `nginx -t` passes. Why the charset is written into the type rather than set with nginx's `charset` directive, and the cost accepted, are in [`architecture.md`](architecture.md#the-site-server). (In the compose file the `$` of `$uri`, `$server_port` and `$site_root` is written `$$`, which is how a literal dollar is spelt there.)

`absolute_redirect off` is there because nginx redirects `/<slug>` to `/<slug>/` (a folder's address needs the trailing slash), and by default it writes that redirect as an absolute URL from its own point of view: the host it was asked for and the port it listens on, which is 80 inside the container and is therefore omitted. A browser following `Location: http://<host>/<slug>/` lands on port 80 of the host, not on 35841, and so leaves the site's own address. With the directive off, the redirect is the path alone, `Location: /<slug>/`, and the browser keeps the host and port it used. The integration tier checks this on every run.

### Port 80

The `sites` service publishes `"80:8080"` beside `"35841:80"`. The one server block listens on both ports inside the container, and a `map` on the port picks its root: on 80, the `sites/` tree; on 8080, `port-80-site`, a symbolic link the backend keeps beside the tree, which points at the picked site or, while none is picked, at the tree itself ([`architecture.md`](architecture.md#the-port-80-site)). So `http://<host>/` serves the picked site at its root, or lists every site. On a host where another program holds port 80, `compose up` fails; change the host side of the line (`"8081:8080"` serves the same thing on 8081, and the feature keeps its name) or delete the line. Turning the feature off with `PAPER_BOXING_PORT_80_SITE=false` leaves the port held by Docker, answering 404; deleting the line is what frees it.

The link is replaced in one rename, and nginx resolves it on every request, so a new pick shows at once with no reload. This holds on a Docker volume, a native Linux filesystem, as the integration tier checks. Through a bind mount from a macOS folder under Docker Desktop, the first link is served and every later change answers 404; on a Mac, keep the named volume of the compose file.

## Running with docker compose

The three images are published on GHCR at each release, so `docker compose up -d` pulls them as the compose file names them (`latest`; edit the three `image:` lines to pin a version). To run a stack from this tree instead, use the integration override above, or build the images and tag them under the GHCR names (`docker tag paper-boxing-backend:local ghcr.io/parkviewlab/paper-boxing-backend:latest`, and the same for `frontend` and `mcp`).

```bash
cp .env.example .env    # then edit it: the sites URL, the admin password, the storage secret, the MCP hosts
docker compose up -d
docker compose ps
curl http://127.0.0.1:35843/health
```

A filled-in `.env`, with the placeholder host name:

```bash
PAPER_BOXING_PUBLIC_SITES_URL=http://lab-host.local:35841
PAPER_BOXING_ADMIN_USERNAME=admin
PAPER_BOXING_ADMIN_PASSWORD=<a password of at least 8 characters>
PAPER_BOXING_STORAGE_SECRET=<the output of: openssl rand -hex 32>
PAPER_BOXING_MCP_ALLOWED_HOSTS=lab-host.local:35842,localhost:*,127.0.0.1:*
```

`docker compose ps` lists the four containers. Right after `up -d` the backend is `healthy` (a few seconds in) and the frontend and the MCP server show `health: starting`, because compose returns as soon as the backend is healthy and has only just started them; each is `healthy` at its own first successful probe, a few seconds later. `paper-boxing-sites` is `Up` (it has no health check). `/health` on 35843, 35840 and 35842 answers `{"ok": true, "version": "X.Y.Z", "uptime_seconds": ...}`, one version for the three. At the first start the backend's log records the port 80 site's link and the first account, and every start records the settings it runs under:

```bash
docker compose logs backend
# paper-boxing-backend  | INFO: port 80 site: created /data/port-80-site -> sites (nothing picked)
# paper-boxing-backend  | INFO: created the first account user=admin from the admin variables
# paper-boxing-backend  | INFO:     paper-boxing-backend vX.Y.Z ready (data_dir=/data, public_sites_url=http://lab-host.local:35841, max_upload_mb=200, session_days=14, port_80_site=on)
```

Open `http://<host>:35840/`, sign in with the admin pair, and create the accounts and tokens you need. To stop and start the stack without touching anything, `docker compose stop` and `docker compose start`. `docker compose down` removes the containers and the network and keeps the volume; `docker compose down -v` deletes the volume too, every site and account with it.

To upgrade, change the three image tags in the compose file to the new version (or keep `latest`), then `docker compose pull && docker compose up -d`. Compose re-creates the containers whose image changed; the volume and everything in it stay. Upgrading to 0.5.0 or later from an earlier version also means taking the new compose file's `sites` service and its nginx configuration ([Port 80](#port-80)): the `"80:8080"` line under `ports`, and the `map` and second `listen` in the `configs` content. The port line alone publishes a port on which nothing listens, and the new images with the old file show the Port 80 check boxes while nothing answers on port 80; set `PAPER_BOXING_PORT_80_SITE=false` to keep the old file. With the new file, on a host where another program, a reverse proxy for one, already holds port 80, the `sites` container then does not start, and every site's own address on 35841 goes down with it, until the line's host port is changed or the line is deleted. The frontend keeps its per-browser sessions in NiceGUI's store inside the container (`.nicegui/` under the working directory, `/app`), so after an update everyone signs in again; to keep sessions across a re-created container, mount a directory into the frontend and point `NICEGUI_STORAGE_PATH` at it (the compose file does neither). Agent tokens live in the database and keep working.

## Running in Portainer

The compose file is written for Portainer's stacks: it uses no build step, no host paths unless you choose the bind mount, and reads every operator setting from the environment.

Create the stack, named for instance `paper-boxing`, in one of two ways. From the web editor, paste `docker-compose.yml` as it is, and pin a version by editing the three `image:` lines to the same `X.Y.Z` tag if you do not want `latest`. From the repository, give `https://github.com/ParkviewLab/paper-boxing` with the reference of a release tag (`refs/tags/vX.Y.Z`) and the compose path `docker-compose.yml`; the file at that tag names `latest`, so a stack from the repository follows the newest release at each re-deploy, which is what `latest` is for; the compose file stays the one at the reference, so an update that changes the file, as 0.5.0 does, also moves the reference to the new tag.

Enter the variables from `.env.example` as the stack's environment variables, one per name: `PAPER_BOXING_PUBLIC_SITES_URL`, `PAPER_BOXING_ADMIN_USERNAME`, `PAPER_BOXING_ADMIN_PASSWORD`, `PAPER_BOXING_STORAGE_SECRET` and `PAPER_BOXING_MCP_ALLOWED_HOSTS`, with the values shown above. The two secrets stay in Portainer's stack environment and appear nowhere in the repository; the two without a default in the compose file (the admin password and the storage secret) make the deployment fail with a clear message from compose if they are missing.

Deploy. The four containers appear under the stack with their fixed names (`paper-boxing-backend`, `-frontend`, `-mcp`, `-sites`) and health states; the backend goes healthy first, the frontend and the MCP server within their start periods. On the first start the backend creates `sites/`, `staging/` and the `port-80-site` link in the volume and the first account from the admin variables, and its log says so (`created the first account user=admin from the admin variables`). Open `http://<host>:35840/`: the sign-in page asks for the username and the password; sign in with the admin pair, and the top bar offers Sites, Tokens, Users and Account. Create the other accounts under Users, and change the admin password under Account if it was ever written anywhere. The admin variables are ignored from then on, so they may be removed from the stack's environment; a later re-deploy does not need them, because an account exists.

To update to a new version, change the three tags in the stack's editor (or keep `latest`), and update the stack with the option that pulls the images again; updating to 0.5.0 from an earlier version also replaces the stack's compose file with the new one ([Port 80](#port-80)); Portainer re-creates the containers, the volume stays, and everyone signs in to the UI again. Logs are each container's log view in Portainer, or `docker compose logs backend` on the host; the backend logs every authenticated call with the account and the token that made it (`route=upload_file user=admin token=tok_... type=agent via=mcp scope=read_write`), and never a password or a token secret. Health is the containers' health states and `GET /health` on 35840, 35842 and 35843, which return `{ok, version, uptime_seconds}`; the site server has no health endpoint, and any site's address answering is its check.

## Creating an agent token and connecting an MCP client

Sign in to the UI and open Tokens. Under "Create a token", give it a name (for example the agent and the machine it runs on), choose its scope, and press "Create token". The scopes are the handbook's tiers: `read_only` lists and downloads, `read_write` adds creating a site, uploading, and setting or clearing the port 80 site, `remove_destructive` adds every delete. A dialog shows the secret once, with a copy button; it is stored only as a hash, so copy it before pressing Done. The token belongs to the account that created it, does not expire, and lives until revoked on the same page, where every account's tokens are listed and any account may revoke any of them.

For Claude Code, the token goes in the `Authorization` header of a Streamable-HTTP server:

```bash
claude mcp add --transport http paper-boxing http://<host>:35842/mcp --header "Authorization: Bearer <token>"
claude mcp list        # lists the server with its connection state, Connected
claude mcp get paper-boxing
claude mcp remove paper-boxing
```

`claude mcp add` stores the server in the local configuration of the current project, which `claude mcp get` reports; `claude mcp list` connects to it and shows whether it is reachable. The agent then sees the tools its scope allows: three for `read_only`, seven for `read_write`, ten for `remove_destructive`.

Any Streamable-HTTP MCP client connects the same way: the endpoint is `http://<host>:35842/mcp`, the method is `POST`, and every request carries `Authorization: Bearer <token>`, the `initialize` handshake included. This is the handshake with curl; the answer is a server-sent event carrying the JSON-RPC result:

```bash
curl -s -X POST http://<host>:35842/mcp \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"0"}}}'
# event: message
# data: {"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2025-06-18","capabilities":{"experimental":{},"tools":{"listChanged":false}},"serverInfo":{"name":"paper-boxing-mcp","version":"X.Y.Z"}}}
```

The MCP server confirms the token with the backend on every request and accepts agent tokens only: a UI session token is refused with `403 wrong_token_type`, an unknown or revoked one with `401 unauthorized`. A tool call carries a file of up to `PAPER_BOXING_MCP_MAX_FILE_MB`; for a larger file the refusal names the REST route, `PUT` or `GET /api/v1/sites/{slug}/files/{path}`, which the same agent token uses on the backend's published port, `http://<host>:35843`.

## Backing up and restoring `/data`

The volume holds four things, and they are backed up differently. `port-80-site` is the link that records the port 80 site; the backup below leaves it out, so a restore on the same host keeps the pick when the restored database has that site, and a restore on a new host has nothing picked until a site is picked again. `sites/` is plain files: archive it as it is. `staging/` holds uploads in progress and is emptied at every start: skip it. `paper-boxing.sqlite3` is a SQLite database in WAL mode, and while the backend runs its recent writes sit in `paper-boxing.sqlite3-wal` beside it; copying the file alone, or the pair mid-write, gives a copy that may be inconsistent or that misses the newest tokens and sites. SQLite's own backup command writes a consistent snapshot of the database while it is in use, and that is the copy to keep.

The backend image has no `sqlite3` binary, so run the backup from a throwaway Alpine container that mounts the volume and a host directory; the stack keeps running meanwhile. Confirm the volume's name with `docker volume ls` first: `docker run -v <name>:/data` creates an empty volume under a mistyped name and says nothing.

```bash
docker run --rm -v <project>_paper-boxing-data:/data -v "$PWD":/backup alpine:3 sh -c \
  'apk add --no-cache sqlite >/dev/null && sqlite3 /data/paper-boxing.sqlite3 ".backup /backup/paper-boxing.sqlite3" && tar -C /data -czf /backup/sites.tgz sites'
```

The result is `paper-boxing.sqlite3` and `sites.tgz` in the current directory. With the host's `sqlite3`, `sqlite3 paper-boxing.sqlite3 'pragma integrity_check; select slug from sites;'` confirms the copy is a whole database and names the sites it knows. With the bind-mount alternative, the same two commands run on the host directory directly, `sqlite3` permitting; the point stands either way: the database is copied through `.backup`, never as a file while the backend runs.

To restore, on the same host or a new one: stop the backend, with `docker compose stop backend` or by stopping the whole stack, put the two things back, and start it again. The block below stops the stack, the safer of the two: with the backend alone stopped, the frontend and the MCP server keep answering, with errors, against a database that is being replaced. The volume name is the one `docker volume ls` showed for the backup. Remove the old database with its `-wal` and `-shm` files before copying the backup in, so that a stale write-ahead log is not applied to the restored file:

```bash
docker compose stop
docker run --rm -v <project>_paper-boxing-data:/data -v "$PWD":/backup alpine:3 sh -c \
  'rm -rf /data/sites /data/paper-boxing.sqlite3 /data/paper-boxing.sqlite3-wal /data/paper-boxing.sqlite3-shm && tar -C /data -xzf /backup/sites.tgz && cp /backup/paper-boxing.sqlite3 /data/paper-boxing.sqlite3'
docker compose start
```

On a new host, deploy the stack first so that the volume exists, then restore into it; the account in the restored database replaces the one the first start created, so sign in with the backed-up password, not the one in the new stack's environment. After the restore every site is served again at its old address, and the API lists it.

What the `files` table in the database means for a restore: it is an index of the served tree (size, modification time and sha256 per file), kept by every upload and deletion and used for the file counts and sizes the UI shows, and it is reconciled against the disk whenever a folder is listed. A file whose size or modification time no longer matches its row (an archive restores modification times to the second, so this is the normal case after a restore) is hashed again and its row rewritten; a row whose file is gone is dropped; a file that is on disk without a row is indexed. So the database and the `sites/` archive need not be from the same instant: after a restore the index catches up folder by folder as sites are opened, and a site's counts may be a little stale until then. The one thing that must be restored together is the pair itself: a site folder under `sites/` without its row in the database is not a site, the API does not list it, and a new site with that slug is refused (`409 site_exists`) until the folder is removed; a row without its folder is a site with no files.

## Troubleshooting

- A `421` from the MCP server, code `forbidden`, message `the Host '<host>:35842' is not in PAPER_BOXING_MCP_ALLOWED_HOSTS; add the host and port agents connect with (DNS-rebinding protection)`: the host name or address the client used is missing from the allowlist. Add `<host>:35842` (or `<host>:*`) to `PAPER_BOXING_MCP_ALLOWED_HOSTS` and update the stack; the MCP server restarts with the new list.
- A `403` from the MCP server with code `forbidden` and a message naming `PAPER_BOXING_MCP_ALLOWED_ORIGINS`: a browser-based client sent an `Origin` outside the allowlist. Add the origin. A non-browser client never meets this.
- A `403` with code `wrong_token_type`: the token is a UI session token; the MCP server takes agent tokens only. Create one under Tokens.
- A `401` with code `unauthorized` (and a `WWW-Authenticate: Bearer` header): no token was sent, or the token is unknown or revoked. The message says which.
- A `400` from the MCP server with code `bad_request` and the message `the Content-Type of a POST to /mcp must be application/json`: the request carried another content type. An MCP client sends `application/json`; a hand-written `curl` needs the header, as in the handshake above.
- A `413` from the MCP server with code `payload_too_large`: the request's declared `Content-Length` is above the endpoint's body limit, which the message states in bytes ([`api.md`](api.md#conventions) gives the formula). The file goes through the REST API instead, as described under the agent token above.
- A `503` with code `backend_unreachable` from the MCP server: the backend is down or unreachable on the compose network; the MCP server itself is up, and `/health` on 35842 says so. Check `docker compose ps` and `docker compose logs backend`. Once the backend answers again the MCP server recovers on its own, without a restart.
- A link to a site loses the port, `http://<host>/<slug>/` instead of `http://<host>:35841/<slug>/`: nginx wrote the redirect from `/<slug>` to `/<slug>/` as an absolute URL, because `absolute_redirect off` is missing from its configuration (see above). With the directive, `curl -i http://<host>:35841/<slug>` answers `301` with `Location: /<slug>/`.
- Site URLs shown by the UI point at `CHANGE-ME` or at the wrong host: `PAPER_BOXING_PUBLIC_SITES_URL` is unset or wrong. It must be the address people use, not the container's.
- A `507` with code `insufficient_storage` from the backend: the data volume is full or over quota. Nothing was half-written, and the old file, where there was one, is whole; free space and upload again.
- A source, configuration or text file, or a file with no extension, downloads instead of displaying in the browser, and `curl -I http://<host>:35841/<slug>/<file>` answers `Content-Type: application/octet-stream`: the stack runs an older nginx configuration, from before the text types were added. Bring the deployment's compose file up to this repository's and redeploy the `sites` service; `docker exec paper-boxing-sites nginx -T | grep -F 'default_type "text/plain'` prints `default_type "text/plain; charset=utf-8";` once, from the extensionless location, once the configuration is current, and nothing before (the stock `nginx.conf`'s own `default_type application/octet-stream` does not match the pattern). A file whose extension is in no table (`.tar.gz`, `.ttf`, `.sqlite`, `.map`) answering `application/octet-stream` is not this: that is the stock default, kept so that such a file downloads.
- Portainer rejects the compose file at `configs`: the Compose it bundles is older than 2.23.1, which introduced inline `content`. Use the bind-mounted file described under the nginx configuration: the whole `content` written to `/srv/paper-boxing/nginx-default.conf` as the nginx configuration section above describes (the `map` block and the `server` block, with a single `$` wherever the compose file writes `$$`), the `configs:` block removed from the `sites` service and the top-level `configs:` section removed, and `- /srv/paper-boxing/nginx-default.conf:/etc/nginx/conf.d/default.conf:ro` added to the `sites` service's `volumes`.
- The stack does not start and compose says `required variable PAPER_BOXING_ADMIN_PASSWORD is missing a value` (or `PAPER_BOXING_STORAGE_SECRET`): the variable is unset in `.env` or in the stack's environment; both are required and have no default.
- The frontend exits at start with a message about `PAPER_BOXING_STORAGE_SECRET`: it was started outside compose without the variable. Set it.
- The backend exits at start with a message about `PAPER_BOXING_ADMIN_USERNAME` or `PAPER_BOXING_ADMIN_PASSWORD`: no account exists yet and the pair does not meet the rules of an account (`POST /api/v1/users` in [`api.md`](api.md#routes)). Fix the variables and update the stack; once an account exists the pair is ignored. With the pair unset instead, which the compose file prevents (it supplies a username and requires the password), the backend starts, logs the warning `no account exists and PAPER_BOXING_ADMIN_USERNAME / PAPER_BOXING_ADMIN_PASSWORD are unset; nobody can sign in until they are set and the service restarted`, and does what the warning says.
- Everyone is asked to sign in again after an update: expected. The frontend keeps its per-browser sessions in the container, not in the volume; `NICEGUI_STORAGE_PATH` on a mounted directory keeps them (see [Running with docker compose](#running-with-docker-compose)). Agent tokens are unaffected.

---
<sub>© 2026 Gary Frattarola · Licensed under [MIT](../LICENSE-MIT) OR [Apache-2.0](../LICENSE-APACHE) · part of [ParkviewLab](https://github.com/ParkviewLab)</sub>
