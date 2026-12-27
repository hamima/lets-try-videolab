# Platform-Aware Video Generation

Today, `GenerateFlow.tsx` only ever produces one kind of video: a long-form,
16:9 landscape, narrated documentary, with duration expressed in minutes
(`DURATION_MIN=2`, `DURATION_MAX=30`, default `[3,6]`). Dimensions are
hardcoded in `backend/ken_burns.py` (`TARGET_WIDTH=1920`,
`TARGET_HEIGHT=1080`), the AI video model's resolution is hardcoded to
`"720p"` in `backend/open_router/models.py`, and the metadata-generation
prompt (`02b_platform_metadata.md`) assumes YouTube regardless of anything.

This feature adds a **platform picker** as the first choice in the Generate
form, and threads that choice through every stage it should affect:
duration range/unit, frame dimensions, AI-video resolution, scene-plan
pacing, visual composition guidance, and publishing metadata style.

## Key decisions from the design interview

- **4 platforms**: Instagram Reels, TikTok, YouTube Shorts, YouTube
  (long-form). The three short-form platforms share one identical technical
  config (dimensions, duration range, resolution, split default, pacing,
  composition guidance) — they differ only in their `platform` id and their
  metadata-step prompt (distinct caption/hashtag voice per platform).
- **Specs**:
  - Short-form (Reels/TikTok/Shorts): 9:16, 1080×1920, 5–90s range, default
    15–30s, AI-video resolution 1080p, default video/image split 60%.
  - YouTube (long-form): 16:9, 1920×1080, 2–30 min range, default 3–6 min,
    AI-video resolution 720p, default video/image split 25% — i.e. today's
    existing behavior, unchanged.
- **Quality/resolution is platform-driven only** — no separate user-facing
  quality toggle in this pass.
- **Duration is stored in seconds everywhere internally** (API payload,
  `VideoConfig`, cost estimate, prompt formatting), regardless of platform.
  Only the UI's displayed label switches between "X – Y min" and "X – Ys".
  This removes today's minutes-only assumption at the root instead of
  bolting a parallel seconds field onto it.
- **Switching platform resets Video Length and Video/Image Split to that
  platform's defaults** — no attempted value conversion across the switch.
- **Native aspect ratio is requested directly from the image/video
  generation models** (OpenRouter's `aspect_ratio` param, confirmed
  supported on both the Images and Videos APIs) rather than relying solely
  on Ken Burns' center-crop. Ken Burns remains a safety-net resize to the
  exact target canvas, not the primary framing mechanism.
- **Platform-specific prompt copy is injected via template variables**
  (`{{duration_range}}`, new `{{pacing_guidance}}`, `{{composition_guidance}}`,
  plus a platform-specific metadata prompt variant) computed from a single
  `PLATFORM_CONFIG` table in `backend/tasks.py` — not hand-duplicated prose
  across files.
- **Scope of prompt edits**: `02b_platform_metadata.md` (4 distinct
  variants — one per exact platform) and `03_scene_breakdown.md` (2
  variants — short-form vs long-form pacing) across all 8 domains, **plus**
  `04_asset_planning.md` and `08_animation_prompt.md` (2 variants — short-form
  vs long-form composition guidance) across all 8 domains, per the decision
  to go beyond aspect_ratio-param-only framing.
- **Backward compatibility**: any run/state missing a `platform` field (or
  the new `duration_min_seconds`/`duration_max_seconds` fields) is treated
  as `youtube`, converting legacy `duration_min_minutes`/`duration_max_minutes`
  to seconds if present. Zero migration needed for in-flight runs.
- **Platform is fixed at run creation**, same as domain — no mid-pipeline
  platform switching.
- **Frontend sends only the platform id**; the backend resolves all derived
  specs (dimensions, resolution, pacing/composition copy) from its own
  `PLATFORM_CONFIG`, never trusting the client for pixel dimensions.
