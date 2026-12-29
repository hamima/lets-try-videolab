import { useEffect, useRef, useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { Loader2, RefreshCw, X } from 'lucide-react'
import { deleteRun, estimateCost, getRunStatus, getStepContent, listBusinessProfiles, runStep, startRun } from '@/api/tasks'
import type { BusinessProfile, CostEstimate } from '@/api/tasks'
import { DOMAIN_DESCRIPTIONS } from '@/lib/domainDescriptions'
import { PLATFORMS, DEFAULT_PLATFORM, DEFAULT_SHORT_FORM_PLATFORM, SHORT_FORM_PLATFORMS, platformSpec, formatDurationRange } from '@/lib/platformConfig'
import type { Platform } from '@/lib/platformConfig'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Slider } from '@/components/ui/slider'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import MarkdownViewer from '@/components/viewers/MarkdownViewer'

// ─── Constants ────────────────────────────────────────────────────────────────

const SUPPORTED_DOMAINS = [
  { value: 'political',         label: 'Political' },
  { value: 'general_knowledge', label: 'General Knowledge' },
  { value: 'science',           label: 'Science' },
  { value: 'business',          label: 'Business' },
  { value: 'history',           label: 'History' },
  { value: 'sports',            label: 'Sports' },
  { value: 'technology',        label: 'Technology' },
  { value: 'general',           label: 'General' },
]

// Hidden backend domain the Campaign tab targets — never offered in the
// Topic tab's plain Domain select above (see docs/business-profiles.md).
const CAMPAIGN_DOMAIN = 'business_campaign'

type GenerateMode = 'topic' | 'campaign'

// ─── Stage types ──────────────────────────────────────────────────────────────

type Stage = 'form' | 'waiting' | 'preview' | 'regenerating'

interface PendingRun {
  domain: string
  run_id: string
}

// ─── Subcomponents ────────────────────────────────────────────────────────────

function Spinner({ label }: { label: string }) {
  return (
    <div className="flex flex-col items-center gap-4 py-16">
      <Loader2 className="w-8 h-8 animate-spin text-muted-foreground" />
      <p className="text-sm text-muted-foreground">{label}</p>
    </div>
  )
}

function CloseButton({ onClick }: { onClick: () => void }) {
  return (
    <button onClick={onClick} className="text-muted-foreground hover:text-foreground transition-colors" title="Close">
      <X className="w-5 h-5" />
    </button>
  )
}

// ─── Component ────────────────────────────────────────────────────────────────

export interface GenerateFlowProps {
  /** When provided, renders a close (X) affordance and is called to dismiss
   *  the flow — used when this is hosted inside a modal (e.g. the pipeline
   *  page's New Run button). The standalone Generate page omits it. */
  onClose?: () => void
}

/**
 * The full "start a new pipeline run" flow: pick a domain and video config,
 * generate a research preview, then approve to open the pipeline. Shared by
 * the standalone Generate page and the pipeline page's New Run modal so both
 * stay identical.
 */
