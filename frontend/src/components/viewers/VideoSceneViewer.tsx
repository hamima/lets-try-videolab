import { useEffect, useRef, useState } from 'react'
import { ChevronDown, ChevronRight, Loader2, Play, RefreshCw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { animateAsset, getAnimateStatus } from '@/api/tasks'

const ANIMATE_POLL_INTERVAL_MS = 3000

interface VideoItem {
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
}

function formatKenBurns(direction: string | null): string {
  if (!direction) return 'Ken Burns'
  const label = direction
    .split('_')
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ')
  return `Ken Burns: ${label}`
}

interface Props {
  videos: VideoItem[]
  domain: string
  runId: string
}

// Group flat asset list into scenes → assets
function groupVideos(videos: VideoItem[]) {
  const sceneMap = new Map<string, Map<string, VideoItem>>()
  for (const v of videos) {
    if (!sceneMap.has(v.scene_id)) sceneMap.set(v.scene_id, new Map())
    sceneMap.get(v.scene_id)!.set(v.asset_id, v)
  }
  return Array.from(sceneMap.entries()).map(([scene_id, assetMap]) => ({
    scene_id,
    assets: Array.from(assetMap.entries()).map(([asset_id, item]) => ({ asset_id, item })),
  }))
}

// ─── Asset video card ───────────────────────────────────────────────────────

function AssetVideoCard({
  item,
  domain,
  runId,
}: {
  item: VideoItem
  domain: string
  runId: string
}) {
  const [videoUrl, setVideoUrl] = useState(item.video_url)
  const [animating, setAnimating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const cancelledRef = useRef(false)
  useEffect(() => () => { cancelledRef.current = true }, [])

  async function handleAnimate() {
    setAnimating(true)
    setError(null)
    try {
      await animateAsset(domain, runId, item.scene_id, item.asset_id)
      // Poll rather than await the render inline — it can run for minutes
      // (RunPod polling alone up to 10), long enough that the browser/proxy
      // would otherwise time the request out before the backend replies.
      while (!cancelledRef.current) {
        await new Promise((resolve) => setTimeout(resolve, ANIMATE_POLL_INTERVAL_MS))
        const status = await getAnimateStatus(domain, runId, item.scene_id, item.asset_id)
        if (status.status === 'done') {
          setVideoUrl(status.url + '?t=' + Date.now())
          break
        }
        if (status.status === 'failed') {
          setError(status.error)
          break
        }
      }
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      setError(detail ?? 'Animation failed. Please try again.')
    } finally {
      if (!cancelledRef.current) setAnimating(false)
    }
  }

  return (
    <div className="space-y-2">
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
        <div className="rounded-md overflow-hidden border bg-muted h-48">
          {item.thumbnail_url ? (
            <img src={item.thumbnail_url} alt={item.label} className="w-full h-full object-cover" />
          ) : (
            <div className="w-full h-full flex items-center justify-center text-xs text-muted-foreground">
              No source
            </div>
          )}
        </div>
        <div className="rounded-md border bg-muted/20 p-2 h-48 overflow-y-auto">
          {item.prompt ? (
            <p className="text-xs leading-relaxed whitespace-pre-wrap">{item.prompt}</p>
          ) : (
            <span className="text-xs text-muted-foreground">No prompt</span>
          )}
        </div>
        <div className="rounded-md overflow-hidden border bg-muted h-48 flex items-center justify-center">
          {videoUrl ? (
            <video controls className="w-full h-full object-cover" src={videoUrl}>
              Your browser does not support the video element.
            </video>
          ) : (
            <span className="text-xs text-muted-foreground px-2 text-center">Not animated yet</span>
          )}
        </div>
      </div>
      <div className="flex items-center gap-2 flex-wrap">
        <Button
          size="sm"
          variant="outline"
          className="gap-1.5"
          disabled={animating}
          onClick={handleAnimate}
        >
          {animating ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
          ) : videoUrl ? (
            <RefreshCw className="w-3.5 h-3.5" />
          ) : (
            <Play className="w-3.5 h-3.5" />
          )}
          {animating ? 'Animating…' : videoUrl ? 'Re-animate' : 'Animate'}
        </Button>
        {item.asset_type !== 'ai_video' && (
          <span className="inline-block text-[11px] font-medium text-muted-foreground border rounded-full px-2.5 py-1 bg-muted/40">
            {formatKenBurns(item.ken_burns)}
            {item.intensity != null && ` · ${item.intensity}`}
            {item.duration && ` · ${item.duration}`}
          </span>
        )}
        {error && <span className="text-xs text-destructive">{error}</span>}
      </div>
    </div>
  )
}

// ─── Main viewer ───────────────────────────────────────────────────────────────

export default function VideoSceneViewer({ videos, domain, runId }: Props) {
  const scenes = groupVideos(videos)
  const [expandedScenes, setExpandedScenes] = useState<Set<string>>(
    () => new Set(scenes[0] ? [scenes[0].scene_id] : []),
  )

  if (scenes.length === 0) {
    return <p className="text-sm text-muted-foreground">No assets ready to animate yet.</p>
  }

  function toggleScene(id: string) {
    setExpandedScenes((prev) => {
      const n = new Set(prev)
      n.has(id) ? n.delete(id) : n.add(id)
      return n
    })
  }

  return (
    <div className="space-y-2">
      {scenes.map(({ scene_id, assets }) => {
        const open = expandedScenes.has(scene_id)
        return (
          <div key={scene_id} className="border rounded-lg overflow-hidden">
            <button
              onClick={() => toggleScene(scene_id)}
              className="w-full flex items-center justify-between px-4 py-2.5 bg-muted/40 hover:bg-muted/70 transition-colors text-left"
            >
              <span className="text-xs font-bold uppercase tracking-widest text-foreground">
                Scene {scene_id}
                <span className="ml-2 font-normal text-muted-foreground normal-case tracking-normal">
                  {assets.length} asset{assets.length !== 1 ? 's' : ''}
                </span>
              </span>
              {open ? (
                <ChevronDown className="w-3.5 h-3.5 text-muted-foreground" />
              ) : (
                <ChevronRight className="w-3.5 h-3.5 text-muted-foreground" />
              )}
            </button>

            {open && (
              <div className="p-4 grid grid-cols-1 gap-4">
                {assets.map(({ asset_id, item }) => (
                  <div key={asset_id}>
                    <p className="text-[11px] font-semibold uppercase tracking-widest text-muted-foreground mb-2">
                      Asset {asset_id}
                    </p>
                    <AssetVideoCard item={item} domain={domain} runId={runId} />
                  </div>
                ))}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