- **UI**: a row of 4 selectable toggle buttons (segmented-control style)
  sits above the existing Domain select in `GenerateFlow.tsx`'s form card,
  default-selected to YouTube (matching today's only behavior).

## Backend: platform config and `VideoConfig`

Add a single source of truth for everything platform-specific, and update
the request/response contracts that currently assume one unit (minutes)
and one canvas (1920×1080).

### Define `PLATFORM_CONFIG` in `backend/tasks.py`

Add a module-level table keyed by platform id (`"instagram_reels"`,
`"tiktok"`, `"youtube_shorts"`, `"youtube"`), each entry carrying:

- `aspect_ratio` (e.g. `"9:16"` / `"16:9"`) and `width`/`height` pixels
- `duration_min_seconds` / `duration_max_seconds` / default range
- `video_resolution` (`"1080p"` / `"720p"`, passed to
  `open_router.video.generate_video` and `open_router.image.generate_image`)
- `default_video_split_percent`
- `pacing_guidance` text (for `{{pacing_guidance}}` in step 3) — short-form
  and long-form variants are shared across the 3 short-form entries
- `composition_guidance` text (for `{{composition_guidance}}` in steps 4/8)
  — same sharing as pacing
- `metadata_prompt_file` or equivalent pointer so step 2b can pick the
  right distinct voice per exact platform

Add a helper, e.g. `platform_config(platform: str | None) -> dict`, that
defaults missing/unknown platform to `"youtube"` — this is the single
back-compat seam the rest of the pipeline relies on.

#### Acceptance criteria
- All 4 platform ids resolve to a complete config dict.
- `platform_config(None)` and `platform_config("anything-unrecognized")`
  both return the `"youtube"` config.

### Update `VideoConfig` / `StartRunRequest` models

Replace `duration_min_minutes`/`duration_max_minutes` with
`duration_min_seconds`/`duration_max_seconds`, and add `platform: str`.

```python
class VideoConfig(BaseModel):
    platform: str
    duration_min_seconds: int
    duration_max_seconds: int
    video_split_percent: int
```

#### Implementation details
- When loading `state.json` for an existing run, if `video_config` lacks
  `platform` or the new `*_seconds` fields, derive them: `platform` →
  `"youtube"`; `duration_min_seconds` → `duration_min_minutes * 60` (if the
  legacy field exists) or the `"youtube"` default otherwise. Do this once,
  centrally (e.g. in the same place `_cfg()`/state-loading already lives),
  not scattered across every call site.
- Every existing read of `duration_min_minutes`/`duration_max_minutes` in
  `tasks.py` (step 3 and step 4's `{{duration_range}}` /
  `{{total_duration_seconds}}` / `{{target_ai_video_seconds}}` substitution)
  moves to the seconds fields, formatting minutes vs seconds for display
  based on whether the resolved platform's `duration_max_seconds` crosses
  some reasonable minute threshold (or simply: format as minutes only for
  `platform == "youtube"`, seconds for the other three — simplest and
  matches the actual 2-bucket reality).

#### Acceptance criteria
- A brand-new run with `platform: "tiktok"` produces a `{{duration_range}}`
  string like "between 15 and 30 seconds", not minutes.
- An old run resumed without a `platform` field still produces "between 3
  and 6 minutes" exactly as it does today.

### Thread resolution/dimensions through generation

- `backend/open_router/image.py`'s `generate_image`: add an `aspect_ratio`
  parameter, passed through to the `/images` request body (per OpenRouter
  docs, `aspect_ratio` is a supported optional param; don't combine it with
  `size`).
- `backend/open_router/video.py`'s `generate_video`: add an `aspect_ratio`
  parameter alongside the existing `resolution` parameter, passed through
  to the `/videos` request body. Confirm at implementation time whether
  `alibaba/wan-3.0` is in its `supported_aspect_ratios` (check
  `GET /api/v1/videos/models`); if the API 400s on an unsupported
  combination, catch it and retry the request without `aspect_ratio`,
  falling back to Ken Burns' crop-to-fill for that asset.
- `backend/ken_burns.py`: change `TARGET_WIDTH`/`TARGET_HEIGHT` from
  module constants to parameters passed into whatever renders Ken Burns
  clips, sourced from the run's resolved `PLATFORM_CONFIG`. Keep
  `_resize_to_fill`'s crop-to-fill logic as-is — it still does useful work
  as a safety net when native aspect ratio generation isn't available or
  the model returns slightly-off dimensions.
- Wire both of the above through `tasks.py`'s `_run_imagen_generation` and
  `_run_video_animation`, which currently call these functions.

#### Acceptance criteria
- A `tiktok` run's generated images and animated clips are 1080×1920 (or
  crop to that if the model ignored `aspect_ratio`).
- A `youtube` run's output is pixel-identical in dimensions to before this
  change.

## Backend: scene pacing and composition guidance in prompts

Add the new template variables and update all affected prompt files
across all 8 domains (`political`, `general_knowledge`, `science`,
`business`, `history`, `sports`, `technology`, `general`).

### Add `{{pacing_guidance}}` to `03_scene_breakdown.md`

In `tasks.py`'s step-3 handling (alongside the existing
`{{duration_range}}` substitution), also substitute `{{pacing_guidance}}`
with the resolved platform's pacing text:

- Short-form: fast-paced, punchy; hook the viewer in the first 2 seconds;
  individual beats ~2–4s with frequent visual cuts.
- Long-form: standard documentary pacing; beats can run longer where the
  narration supports it (i.e. today's unconstrained behavior, written out
  explicitly for symmetry).

Edit each domain's `03_scene_breakdown.md` to add a `{{pacing_guidance}}`
line near the existing `{{duration_range}}` line.

#### Acceptance criteria
- A `tiktok` run's step-3 output visibly favors more, shorter scenes for
  the same total duration than a `youtube` run would for an equivalent
  total.

### Add `{{composition_guidance}}` to `04_asset_planning.md` and `08_animation_prompt.md`

Same mechanism: a `{{composition_guidance}}` variable substituted in
`tasks.py` wherever steps 4 and 8 build their prompts, with short-form
text favoring close-up/portrait-friendly framing over wide establishing
shots, and long-form text describing today's unconstrained framing
explicitly.

