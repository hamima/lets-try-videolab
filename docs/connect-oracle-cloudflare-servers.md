# Connecting & Deploying: Oracle Cloud Backend ↔ Cloudflare Frontend

This is the practical, "how do I actually get to and redeploy each piece" reference for the live setup. For the reasoning behind each choice and first-time setup from scratch, see `docs/deployment-oracle-cloud.md` (backend) and `docs/cloudflare-pages-deploy.md` (frontend) — this doc assumes both already exist and documents how they're wired together and how to operate them day to day.

## Architecture at a glance

```
Browser
  │
  ├── https://app.videolife.app  ──────────────▶  Cloudflare Worker (static assets)
  │                                                project "try-videolab"
  │                                                serves frontend/dist (Vite build)
  │
  └── https://api.videolife.app  ──────────────▶  Cloudflare Tunnel (cloudflared)
                                                       │
                                                       ▼
                                          Oracle Cloud VM (Ampere A1, Always Free)
                                          └── docker compose
                                              └── vidlife-backend-1 (FastAPI/uvicorn)
                                                  listening on localhost:8081
```

Nothing inbound is open on the VM for the backend — `cloudflared` makes an *outbound* connection from the VM to Cloudflare's edge, so `api.videolife.app` reaches the container without any Oracle security-list ingress rule for port 8081. The frontend is a separate, independently-deployed static site; the two are connected only logically, via `VITE_API_URL` (frontend → backend) and `ALLOWED_ORIGINS` (backend's CORS allowlist for the frontend's origin).

## Backend — Oracle Cloud VM

### Connecting

```bash
ssh oracle-vidlife
```

This relies on an SSH config alias (`~/.ssh/config`):

```
Host oracle-vidlife
    HostName 158.101.221.192
    User ubuntu
    IdentityFile ~/.ssh/oracle-vidlife
    IdentitiesOnly yes
```

Connecting to the bare IP (`ssh 158.101.221.192` or `ssh ubuntu@158.101.221.192` without the alias) will not pick up the right key/user automatically — always use the `oracle-vidlife` alias.

### Where things live on the VM

- Repo checkout: `/home/ubuntu/VidLife`
- Compose file: `/home/ubuntu/VidLife/docker-compose.yml` → builds `backend/Dockerfile`, runs as container `vidlife-backend-1`, maps `8081:8081`
- Persistent data (workspace runs, `settings.json`): named Docker volume `vidlife-data`, mounted at `/data` (`DATA_DIR` env var) — survives rebuilds, not touched by `docker compose up -d --build`
- App config: `/home/ubuntu/VidLife/.env` (`GOOGLE_CLIENT_ID`, `ALLOWED_ORIGINS`, pipeline API keys)

Current live values worth knowing (non-secret):
- `ALLOWED_ORIGINS=https://app.videolife.app`
- `GOOGLE_CLIENT_ID=454586034515-5ehlrti5a86utaev0u177mvu6r5rlcig.apps.googleusercontent.com`

Note: the VM's working tree can carry local, uncommitted edits (e.g. `backend/open_router/models.py`, `backend/tasks.py`) that mirror local dev changes synced directly rather than via `git pull` — check `git status`/`git diff` on the VM before assuming it matches `origin/main`.

### Cloudflare Tunnel (what makes `api.videolife.app` work)

- Binary: `/usr/local/bin/cloudflared`, run as a systemd service:
  - Unit file: `/etc/systemd/system/cloudflared.service`
  - `ExecStart=/usr/bin/cloudflared --no-autoupdate tunnel run --token-file /etc/cloudflared/token`
- This is a **dashboard-managed (token-based) tunnel** — there is no local `config.yml` on the VM defining ingress rules; the public hostname (`api.videolife.app`) → origin service (`http://localhost:8081`) mapping lives in the Cloudflare Zero Trust dashboard under **Networks → Tunnels**, not in a file on disk here.
- To change the tunnel's routing (e.g. point it at a different port, add another hostname), edit it in the Cloudflare dashboard, not on the VM.

Useful commands:

```bash
ssh oracle-vidlife 'systemctl status cloudflared --no-pager'   # tunnel connection health
ssh oracle-vidlife 'sudo docker ps'                             # container up/healthy?
ssh oracle-vidlife 'sudo docker logs vidlife-backend-1 --since 1h'
```

### Deploying / redeploying the backend

