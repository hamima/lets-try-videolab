# Business Profiles & Campaign Generation

A **Business Profile** represents a customer's business (name, address, website, Google Maps
link, a short description/industry) plus a media repository the business can upload its own
photos and videos to. Profiles power a second Generate flow — the **Campaign tab** — where the
user attaches a profile and describes an occasion in free text (e.g. "Black Friday 40% off
sale") instead of picking a content domain. See `docs/business-profiles-plan.md` for the full
design rationale.

## Data model

Each profile is a flat JSON document:

```json
{
  "id": "a1b2c3d4e5f6",
  "name": "Rosa's Bakery",
  "address": "12 Main St",
  "website": "https://rosasbakery.example",
  "google_maps_url": "https://maps.app.goo.gl/...",
  "description": "A cozy neighborhood bakery known for sourdough and pastries.",
  "industry": "bakery",
  "created_at": "2026-12-29T10:00:00+00:00",
  "updated_at": "2026-12-29T10:00:00+00:00"
}
```

`name` is the only required field — everything else may be blank.

## Storage layout

Profiles live under the same per-user root the app already uses for runs
(`WORKSPACE_ROOT/<user_id>/`), as a sibling of that user's existing `<domain>/<run_id>/` run
folders, rather than a second top-level tree:

```
workspace/<user_id>/
├── political/<run_id>/...              (existing — pipeline runs)
├── science/<run_id>/...                (existing)
└── profiles/<profile_id>/              (this feature)
    ├── profile.json
    └── media/<item_id>/
        ├── file.<ext>                  (the uploaded photo/video)
        └── meta.json                   ({id, filename, kind, caption, created_at})
```

This is safe because nothing in `backend/tasks.py`/`backend/workspace_migration.py` treats every
subdirectory under a user's root as a domain — `list_runs` only looks up specific
`SUPPORTED_DOMAINS` names, and the startup orphan-run migration only matches a strict run-id
timestamp regex two levels down. It also means a future full-account deletion only has to remove
one directory tree.

Directories are created lazily (`mkdir(parents=True, exist_ok=True)`), the same pattern
`new_workspace()` already uses for run folders — no backfill/migration step was needed for
existing users.

Ownership is strict and private: every `backend/profiles.py` endpoint scopes to
`current_user.user_id` with no `owner` override, unlike run endpoints (which support an admin/
`OPEN_WORKSPACES` override via `auth.resolve_owner`). Revisit if a real cross-user need shows up.

## Media repository

A profile's `media/` holds images and videos the business uploads. **Images are automatically
captioned via Gemini vision on upload** (`profiles._caption_image`) — a one-sentence description
used later for matching (see below). Captioning is best-effort: any failure (missing API key,
network error, model issue) is swallowed and the item is still saved with `caption: null` — a
failed caption must never block the upload itself.

**Videos are stored but not yet used in generation** — matching (below) only considers images.
Wiring videos into the per-asset pipeline (as a ready-made `animated.mp4`, skipping Ken Burns/AI
video generation entirely) is deferred: it has real complexity around duration mismatch versus
the asset's planned duration, aspect ratio, and re-encoding that deserves its own pass.

Media files are served via `GET /tasks/profiles/{profile_id}/media/{item_id}/file`, which sets
`Cache-Control: private, no-store` — these are per-user private files served through Cloudflare's
proxy, and without that header the edge can cache them by path/extension (exactly the bug fixed
for the unrelated `/tasks/files/...` endpoint — see
`docs/connect-oracle-cloudflare-servers.md`'s troubleshooting section).

## The business_campaign domain

The Campaign tab doesn't introduce a parallel pipeline — it targets a domain like any other,
just one never offered in the plain domain picker: `business_campaign`. It's registered in
`backend/tasks.py`'s `DOMAIN_VOICE_MAP` like every other domain, so it gets the full existing
step/prompt machinery (`STEPS`, `resolve_prompt_file`, background-threaded runs, step-by-step
wizard, etc.) for free. Its prompts live at `prompts/business_campaign/*.md`, mirroring the file
set every other domain has, but written to produce promotional/campaign material grounded in the
attached business and occasion instead of researching a documentary topic.

Every `business_campaign` prompt (regardless of step) gets these template variables available,
injected in `_run_gemini_step` right before the Gemini call:

| Variable | Source |
|---|---|
| `{{business_name}}` | Attached profile's `name` |
| `{{business_address}}` | Attached profile's `address` |
| `{{business_website}}` | Attached profile's `website` |
| `{{business_google_maps_url}}` | Attached profile's `google_maps_url` |
| `{{business_description}}` | Attached profile's `description` |
| `{{business_industry}}` | Attached profile's `industry` |
| `{{campaign_purpose}}` | The free-text occasion from `POST /tasks/runs`'s `purpose` field |

These come from a **snapshot** taken at run-start time (`pipeline_state.json`'s
`business_profile`/`campaign_purpose` fields), not a live lookup — editing the profile later
doesn't retroactively change prompts for a run already in flight.

### Short-form only

Campaign videos are short-form only (`instagram_reels`, `tiktok`, `youtube_shorts` — see
`backend/platform_config.py`'s `SHORT_FORM_PLATFORMS`, derived from each platform's `form`
marker). `POST /tasks/runs` rejects `platform: "youtube"` with a 400 whenever
`domain == "business_campaign"`, independent of (and in addition to) the frontend only offering
short-form platforms in the Campaign tab's platform picker.

## Automatic business-photo matching (Step 7)

Step 7 (`_run_imagen_generation` in `backend/tasks.py`) normally calls Imagen/OpenRouter for
every asset's `generated.txt` lacking an `image.png`. When a run has a Business Profile attached
(`state["profile_id"]` — set for *any* run with a profile, not just campaign ones, since
attaching a profile to a classic domain run is optional but still supported), each pending
asset's image brief is matched against that business's own captioned photos first:

1. `_profile_media_candidates(ws, state)` — fetches the profile's media **live** from the repo
   (not the run-start snapshot — a business may upload new photos mid-run and those should still
   be eligible), filtered to images with a non-null caption.
2. `_match_business_photo(image_prompt, candidates)` — one Gemini call per asset: given the
   brief and a `{id, caption}` list, asks for the best match's id, or `NONE`. Trusts the model's
   judgment via that explicit `NONE` option rather than a separate confidence threshold; any
   failure (bad reply, API error) falls back to `None`.
3. On a match, `_apply_business_media_match` copies the photo's bytes into the asset's
   `image.png` — the same end state `upload_asset_image` produces for a manual upload — and
   records provenance on `asset_meta.json`: `{"image_source": "business_media",
   "source_media_id": "..."}`. The asset is then skipped entirely for the rest of Step 7.
4. Unmatched assets fall straight through to the existing Imagen/OpenRouter logic, unchanged.

This is harmless for a profile attached to an unrelated classic-domain run (e.g. `political`) —
matching just finds nothing suitable and everything falls back to AI generation as before.

**`regenerate-image` always bypasses matching** — it's the user's explicit "give me something
different" action, so it goes straight to a fresh Imagen/OpenRouter call from `generated.txt`
regardless of any attached profile. Manually picking a specific business photo for an asset (as
opposed to the automatic matching above) is a possible future addition to the asset editor, not
implemented here.

## Frontend

- **`/profiles`** (`ProfilesListPage.tsx`) — list of the current user's profiles, "New Business
  Profile" action.
- **`/profiles/new`** and **`/profiles/:profileId`** (`ProfileDetailPage.tsx`) — the same
  component in create vs. edit mode. Edit mode has two tabs: **Details** (the field form, plus
  delete) and **Media Library** (upload/view/delete, shows each image's auto-generated caption).
- **Generate flow's Campaign tab** (`GenerateFlow.tsx`) — a Topic/Campaign toggle sits above the
  Platform picker. Campaign mode: the platform picker is filtered to short-form platforms only, a
  Business Profile `<Select>` (with a "create your first business profile" prompt if the user has
  none), and a free-text "what's the occasion?" field. Submit is disabled until both are filled
  in. The Topic tab's behavior is otherwise unchanged.

See `docs/tasks-api.md` for the full `/profiles` and `/profiles/{id}/media` endpoint reference,
and `backend/tests/test_business_profiles.py`, `test_campaign_run_validation.py`, and
`test_business_photo_matching.py` for the behavior this doc describes, pinned down as tests.
