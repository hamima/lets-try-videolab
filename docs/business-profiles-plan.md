# Business Profiles & Campaign Generation

Introduce "Business Profiles" — a new per-user entity representing a customer's business (name,
address, website, Google Maps link, description, industry) that owns its own media repository
(images + videos the business uploads). Alongside this, add a second entry point to the Generate
flow — a "Campaign" tab — where the user doesn't pick a content domain at all, but instead attaches
a Business Profile and describes the occasion in free text (e.g. "Black Friday 40% off sale",
"Halloween event", "owner's 50th birthday"). The resulting video is generated for that business,
automatically pulling in the business's own uploaded photos wherever they're a good fit for a scene,
falling back to AI-generated imagery everywhere else.

Key architectural decisions made during design (see `docs/asset-generation.md`,
`docs/authentication.md`, `docs/tasks-api.md`, `backend/tasks.py` for the systems these extend):

- **Business Profile is orthogonal to the existing `domain` concept**, not a replacement. A user can
  have multiple profiles (e.g. an agency managing several client businesses). Attaching a profile to
  a run is **optional** for the classic domain-based flow (so `political`/`science`/etc. runs are
  unaffected) but **mandatory** for the new Campaign tab, since a campaign video with no business
  attached doesn't make sense.
- **Fields**: `name` (required), `address`, `website`, `google_maps_url`, `description`/tagline,
  `industry`/category (all optional) — description and industry were added beyond the original four
  because they feed directly into prompt generation.
- **Media matching is automatic**: each image the pipeline needs for a scene gets matched, via a
  Gemini call, against the business's own captioned photos before falling back to Imagen generation.
  Images are auto-captioned by Gemini vision at upload time — zero extra work for the business user.
  Videos are stored in the repo but **out of scope for matching in v1** (duration/aspect-ratio/
  re-encoding complexity deserves its own pass later).
- **The Campaign flow is implemented as a hidden internal domain** (`business_campaign`), reusing the
  entire existing step pipeline (`STEPS` in `backend/tasks.py`, the same research → story → scene
  breakdown → assets → narration → music → assembly sequence) — only the prompt *content* changes to
  write promotional/campaign material grounded in the attached business + occasion, instead of
  researching a documentary topic. This domain is never shown in the user-facing domain picker; the
  Campaign tab sets it implicitly.
- **Business Profiles get their own top-level UI section** (list page + per-profile detail page with
  a Details tab and a Media Library tab), separate from the existing admin-only `/settings` page,
  since profiles are a per-user, structured, frequently-used entity, not a global config blob.
- **Ownership/privacy**: profiles and their media are strictly private to the owning user in v1 — no
  admin cross-visibility equivalent to `OPEN_WORKSPACES` for runs. Revisit if a real need shows up.
- **Snapshotting**: a run's `pipeline_state.json` snapshots the attached profile's text fields
  (name/address/website/etc.) at the moment the run starts, so later edits to the profile don't
  retroactively change prompts already in flight for an existing run. Media items, by contrast, are
  looked up **live** from the repo at Step 7 matching time, since a business may upload new photos
  mid-run and those should be eligible.
- **Regenerate stays AI-only**: the existing `regenerate-image` endpoint (`backend/tasks.py`) keeps
  its current behavior — always a fresh Imagen/OpenRouter call from `generated.txt`, bypassing
  business-media matching. That's the user's explicit "give me something different" action; manually
  picking a specific business photo for an asset is a possible future addition to the asset editor,
  not required for this plan.
- **Campaign flow only produces short-form videos.** `backend/platform_config.py`'s `PLATFORM_CONFIG`
  splits platforms into short-form (`instagram_reels`, `tiktok`, `youtube_shorts` — vertical 9:16,
  5–90s) and long-form (`youtube` — 16:9, 2–30 min); the mirrored `frontend/src/lib/platformConfig.ts`
  defines the same split for the UI. The Campaign tab only ever offers the three short-form
  platforms — `youtube` (long-form) is not selectable in Campaign mode, and the backend rejects it
  defensively (not just a frontend restriction) when `domain == "business_campaign"`.

---

## Design and build the Business Profile data model and CRUD API

No profile-shaped storage of any kind exists today — the closest analog, `backend/settings.py`, is a
single global JSON blob gated by `auth.require_admin`. This task adds a new `profiles/` subtree
alongside each user's existing domain folders (`WORKSPACE_ROOT/<user_id>/<domain>/<run_id>/` in
`backend/tasks.py`), reusing the same per-user root rather than introducing a second one — nothing in
the backend treats every subdirectory under `WORKSPACE_ROOT/<user_id>/` as a domain (`list_runs`
looks up specific `SUPPORTED_DOMAINS` names, and the startup orphan-run migration in
`backend/workspace_migration.py` only matches a strict timestamp regex), so a sibling `profiles/`
folder is safe to add. It also means a future full-account deletion only has to remove one directory
tree (`WORKSPACE_ROOT/<user_id>/`) instead of two.

