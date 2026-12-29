import axios from 'axios'

// VITE_API_URL optionally points the pipeline API at a different host (e.g. a
// deployed backend instead of the dev proxy). Unset by default — baseURL then
// resolves to the plain relative path '/tasks', exactly as before, relying on
// same-origin serving (the Vite dev proxy locally, a reverse proxy in prod).
const API_ORIGIN = import.meta.env.VITE_API_URL ?? ''
const http = axios.create({ baseURL: `${API_ORIGIN}/tasks`, withCredentials: true })

// The backend serializes asset/video/audio/business-media links as paths
// relative to its own origin (e.g. "/tasks/files/political/2026.../image.png",
// "/tasks/profiles/<id>/media/<item>/file") — fine when the frontend and
// backend share an origin, but when VITE_API_URL points them at different
// hosts, the browser resolves a bare "/tasks/..." path against the
// *frontend's* origin instead, 404ing. Rewrite any such path to an absolute
// URL as responses come in, so every caller gets a loadable src regardless of
// deployment topology.
const FILE_URL_PREFIXES = ['/tasks/files/', '/tasks/profiles/']

function absolutizeFileUrls<T>(data: T): T {
  if (!API_ORIGIN) return data
  if (typeof data === 'string') {
    return (FILE_URL_PREFIXES.some((p) => data.startsWith(p)) ? API_ORIGIN + data : data) as T
  }
  if (Array.isArray(data)) {
    return data.map(absolutizeFileUrls) as T
  }
  if (data && typeof data === 'object') {
    for (const key of Object.keys(data as Record<string, unknown>)) {
      ;(data as Record<string, unknown>)[key] = absolutizeFileUrls((data as Record<string, unknown>)[key])
    }
  }
  return data
}

http.interceptors.response.use((response) => {
  response.data = absolutizeFileUrls(response.data)
  return response
})

// ─── Types ────────────────────────────────────────────────────────────────────

export interface CurrentUser {
  email: string
  user_id: string
  is_admin: boolean
}

export interface RunSummary {
  domain: string
  run_id: string
  owner: string | null  // only populated for admins viewing another user's run
  workspace: string
  created_at: string | null
  active: boolean
  active_step: string | null
  topic: string | null  // video topic extracted from the Research step's TOPIC section, once available
  steps_completed: number
  steps_failed: number
  steps_total: number
  videos: string[]
}

export interface StepDetail {
  id: string
  name: string
  type: string
  status: 'pending' | 'running' | 'done' | 'failed'
}

export interface RunStatus {
  run_id: string
  domain: string
  voice_id: string | null
  workspace: string
  active: boolean
  active_step: string | null
  steps: StepDetail[]
  topic: string | null
}

export interface AssetField {
  label: string
  content: string
}

export interface AssetItem {
  id: string
  fields: AssetField[]
}

export interface AssetScene {
  id: number
  assets: AssetItem[]
}

export interface ResearchSection {
  label: string
  content: string
}

export interface SceneBeat {
  narration: string
  duration: string
  visual: string
  purpose: string
  emotion: string
}

export interface Scene {
  id: number
  beats: SceneBeat[]
}

export interface SubtitleCaption {
  scene_id: number
  start_sec: number
  end_sec: number
  text: string
}

export interface AssetFile {
  type: 'image' | 'text'
  label: string
  filename: string
  // image fields
  url?: string
  // text fields
  content?: string
}

export interface AssetFolderItem {
  id: string
  files: AssetFile[]
}

export interface AssetFolderScene {
  id: string
  assets: AssetFolderItem[]
}

export type StepContent =
  | { kind: 'markdown'; content: string | null }
  | { kind: 'text'; content: string | null }
  | { kind: 'json'; content: unknown }
  | { kind: 'asset_manifest'; scenes: AssetScene[] }
  | { kind: 'asset_acquisition'; scenes: AssetScene[] }
  | { kind: 'research'; sections: ResearchSection[] }
  | { kind: 'story'; sections: ResearchSection[] }
  | { kind: 'scene_plan'; scenes: Scene[] }
  | { kind: 'subtitles'; captions: SubtitleCaption[] }
  | { kind: 'assets_viewer'; scenes: AssetFolderScene[] }
  | { kind: 'audio'; url: string | null }
  | { kind: 'video'; url: string | null }
  | { kind: 'image_list'; images: { path: string; url: string; label: string; scene_id: string; asset_id: string; filename: string; prompt: string; asset_type: string | null }[] }
  | { kind: 'animation_list'; items: { path: string; text: string; label: string; scene_id: string; asset_id: string; image_url: string | null }[] }
  | {
      kind: 'video_list'
      videos: {
        scene_id: string
        asset_id: string
        label: string
        thumbnail_url: string | null
        prompt: string
        video_url: string | null
        status: 'done' | 'pending'
        asset_type: string
        ken_burns: string | null
        intensity: number | null
        duration: string | null
      }[]
    }
  | { kind: 'asset_list'; files: { path: string; name: string; folder: string }[] }

