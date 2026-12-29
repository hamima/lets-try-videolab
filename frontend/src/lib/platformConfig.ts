// frontend/src/lib/platformConfig.ts — Mirrors the duration/split defaults
// and display unit from backend/platform_config.py's PLATFORM_CONFIG. This
// duplication is necessary (the UI needs these values before any API
// round-trip), but the backend remains the sole authority for dimensions/
// resolution — the client only ever sends a platform id, never pixel
// dimensions (see GenerateFlow.tsx / api/tasks.ts).

export type Platform = 'instagram_reels' | 'tiktok' | 'youtube_shorts' | 'youtube'

export interface PlatformSpec {
  value: Platform
  label: string
  form: 'short' | 'long'
  aspectRatio: string
  width: number
  height: number
  resolution: string
  durationMinSeconds: number
  durationMaxSeconds: number
  defaultDurationMinSeconds: number
  defaultDurationMaxSeconds: number
  durationDisplayUnit: 'minutes' | 'seconds'
  defaultVideoSplitPercent: number
}

const SHORT_FORM_BASE = {
  form: 'short' as const,
  aspectRatio: '9:16',
  width: 1080,
  height: 1920,
  resolution: '1080p',
  durationMinSeconds: 5,
  durationMaxSeconds: 90,
  defaultDurationMinSeconds: 15,
  defaultDurationMaxSeconds: 30,
  durationDisplayUnit: 'seconds' as const,
  defaultVideoSplitPercent: 60,
}

const LONG_FORM_BASE = {
  form: 'long' as const,
  aspectRatio: '16:9',
  width: 1920,
  height: 1080,
  resolution: '720p',
  durationMinSeconds: 2 * 60,
  durationMaxSeconds: 30 * 60,
  defaultDurationMinSeconds: 3 * 60,
  defaultDurationMaxSeconds: 6 * 60,
  durationDisplayUnit: 'minutes' as const,
  defaultVideoSplitPercent: 25,
}

export const PLATFORMS: PlatformSpec[] = [
  { value: 'instagram_reels', label: 'Instagram Reels', ...SHORT_FORM_BASE },
  { value: 'tiktok',          label: 'TikTok',           ...SHORT_FORM_BASE },
  { value: 'youtube_shorts',  label: 'YouTube Shorts',   ...SHORT_FORM_BASE },
  { value: 'youtube',         label: 'YouTube',          ...LONG_FORM_BASE },
]

export const DEFAULT_PLATFORM: Platform = 'youtube'

// Platforms the Generate flow's Campaign tab may use — short-form only (see
// docs/business-profiles-plan.md). Mirrors backend/platform_config.py's
// SHORT_FORM_PLATFORMS, derived the same way so a future short-form
// platform addition is automatically included on both sides.
export const SHORT_FORM_PLATFORMS: Platform[] = PLATFORMS.filter((p) => p.form === 'short').map((p) => p.value)
export const DEFAULT_SHORT_FORM_PLATFORM: Platform = SHORT_FORM_PLATFORMS[0]

export function platformSpec(platform: Platform): PlatformSpec {
  return PLATFORMS.find(p => p.value === platform) ?? PLATFORMS.find(p => p.value === DEFAULT_PLATFORM)!
}

export function formatDurationRange(platform: Platform, minSeconds: number, maxSeconds: number): string {
  const spec = platformSpec(platform)
  if (spec.durationDisplayUnit === 'minutes') {
    return `${Math.round(minSeconds / 60)} – ${Math.round(maxSeconds / 60)} min`
  }
  return `${minSeconds} – ${maxSeconds}s`
}