### Define storage layout and the BusinessProfile shape

Store each profile at `workspace/<user_id>/profiles/<profile_id>/profile.json`. `profile_id` is a
short generated id (e.g. `uuid4().hex[:12]`), not derived from the name, so renames don't break
URLs/media paths. Fields: `id`, `name` (required, non-empty), `address`, `website`,
`google_maps_url`, `description`, `industry`, `created_at` (ISO timestamp), `updated_at`.

### Build the CRUD router

New backend module (e.g. `backend/profiles.py`, mirroring `settings.py`'s style) with its own
`APIRouter`, included into the app the same way `tasks.router` is. Endpoints, all behind
`Depends(auth.get_current_user)` and scoped to `current_user.user_id` (404 if a `profile_id` exists
but belongs to someone else — don't leak existence):

- `GET /profiles` — list the current user's profiles (id/name/industry summary, no need for every
  field on the list view)
- `POST /profiles` — create; body = all fields except `id`/timestamps; 400 if `name` is blank
- `GET /profiles/{profile_id}` — full detail
- `PUT /profiles/{profile_id}` — partial update
- `DELETE /profiles/{profile_id}` — deletes the profile directory recursively (including its media —
  see next task); any run that previously snapshotted this profile's data into its
  `pipeline_state.json` is unaffected, since the snapshot already happened

#### Acceptance criteria

- A user cannot read, modify, or delete another user's profile via guessed/enumerated IDs.
- Listing, creating, updating, and deleting round-trip correctly; deleting removes the on-disk
  directory entirely.

---

## Build the per-profile media repository with auto-captioning

Each profile gets a repository of uploaded images and videos. Images are captioned automatically on
upload via Gemini vision, reusing the existing `google-genai` client setup already used for Imagen
calls in `backend/tasks.py`.

### Define media storage layout

`workspace/<user_id>/profiles/<profile_id>/media/<item_id>/` holding the original file plus a sidecar
`meta.json`: `{id, filename, kind: "image"|"video", caption, created_at}`. `caption` is `null` for
videos (and for images where captioning failed — see below).

### Implement upload with auto-captioning

`POST /profiles/{profile_id}/media` — multipart file upload. Determine `kind` from content-type.
For images, call Gemini vision synchronously to generate a one-sentence caption (fast enough to do
inline, unlike the multi-minute animate renders fixed previously — no background-job pattern needed
here). If the Gemini call fails, still save the upload with `caption: null` and log the error —
don't lose the user's upload over a transient captioning failure, consistent with this codebase's
existing preference for graceful degradation over swallowed/blocking failures (see the recent fix to
music generation's error handling in git history).

### Implement listing, deletion, and file serving

- `GET /profiles/{profile_id}/media` — list items with captions and a servable URL per item
- `DELETE /profiles/{profile_id}/media/{item_id}` — remove the item directory
- A file-serving route for media (mirrors `GET /tasks/files/...` in `backend/tasks.py`) — **must**
  set `Cache-Control: private, no-store` on the response from day one. This repo's existing
  `/tasks/files` endpoint originally didn't, and Cloudflare's edge ended up caching per-user content
  by path/extension (see `docs/connect-oracle-cloudflare-servers.md`'s troubleshooting section) —
  don't repeat that mistake on a second private-file endpoint.

#### Acceptance criteria

- Uploading a non-image/non-video file is rejected with 400.
- An image upload always succeeds and is immediately visible in the list, whether or not captioning
  succeeded.
- Media file responses are not cacheable by intermediate proxies.

---

## Build the hidden `business_campaign` domain and its prompts

Every LLM step resolves its prompt from `prompts/<domain>/` and every domain maps to a narration
voice via `DOMAIN_VOICE_MAP` (`backend/tasks.py`). This task adds a new domain that powers the
Campaign flow without ever appearing in the user-facing domain picker. Note: an existing domain
literally called `business` already exists, but it's a documentary-journalism domain (corporate
scandals, market disruption, confirmed by reading `prompts/business/01_research.md`) — unrelated to
this feature and not reused.

### Register the domain, keep it hidden from pickers

Add `business_campaign` to `DOMAIN_VOICE_MAP` with a chosen default voice — this automatically makes
it part of `SUPPORTED_DOMAINS` and thus a valid, fully-functional domain for every existing endpoint.
Do **not** add it to the frontend's hardcoded domain list (`GenerateFlow.tsx`'s `SUPPORTED_DOMAINS`
array) or `domainDescriptions` — those are separate, display-only lists; the backend will still
accept `domain: "business_campaign"` when the Campaign tab's start-run call passes it explicitly,
it's just never offered in the plain dropdown.

### Author `prompts/business_campaign/*.md`

Mirror the file set an existing domain has (`01_research.md` through `16_creative_director.md`,
`02b_platform_metadata.md`, `03_scene_breakdown.md`, `04_asset_planning.md`,
`05_asset_acquisition.md`, `08_animation_prompt.md`, `10_narration.md`, `12_music.md` — see
`prompts/business/` for the current reference set), but rewrite the brief in each one: instead of
"research a viral documentary topic," the framing becomes "write campaign material for {business
name}, a {industry} business, for the occasion: {purpose}" — using the business's `description`,
`address`, `website` where relevant (e.g. narration might reference the business by name, a closing
CTA might reference the website).