// ─── API functions ────────────────────────────────────────────────────────────

// ─── Auth ─────────────────────────────────────────────────────────────────────

export async function signInWithGoogle(credential: string): Promise<CurrentUser> {
  const { data } = await http.post<CurrentUser>('/auth/google', { credential })
  return data
}

export async function getCurrentUser(): Promise<CurrentUser> {
  const { data } = await http.get<CurrentUser>('/auth/me')
  return data
}

export async function signOut(): Promise<void> {
  await http.post('/auth/logout')
}

// ─── Runs ─────────────────────────────────────────────────────────────────────

export async function listRuns(domain?: string): Promise<RunSummary[]> {
  const params = domain ? { domain } : {}
  const { data } = await http.get<RunSummary[]>('/runs', { params })
  return data
}

export interface VideoConfig {
  platform: string
  duration_min_seconds: number
  duration_max_seconds: number
  video_split_percent: number
}

export async function startRun(
  domain: string,
  fresh: boolean,
  previewOnly = false,
  videoConfig?: VideoConfig,
  // Only used by the Generate flow's Campaign tab (domain is fixed to the
  // hidden "business_campaign" domain there) — both required together, see
  // docs/business-profiles.md.
  profileId?: string,
  purpose?: string,
): Promise<{ run_id: string; domain: string }> {
  const { data } = await http.post('/runs', {
    domain,
    fresh,
    preview_only: previewOnly,
    video_config: videoConfig,
    profile_id: profileId,
    purpose,
  })
  return data
}

export interface CostEstimate {
  min_cost: number
  max_cost: number
}

export async function estimateCost(
  durationMin: number,
  durationMax: number,
  videoSplitPercent: number,
  platform: string,
): Promise<CostEstimate> {
  const { data } = await http.get<CostEstimate>('/estimate-cost', {
    params: { duration_min: durationMin, duration_max: durationMax, video_split: videoSplitPercent, platform },
  })
  return data
}

export async function continueRun(domain: string, runId: string, owner?: string): Promise<void> {
  await http.post(`/runs/${domain}/${runId}/continue`, null, { params: owner ? { owner } : {} })
}

export async function deleteRun(domain: string, runId: string, owner?: string): Promise<void> {
  await http.delete(`/runs/${domain}/${runId}`, { params: owner ? { owner } : {} })
}

export async function updateStepContent(
  domain: string,
  runId: string,
  stepId: string,
  data: { content?: string; sections?: ResearchSection[]; scenes?: Scene[]; asset_scenes?: AssetScene[]; captions?: SubtitleCaption[] },
  owner?: string,
): Promise<void> {
  await http.put(`/runs/${domain}/${runId}/steps/${stepId}/content`, data, { params: owner ? { owner } : {} })
}

export async function getRunStatus(domain: string, runId: string, owner?: string): Promise<RunStatus> {
  const { data } = await http.get<RunStatus>(`/runs/${domain}/${runId}`, { params: owner ? { owner } : {} })
  return data
}

export async function runStep(domain: string, runId: string, stepId: string, force = false, owner?: string): Promise<void> {
  await http.post(`/runs/${domain}/${runId}/steps/${stepId}`, { force }, { params: owner ? { owner } : {} })
}

export async function getStepContent(domain: string, runId: string, stepId: string, owner?: string): Promise<StepContent> {
  const { data } = await http.get<StepContent>(`/runs/${domain}/${runId}/steps/${stepId}/content`, { params: owner ? { owner } : {} })
  return data
}

export async function saveAssetFiles(
  domain: string,
  runId: string,
  sceneId: string,
  assetId: string,
  files: { filename: string; content: string }[],
  owner?: string,
): Promise<void> {
  await http.put(`/runs/${domain}/${runId}/assets/${sceneId}/${assetId}`, { files }, { params: owner ? { owner } : {} })
}