Edit each domain's `04_asset_planning.md` and `08_animation_prompt.md` to
reference `{{composition_guidance}}`.

#### Acceptance criteria
- All 8 domains' `04_asset_planning.md` and `08_animation_prompt.md` files
  reference the new variable and render correctly for both a short-form
  and a long-form run (no literal `{{composition_guidance}}` leaking into
  output).

### Make `02b_platform_metadata.md` platform-aware, 4 distinct variants

Replace the single hardcoded "YouTube SEO specialist" prompt per domain
with 4 variants (one per exact platform id), or a single templated prompt
with a `{{platform_voice_guidance}}` substitution covering:

- `youtube`: today's existing title/description/hashtags/tags structure,
  unchanged.
- `instagram_reels`: short caption + Instagram-style hashtag set (mix of
  broad + niche tags, Instagram's hashtag conventions).
- `tiktok`: short caption + TikTok-style hashtag set/voice (more casual,
  trend-aware framing).
- `youtube_shorts`: short caption-style description (YouTube Shorts still
  uses the YouTube metadata fields, but shorter/punchier than long-form).

Pick whichever of "4 separate files per domain" vs "1 file per domain with
a platform-keyed guidance block" is more consistent with how `03` and `04`
end up structured — prefer the same mechanism (single template +
substituted variable) for consistency, rather than mixing approaches
across steps.

#### Acceptance criteria
- Each of the 4 platforms produces metadata in a style/length appropriate
  to that platform, for every domain.
- The output JSON shape stays stable enough that `StepContentPanel`/
  whatever currently renders this step's output doesn't need new
  platform-specific rendering branches (confirm by checking how step 2b's
  output is currently consumed/displayed before finalizing the JSON shape).

## Backend: cost estimate

Update `backend/cost_estimate.py`'s inputs to work in seconds and to use
the resolved platform's AI-video resolution for the video-rate constant.

- `VIDEO_RATE_PER_MINUTE` currently assumes 720p ($0.10/s). Add a 1080p
  rate ($0.20/s per the existing pricing comment) and pick between them
  based on the run's resolved `video_resolution`.
- Reuse the existing `IMAGES_PER_MINUTE` / narration-rate constants as-is
  for both platform buckets — platform-specific pacing differences are a
  secondary effect not worth modeling precisely in the cost estimate for
  this pass.
- Update the function signature (and the `/estimate-cost` endpoint it
  backs, and `frontend/src/api/tasks.ts`'s `estimateCost`) to accept
  seconds + platform instead of minutes, converting seconds to minutes
  internally for the existing per-minute formula.

#### Acceptance criteria
- A TikTok run at its default 15–30s range returns a sane dollar estimate
  (not zero, not wildly large relative to a YouTube estimate for a
  proportionally similar duration).
- A YouTube run's cost estimate is unchanged from before this feature for
  the same inputs.

## Frontend: platform picker and unit-aware duration slider

### Add the platform picker to `GenerateFlow.tsx`

Add a row of 4 selectable toggle buttons (segmented-control style) above
the existing Domain `Select`, default-selected to `"youtube"`. Each button
shows the platform's display name; consider also showing its resolved
dimensions/resolution as small muted text under the row (e.g. "1080×1920 ·
1080p") for transparency, matching the existing muted-caption style used
elsewhere in this card.

Mirror the `PLATFORM_CONFIG` table from the backend as a matching frontend
constant (duration bounds/default, split default, display unit) — this is
necessarily duplicated since the UI needs it before any API round-trip,
but the backend remains the authority that actually resolves dimensions
server-side per the "frontend sends only the platform id" decision.

#### Acceptance criteria
- Selecting a platform visually highlights it and deselects the others.
- Default state (page load, no interaction) is `"youtube"`, matching
  today's only behavior exactly.

### Make Video Length slider unit- and range-aware

On platform change:
- Reset `durationRange` to the newly-selected platform's default range.
- Reset `videoSplitPercent` to the newly-selected platform's default split.
- Update the slider's `min`/`max` to the platform's bounds.
- Update the displayed label to show "X – Y min" for `youtube` or "X – Ys"
  for the other three (reuse the 2-bucket distinction established
  server-side, don't invent a third display format).

#### Acceptance criteria
- Switching from YouTube (e.g. dragged to 10–15 min) to TikTok snaps the
  slider to TikTok's 15–30s default, not an attempted conversion of the
  prior value.
- The displayed unit label matches the selected platform exactly.

### Update `GenerateFlowProps`/API calls for the new payload shape

Update `startRun`/`estimateCost` calls (and their type signatures in
`frontend/src/api/tasks.ts`) to send `platform` and
`duration_min_seconds`/`duration_max_seconds` instead of the old minutes
fields, matching the backend's updated `StartRunRequest`.

#### Acceptance criteria
- A full run start → cost estimate → approve flow works end-to-end for
  each of the 4 platforms without a type error or a 422 from the backend.
- `npm run build` (`tsc -b && vite build`) passes clean.