export default function GenerateFlow({ onClose }: GenerateFlowProps) {
  const navigate = useNavigate()

  // Form state
  const [mode, setMode] = useState<GenerateMode>('topic')
  const [domain, setDomain] = useState('political')
  const [platform, setPlatform] = useState<Platform>(DEFAULT_PLATFORM)
  const [durationRange, setDurationRange] = useState<[number, number]>(() => {
    const spec = platformSpec(DEFAULT_PLATFORM)
    return [spec.defaultDurationMinSeconds, spec.defaultDurationMaxSeconds]
  })
  const [videoSplitPercent, setVideoSplitPercent] = useState(() => platformSpec(DEFAULT_PLATFORM).defaultVideoSplitPercent)

  // Campaign tab state — a Business Profile is mandatory here (unlike the
  // Topic tab, where no business context applies at all).
  const [profiles, setProfiles] = useState<BusinessProfile[] | null>(null)
  const [profileId, setProfileId] = useState<string>('')
  const [purpose, setPurpose] = useState('')

  useEffect(() => {
    listBusinessProfiles().then(setProfiles).catch(() => setProfiles([]))
  }, [])

  const availablePlatforms = mode === 'campaign' ? PLATFORMS.filter((p) => p.form === 'short') : PLATFORMS

  // Switching platform resets duration/split to that platform's defaults
  // rather than attempting to convert/clamp the prior value (e.g. a
  // "10-15 min" YouTube selection doesn't carry over as some converted
  // seconds value when switching to TikTok).
  function handlePlatformChange(next: Platform) {
    setPlatform(next)
    const spec = platformSpec(next)
    setDurationRange([spec.defaultDurationMinSeconds, spec.defaultDurationMaxSeconds])
    setVideoSplitPercent(spec.defaultVideoSplitPercent)
  }

  // Campaign videos are short-form only — if the user had a long-form
  // platform (YouTube) selected on the Topic tab and switches to Campaign,
  // fall back to a short-form default rather than leaving an invalid
  // platform selected.
  function handleModeChange(next: GenerateMode) {
    setMode(next)
    if (next === 'campaign' && !SHORT_FORM_PLATFORMS.includes(platform)) {
      handlePlatformChange(DEFAULT_SHORT_FORM_PLATFORM)
    }
  }

  // Flow state
  const [stage, setStage] = useState<Stage>('form')
  const [pendingRun, setPendingRun] = useState<PendingRun | null>(null)
  const [previewContent, setPreviewContent] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  // Cost estimate state
  const [costEstimate, setCostEstimate] = useState<CostEstimate | null>(null)
  const [costLoading, setCostLoading] = useState(false)

  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const [durationMin, durationMax] = durationRange

  useEffect(() => {
    setCostLoading(true)
    const handle = setTimeout(() => {
      estimateCost(durationMin, durationMax, videoSplitPercent, platform)
        .then(setCostEstimate)
        .catch(() => setCostEstimate(null))
        .finally(() => setCostLoading(false))
    }, 400)
    return () => clearTimeout(handle)
  }, [durationMin, durationMax, videoSplitPercent, platform])

  function stopPolling() {
    if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null }
  }

  // Poll step 1 until it's done, then fetch and show its content
  async function waitForStep1(run: PendingRun) {
    stopPolling()
    pollRef.current = setInterval(async () => {
      try {
        const status = await getRunStatus(run.domain, run.run_id)
        const step1 = status.steps.find(s => s.id === '1')
        if (step1?.status === 'done') {
          stopPolling()
          const content = await getStepContent(run.domain, run.run_id, '1')
          const text =
            content.kind === 'markdown'
              ? content.content
              : content.kind === 'research' && content.sections?.length
              ? content.sections.map((s: { label: string; content: string }) => `${s.label}\n\n${s.content}`).join('\n\n')
              : null
          setPreviewContent(text)
          setStage('preview')
        } else if (step1?.status === 'failed') {
          stopPolling()
          setError('Step 1 failed to generate research. Please try again.')
          setStage('form')
        }
      } catch {
        // keep polling
      }
    }, 2000)
  }

  useEffect(() => () => stopPolling(), [])

  // ─── Actions ───────────────────────────────────────────────────────────────

  const campaignReady = mode !== 'campaign' || (profileId !== '' && purpose.trim() !== '')

  async function handleStart() {
    if (!campaignReady) return
    setError(null)
    const videoConfig = {
      platform,
      duration_min_seconds: durationMin,
      duration_max_seconds: durationMax,
      video_split_percent: videoSplitPercent,
    }
    // Every generate is a fresh start: preview flow — run step 1 only, then
    // wait for approval. Resuming an existing run happens from the pipeline page.
    setStage('waiting')
    try {
      const res =
        mode === 'campaign'
          ? await startRun(CAMPAIGN_DOMAIN, true, true, videoConfig, profileId, purpose.trim())
          : await startRun(domain, true, true, videoConfig)
      const run = { domain: res.domain, run_id: res.run_id }
      setPendingRun(run)
      await waitForStep1(run)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong')
      setStage('form')
    }
  }

  function handleApprove() {
    if (!pendingRun) return
    onClose?.()
    navigate(`/tasks/${pendingRun.domain}/${pendingRun.run_id}`)
  }

  async function handleRegenerate() {
    if (!pendingRun) return
    setStage('regenerating')
    setPreviewContent(null)
    try {
      await runStep(pendingRun.domain, pendingRun.run_id, '1', true)
      await waitForStep1(pendingRun)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong')
      setStage('preview')
    }
  }

  async function handleCancel() {
    stopPolling()
    // Delete the workspace so it doesn't appear in the runs list
    if (pendingRun) {
      try { await deleteRun(pendingRun.domain, pendingRun.run_id) } catch { /* best-effort */ }
    }
    setPendingRun(null)
    setPreviewContent(null)
    setError(null)
    setStage('form')
    onClose?.()
  }

  // ─── Render ────────────────────────────────────────────────────────────────

  // Preview / regenerating: full-width card
  if (stage === 'preview' || stage === 'regenerating') {
    return (
      <Card className="w-full max-w-2xl">
        <CardHeader>
          <div className="flex items-center justify-between">
            <div>
              <CardTitle>Research Overview</CardTitle>
              <CardDescription>
                {stage === 'regenerating'
                  ? 'Generating a new topic…'
                  : 'Review the topic, then open the pipeline to run the remaining steps.'}
              </CardDescription>
            </div>
            <CloseButton onClick={handleCancel} />
          </div>
        </CardHeader>

        <CardContent className="space-y-5">
          {stage === 'regenerating' ? (
            <Spinner label="Generating new topic…" />
          ) : (
            <>
              <ScrollArea className="h-80 rounded-lg border p-4 bg-muted/30">
                {previewContent
                  ? <MarkdownViewer content={previewContent} />
                  : <p className="text-sm text-muted-foreground">No content available.</p>
                }
              </ScrollArea>

              {error && <p className="text-sm text-destructive">{error}</p>}

              <div className="flex flex-wrap gap-2">
                <Button variant="outline" className="gap-1.5" onClick={handleRegenerate}>
                  <RefreshCw className="w-3.5 h-3.5" />
                  Try Different Topic
                </Button>
                <div className="hidden sm:block sm:flex-1" />
                <Button variant="ghost" onClick={handleCancel}>Cancel</Button>
                <Button onClick={handleApprove}>Approve & Open Pipeline</Button>
              </div>
            </>
          )}
        </CardContent>
      </Card>
    )
  }

  // Waiting: step 1 running
  if (stage === 'waiting') {
    return (
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle>Generating Research</CardTitle>
          <CardDescription>
            {mode === 'campaign'
              ? <>Writing the campaign for <strong>{profiles?.find((p) => p.id === profileId)?.name ?? 'your business'}</strong>…</>
              : <>Researching the topic for <strong>{domain.replace('_', ' ')}</strong>…</>}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <Spinner label="This usually takes 20–40 seconds." />
          <Button variant="outline" className="w-full mt-2" onClick={handleCancel}>Cancel</Button>
        </CardContent>
      </Card>
    )
  }

  // Default: form
  return (
    <Card className="w-full max-w-sm">
      <CardHeader>
        <div className="flex items-center justify-between">
          <div>
            <CardTitle>New Pipeline Run</CardTitle>
            <CardDescription>Select a domain to generate a research topic for approval.</CardDescription>
          </div>
          {onClose && <CloseButton onClick={onClose} />}
        </div>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="space-y-1.5">
          <Label>What is this video for?</Label>
          <div className="flex gap-1.5">
            <button
              type="button"
              onClick={() => handleModeChange('topic')}
              className={`flex-1 px-3 py-1.5 rounded-md border text-xs font-medium transition-colors ${
                mode === 'topic'
                  ? 'bg-primary text-primary-foreground border-primary'
                  : 'bg-background text-foreground border-input hover:bg-muted/50'
              }`}
            >
              Topic
            </button>
            <button
              type="button"
              onClick={() => handleModeChange('campaign')}
              className={`flex-1 px-3 py-1.5 rounded-md border text-xs font-medium transition-colors ${
                mode === 'campaign'
                  ? 'bg-primary text-primary-foreground border-primary'
                  : 'bg-background text-foreground border-input hover:bg-muted/50'
              }`}
            >
              Campaign
            </button>
          </div>
        </div>

        <div className="space-y-1.5">
          <Label>Platform</Label>
          <div className="flex flex-wrap gap-1.5">
            {availablePlatforms.map((p) => (
              <button
                key={p.value}
                type="button"
                onClick={() => handlePlatformChange(p.value)}
                className={`px-3 py-1.5 rounded-md border text-xs font-medium transition-colors ${
                  platform === p.value
                    ? 'bg-primary text-primary-foreground border-primary'
                    : 'bg-background text-foreground border-input hover:bg-muted/50'
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">
            {platformSpec(platform).width}×{platformSpec(platform).height} · {platformSpec(platform).resolution}
            {mode === 'campaign' && ' · Campaign videos are short-form only'}
          </p>
        </div>

        {mode === 'topic' ? (
          <div className="space-y-1.5">
            <Label>Domain</Label>
            <Select value={domain} onValueChange={setDomain}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {SUPPORTED_DOMAINS.map((d) => (
                  <SelectItem key={d.value} value={d.value}>{d.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            {DOMAIN_DESCRIPTIONS[domain] && (
              <div className="rounded-lg bg-muted/50 border px-3 py-2.5 space-y-1.5">
                <p className="text-xs text-foreground leading-relaxed">{DOMAIN_DESCRIPTIONS[domain].role}</p>
                <p className="text-xs text-muted-foreground leading-relaxed">{DOMAIN_DESCRIPTIONS[domain].task}</p>
              </div>
            )}
          </div>
        ) : (
          <>
            <div className="space-y-1.5">
              <Label>Business</Label>
              {profiles === null ? (
                <Skeleton className="h-9 w-full" />
              ) : profiles.length === 0 ? (
                <div className="rounded-lg bg-muted/50 border px-3 py-2.5 space-y-1.5">
                  <p className="text-xs text-foreground leading-relaxed">You don't have a Business Profile yet.</p>
                  <Link to="/profiles/new" className="text-xs font-medium text-primary hover:underline">
                    Create your first business profile →
                  </Link>
                </div>
              ) : (
                <Select value={profileId} onValueChange={setProfileId}>
                  <SelectTrigger>
                    <SelectValue placeholder="Select a business" />
                  </SelectTrigger>
                  <SelectContent>
                    {profiles.map((p) => (
                      <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
            </div>

            <div className="space-y-1.5">
              <Label>What's the occasion?</Label>
              <Textarea
                value={purpose}
                onChange={(e) => setPurpose(e.target.value)}
                placeholder="e.g. Black Friday 40% off sale, Halloween event, grand opening, owner's birthday…"
                rows={3}
              />
            </div>
          </>
        )}

        <div className="space-y-1.5">
          <div className="flex items-center justify-between">
            <Label>Video Length</Label>
            <span className="text-xs text-muted-foreground">{formatDurationRange(platform, durationMin, durationMax)}</span>
          </div>
          <Slider
            min={platformSpec(platform).durationMinSeconds}
            max={platformSpec(platform).durationMaxSeconds}
            step={platformSpec(platform).durationDisplayUnit === 'minutes' ? 60 : 1}
            value={durationRange}
            onValueChange={(v: number[]) => setDurationRange([v[0], v[1]])}
          />
        </div>

        <div className="space-y-1.5">
          <div className="flex items-center justify-between">
            <Label>Video / Image Split</Label>
            <span className="text-xs text-muted-foreground">{videoSplitPercent}% video / {100 - videoSplitPercent}% image</span>
          </div>
          <Slider
            min={0}
            max={100}
            step={5}
            value={[videoSplitPercent]}
            onValueChange={(v: number[]) => setVideoSplitPercent(v[0])}
          />
          <p className="text-xs text-muted-foreground">% of the final video that is animated — the rest stays as static images.</p>
        </div>

        <div className="space-y-1.5">
          <Label>Estimated Cost</Label>
          {costLoading || !costEstimate ? (
            <Skeleton className="h-5 w-32" />
          ) : (
            <p className="text-sm text-foreground">
              ${costEstimate.min_cost.toFixed(2)} – ${costEstimate.max_cost.toFixed(2)}
            </p>
          )}
        </div>

        {error && <p className="text-sm text-destructive">{error}</p>}

        <Button className="w-full" onClick={handleStart} disabled={!campaignReady}>
          Generate Preview
        </Button>
      </CardContent>
    </Card>
  )
}