export async function regenerateAssetImage(
  domain: string,
  runId: string,
  sceneId: string,
  assetId: string,
  owner?: string,
): Promise<{ url: string }> {
  const { data } = await http.post<{ url: string }>(
    `/runs/${domain}/${runId}/assets/${sceneId}/${assetId}/regenerate-image`,
    null,
    { params: owner ? { owner } : {} },
  )
  return data
}

// The render can take well over a minute (RunPod polling alone up to 10) —
// long enough that awaiting it inline gets killed by Cloudflare's edge
// timeout before the backend replies. The backend kicks it off in the
// background and returns immediately; poll getAnimateStatus for the result.
export type AnimateStatus =
  | { status: 'idle' | 'running' }
  | { status: 'done'; url: string }
  | { status: 'failed'; error: string }

export async function animateAsset(
  domain: string,
  runId: string,
  sceneId: string,
  assetId: string,
  owner?: string,
): Promise<{ status: 'running' }> {
  const { data } = await http.post<{ status: 'running' }>(
    `/runs/${domain}/${runId}/assets/${sceneId}/${assetId}/animate`,
    null,
    { params: owner ? { owner } : {} },
  )
  return data
}

export async function getAnimateStatus(
  domain: string,
  runId: string,
  sceneId: string,
  assetId: string,
  owner?: string,
): Promise<AnimateStatus> {
  const { data } = await http.get<AnimateStatus>(
    `/runs/${domain}/${runId}/assets/${sceneId}/${assetId}/animate`,
    { params: owner ? { owner } : {} },
  )
  return data
}

export async function uploadAssetImage(
  domain: string,
  runId: string,
  sceneId: string,
  assetId: string,
  file: File,
  owner?: string,
): Promise<{ url: string }> {
  const form = new FormData()
  form.append('file', file)
  const { data } = await http.post<{ url: string }>(
    `/runs/${domain}/${runId}/assets/${sceneId}/${assetId}/image`,
    form,
    { headers: { 'Content-Type': 'multipart/form-data' }, params: owner ? { owner } : {} },
  )
  return data
}

export interface SettingsField {
  key: string
  label: string
  secret: boolean
  type?: 'bool' | 'string'
}

export interface Settings {
  fields: SettingsField[]
  values: Record<string, string | boolean>
}

export async function getSettings(): Promise<Settings> {
  const { data } = await http.get<Settings>('/settings')
  return data
}

export async function updateSettings(settings: Record<string, string | boolean>): Promise<void> {
  await http.put('/settings', { settings })
}

// ─── Business Profiles ──────────────────────────────────────────────────────

export interface BusinessProfile {
  id: string
  name: string
  address: string
  website: string
  google_maps_url: string
  description: string
  industry: string
  created_at: string
  updated_at: string
}

export interface BusinessProfileFields {
  name?: string
  address?: string
  website?: string
  google_maps_url?: string
  description?: string
  industry?: string
}

export interface BusinessMediaItem {
  id: string
  filename: string
  kind: 'image' | 'video'
  caption: string | null
  created_at: string
  url: string
}

export async function listBusinessProfiles(): Promise<BusinessProfile[]> {
  const { data } = await http.get<BusinessProfile[]>('/profiles')
  return data
}

export async function getBusinessProfile(profileId: string): Promise<BusinessProfile> {
  const { data } = await http.get<BusinessProfile>(`/profiles/${profileId}`)
  return data
}

export async function createBusinessProfile(fields: BusinessProfileFields): Promise<BusinessProfile> {
  const { data } = await http.post<BusinessProfile>('/profiles', fields)
  return data
}

export async function updateBusinessProfile(
  profileId: string,
  fields: BusinessProfileFields,
): Promise<BusinessProfile> {
  const { data } = await http.put<BusinessProfile>(`/profiles/${profileId}`, fields)
  return data
}

export async function deleteBusinessProfile(profileId: string): Promise<void> {
  await http.delete(`/profiles/${profileId}`)
}

export async function listBusinessMedia(profileId: string): Promise<BusinessMediaItem[]> {
  const { data } = await http.get<BusinessMediaItem[]>(`/profiles/${profileId}/media`)
  return data
}

export async function uploadBusinessMedia(profileId: string, file: File): Promise<BusinessMediaItem> {
  const form = new FormData()
  form.append('file', file)
  const { data } = await http.post<BusinessMediaItem>(`/profiles/${profileId}/media`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return data
}

export async function deleteBusinessMedia(profileId: string, itemId: string): Promise<void> {
  await http.delete(`/profiles/${profileId}/media/${itemId}`)
}