Normal path (when the VM's checkout tracks `origin/main` cleanly):

```bash
ssh oracle-vidlife
cd VidLife
git pull
docker compose up -d --build
```

When working from local edits not yet pushed/committed (as with the VM's locally-synced files above), copy the changed file(s) directly instead of `git pull`, then rebuild:

```bash
scp backend/open_router/models.py oracle-vidlife:/home/ubuntu/VidLife/backend/open_router/models.py
ssh oracle-vidlife 'cd VidLife && sudo docker compose up -d --build backend'
```

Either way, `docker compose up -d --build` is the full redeploy: rebuilds the image from the current checkout and recreates the container. The named volume (`vidlife-data`) is untouched. `.env` changes also require this recreate step to take effect — editing `.env` alone does nothing to an already-running container.

Verify after deploying:

```bash
curl -s https://api.videolife.app/health        # {"status":"ok"}
ssh oracle-vidlife 'sudo docker ps --filter name=vidlife-backend-1 --format "{{.Status}}"'   # "Up ... (healthy)"
```

## Frontend — Cloudflare Workers (static assets)

### What it is

- Cloudflare project name: `try-videolab` (must match `frontend/wrangler.jsonc`'s `"name"` field exactly)
- Deploy type: **Workers static assets** (the post-2026 unification of what used to be "Cloudflare Pages") — no server-side Worker script, pure static SPA served from `frontend/dist`
- Public URL: `https://app.videolife.app` (custom domain on the Workers project; the project's own `*.workers.dev` URL also still resolves)
- Config file: `frontend/wrangler.jsonc` — `assets.directory: "./dist"`, `assets.not_found_handling: "single-page-application"` (client-side routes resolve to `index.html` instead of 404ing)

### Connecting / where to make changes

There's no SSH equivalent here — "connecting" to this side means the Cloudflare dashboard (**Workers & Pages → try-videolab**) for env vars/domains, and the GitHub repo for the build trigger.

- Env vars (Settings → Variables and Secrets, Production environment):
  - `VITE_API_URL=https://api.videolife.app`
  - `VITE_GOOGLE_CLIENT_ID` (only set here if different from `frontend/.env.production`'s committed value)
- Build settings (Settings → Build): root directory `frontend`, build command `npm run build`, deploy command `npx wrangler deploy`

### Deploying / redeploying the frontend

Primary path — git push triggers it automatically:

```bash
git push origin main
```

Every push to `main` triggers a Cloudflare build (`npm run build` inside `frontend/`) and deploy (`npx wrangler deploy`) automatically — no manual step needed. Env var changes made in the dashboard do **not** retroactively apply to the last build; trigger a rebuild afterward (push an empty commit, or use the dashboard's "Retry deployment").

Manual fallback (one-off deploy without pushing, e.g. testing a local build):

```bash
cd frontend
npm run build
npx wrangler deploy
```

Verify after deploying:

```bash
curl -sI https://app.videolife.app   # HTTP/2 200, server: cloudflare
```

Also hard-load a deep route (e.g. `https://app.videolife.app/tasks`) directly — confirms `not_found_handling` is still correctly serving the SPA shell instead of a 404.

## How the two sides stay connected

| Setting | Lives in | Points at |
|---|---|---|
| `VITE_API_URL` | Cloudflare dashboard env var (frontend project) | `https://api.videolife.app` |
| `ALLOWED_ORIGINS` | Oracle VM's `.env` | `https://app.videolife.app` |
| Google OAuth authorized origin | Google Cloud Console (OAuth Client ID) | `https://app.videolife.app` |
| Cloudflare Tunnel public hostname | Cloudflare Zero Trust dashboard (not a file on the VM) | `http://localhost:8081` on the VM |

If any one of these four falls out of sync with the others (e.g. the frontend gets a new custom domain, or the backend's tunnel hostname changes), both sides need updating — not just one. The usual symptom of a mismatch is CORS errors (`ALLOWED_ORIGINS` wrong) or Google Sign-In failing before it reaches the backend at all (OAuth origin wrong).

## Troubleshooting

- **Frontend loads but all API calls fail / CORS error in console** — `ALLOWED_ORIGINS` on the VM doesn't include the frontend's exact origin, or the backend container wasn't recreated after editing `.env`. Fix, then `docker compose up -d` on the VM.
- **`https://api.videolife.app` times out or 502s** — check `systemctl status cloudflared` on the VM first (tunnel connection, not the app). If that's healthy, check `docker ps`/`docker logs vidlife-backend-1` next.
- **Backend 404s from an upstream API (e.g. OpenRouter) show up as 422s to the frontend** — check `docker logs vidlife-backend-1` for the actual upstream error; the frontend only sees the generic validation failure, not the root cause.
- **Deployed frontend doesn't reflect a recent push** — check the Cloudflare dashboard's deployment list for the project; a failed build silently leaves the previous deploy live.
- **Sign-in fails only on the deployed site, works locally** — almost always the OAuth Client ID's authorized JavaScript origins in Google Cloud Console missing `https://app.videolife.app`.
- **A request to `api.videolife.app` returns `524`** — Cloudflare's own edge timeout: it gave up waiting on the origin, not an app-level error. Any endpoint that runs long synchronous work (AI video generation, RunPod polling) will hit this if it blocks the request instead of backgrounding the work and letting the frontend poll — see the per-asset animate endpoint in `docs/asset-generation.md`/`docs/tasks-api.md` for the pattern to follow if you add another one.
- **A regenerated/re-animated file doesn't change after a retry** — check whether the `GET /tasks/files/...` response has `cf-cache-status: HIT` and a stale `Last-Modified`; Cloudflare's edge can cache these per-user workspace files by path/extension unless the backend sends `Cache-Control: private, no-store` (it does for `serve_file` as of this fix — if a new file-serving route is added, make sure it does too).