### Extend run-start to carry Business Profile + purpose

`StartRunRequest` (`backend/tasks.py`) gets new optional fields: `profile_id` and `purpose`. When
`domain == "business_campaign"`, both become required (400 if missing) and `profile_id` must belong
to the current user (404 otherwise). On run creation, snapshot the resolved profile's fields plus
`purpose` into `pipeline_state.json` under e.g. `state["business_profile"]` /
`state["campaign_purpose"]`, and extend the step/prompt template-variable injection (see
`docs/llm-steps.md` for the current mechanism) so every `business_campaign` prompt can reference
these values.

### Restrict the Campaign flow to short-form platforms only

Per the product decision above, campaign videos are short-form only. When
`domain == "business_campaign"`, validate `body.video_config.platform` against the short-form subset
of `PLATFORM_CONFIG` (`instagram_reels`, `tiktok`, `youtube_shorts` — see
`backend/platform_config.py`'s `_SHORT_FORM_BASE`-derived entries) and 400 if `youtube` (or any future
long-form platform) is requested. This is a backend-enforced rule, independent of the frontend
restriction in the Campaign tab task below — don't rely on the UI alone to prevent it.

#### Acceptance criteria

- `business_campaign` never appears in `GET /tasks/runs` style domain lists shown to users, nor in
  the frontend's plain domain `<Select>`.
- Starting a run with `domain: "business_campaign"` and no `profile_id`/`purpose` returns 400.
- Starting a run with `domain: "business_campaign"` and `platform: "youtube"` returns 400, even if
  called directly against the API (not through the UI).
- Generated narration/story content for a campaign run references the attached business's name and
  the stated occasion (manual spot-check during testing — this is a content-quality property, not
  something to assert mechanically).

---

## Add automatic business-photo matching to asset generation

Step 7 (`_run_imagen_generation` in `backend/tasks.py`) currently calls Imagen/OpenRouter for every
`generated.txt` lacking an `image.png`. This task inserts a matching attempt against the attached
business's photo library first, for **any** run with a profile attached — not just campaign runs, so
a business profile optionally attached to a classic domain run benefits too (harmless when nothing
matches: it just falls through to today's behavior).

### Implement the matching call

Before generating an asset's image, if the run's state has a `profile_id`: fetch that profile's
media items live from the repo (not the run's snapshot — new uploads mid-run should be eligible),
filter to images with a non-null caption, and make one Gemini call per pending asset: given the
asset's image brief (`generated.txt` content) and the list of candidate `{id, caption}` pairs, ask
for the best-matching item's id, or `NONE` if nothing fits well. Trust the model's judgment via the
`NONE` option rather than building a separate numeric confidence threshold.

### Wire a match into the existing image-substitution point

On a match, copy the matched media file into the asset's `image.png` (the same mechanism
`upload_asset_image` already uses), and record provenance in `asset_meta.json`, e.g.
`{"image_source": "business_media", "source_media_id": "..."}`. Skip the Imagen/OpenRouter call for
that asset entirely. On `NONE` or no profile attached, fall through to the existing logic unchanged.

#### Acceptance criteria

- A domain-flow run with an unrelated topic (e.g. `political`) and a profile attached still
  completes normally — matching finds nothing suitable for most/all assets and everything falls back
  to Imagen as before.
- A campaign-flow run for a business with a reasonably stocked photo library ends up with at least
  some assets sourced from `business_media` rather than Imagen (spot-check `asset_meta.json`'s
  `image_source` field across a test run).
- `regenerate-image` is unaffected — still always goes straight to Imagen/OpenRouter, never attempts
  matching.

---

## Build the Business Profiles frontend section

A new top-level section, parallel to the existing Tasks list, per `frontend/src/App.tsx`'s route
table (`/`, `/tasks`, `/tasks/:domain/:runId`, `/tasks/:domain/:runId/wizard/:stepId`, `/settings`,
`/signin`).

### Add routes and list page

New routes `/profiles` (list) and `/profiles/:profileId` (detail). List page shows the current
user's profiles as cards (name, industry, maybe an address snippet) with a "New Business Profile"
action; an empty state with a clear "create your first business profile" CTA matters here since it
also gates the Campaign tab (task below).

### Build the profile detail page's two tabs

- **Details tab**: form for all fields (name required, rest optional), save and delete actions.
- **Media Library tab**: grid of uploaded images (thumbnail + generated caption, delete button) and
  videos (thumbnail/filename, delete button, a short "not yet used in video generation" note so users
  aren't confused about why uploading a video doesn't visibly do anything yet); an upload control
  accepting both images and videos.

### Add navigation entry

Add a "Business Profiles" (or similar) link in whatever component currently renders the top-level
Tasks/Settings navigation.

#### Acceptance criteria

- Creating, editing, and deleting a profile all work end-to-end against the new backend endpoints.
- Uploading an image shows its auto-generated caption once ready; uploading a video shows it in the
  library without a caption and without implying it'll be used yet.

---

## Add the Campaign tab to the Generate flow

`frontend/src/components/GenerateFlow.tsx` currently renders a single domain `<Select>` (backed by a
hardcoded `SUPPORTED_DOMAINS` array) that feeds `startRun(domain, ...)`.

### Wrap domain selection in tabs

Introduce a `Tabs` component around the existing selection area: **"Topic"** (today's exact Select +
`DOMAIN_DESCRIPTIONS` behavior, unchanged, kept as the default/first tab for backward familiarity)
and **"Campaign"** (new).

### Build the Campaign tab's content

- A Business Profile picker: a `<Select>` populated from `GET /profiles`. If the user has zero
  profiles, show a message pointing to "create your first business profile" (linking to
  `/profiles/new`) instead of an empty/unusable dropdown.
- A free-text "What's this video for?" field (textarea, not a preset dropdown — deliberately
  open-ended per the product ask), with placeholder text suggesting examples like "Black Friday 40%
  off sale", "Halloween event", "grand opening", "owner's birthday".
- Video Length slider stays shared/common across both tabs, exactly as today (its min/max simply
  follow whichever platform is selected, same as now).

### Restrict the Campaign tab's platform picker to short-form only

Campaign videos are short-form only (see the product decision above). When the Campaign tab is
active, the platform picker (`frontend/src/lib/platformConfig.ts`'s `PLATFORMS`) only renders the
short-form entries — `instagram_reels`, `tiktok`, `youtube_shorts` — omitting `youtube`. The Topic
tab keeps offering all four platforms, unchanged. If the user had `youtube` selected on the Topic tab
and switches to Campaign, fall back to a short-form default (e.g. `youtube_shorts`) rather than
leaving an invalid platform selected.

### Wire submission

On submit, if the Campaign tab is active: call `startRun` with `domain` fixed to
`"business_campaign"` and the new `profile_id`/`purpose` fields, instead of the picked domain value.
The Topic tab's submit path is untouched. Disable submit on the Campaign tab until both a profile is
selected and the purpose text is non-empty.

#### Acceptance criteria

- The existing Topic-tab flow is behaviorally identical to today — a regression check, not a new
  behavior.
- Switching between tabs doesn't reset the shared Video Length selection beyond what a platform
  change would normally do.
- The Campaign tab never offers `youtube` as a platform option.
- Submitting the Campaign tab with no profile selected or empty purpose is prevented client-side.

---

## Update documentation

### Write `docs/business-profiles.md`

New doc describing the Business Profile data model, storage layout, media repository, and the
auto-captioning + matching algorithm, at the same depth/style as `docs/asset-generation.md`.

### Update `docs/tasks-api.md`

Add the new `/profiles` and `/profiles/{profile_id}/media` endpoint references, and document
`StartRunRequest`'s new `profile_id`/`purpose` fields, following the doc's existing per-endpoint
reference format (path params / response shape / errors / example, as seen for the animate endpoint
added in the prior fix).

### Update `docs/pipeline-overview.md`

Note `business_campaign` as an internal/hidden domain in the domain table, and add the new
photo-matching branch ahead of the Imagen call in the Step 7 description/diagram.

### Update `docs/llm-steps.md`

Document the new template variables (business profile fields, `campaign_purpose`) available to
prompts, alongside the existing template-variable documentation.
