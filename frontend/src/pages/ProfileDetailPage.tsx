import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, Film, ImageIcon, Trash2, Upload } from 'lucide-react'
import {
  createBusinessProfile,
  deleteBusinessMedia,
  deleteBusinessProfile,
  getBusinessProfile,
  listBusinessMedia,
  updateBusinessProfile,
  uploadBusinessMedia,
} from '@/api/tasks'
import type { BusinessMediaItem, BusinessProfile, BusinessProfileFields } from '@/api/tasks'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { Skeleton } from '@/components/ui/skeleton'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'

type Tab = 'details' | 'media'

const EMPTY_FIELDS: BusinessProfileFields = {
  name: '', address: '', website: '', google_maps_url: '', description: '', industry: '',
}

// ─── Details tab ────────────────────────────────────────────────────────────

function DetailsTab({
  profile,
  isNew,
  onSaved,
  onDeleted,
}: {
  profile: BusinessProfile | null
  isNew: boolean
  onSaved: (p: BusinessProfile) => void
  onDeleted: () => void
}) {
  const [fields, setFields] = useState<BusinessProfileFields>(
    profile
      ? {
          name: profile.name, address: profile.address, website: profile.website,
          google_maps_url: profile.google_maps_url, description: profile.description, industry: profile.industry,
        }
      : EMPTY_FIELDS,
  )
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)

  function set<K extends keyof BusinessProfileFields>(key: K, value: string) {
    setFields((f) => ({ ...f, [key]: value }))
  }

  async function handleSave() {
    setSaving(true)
    setError(null)
    try {
      const saved = isNew
        ? await createBusinessProfile(fields)
        : await updateBusinessProfile(profile!.id, fields)
      onSaved(saved)
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      setError(detail ?? 'Failed to save. Please try again.')
    } finally {
      setSaving(false)
    }
  }

  async function handleDelete() {
    if (!profile) return
    await deleteBusinessProfile(profile.id)
    onDeleted()
  }

  return (
    <div className="space-y-4 max-w-lg">
      <div className="space-y-1.5">
        <Label>Name</Label>
        <Input value={fields.name} onChange={(e) => set('name', e.target.value)} placeholder="Rosa's Bakery" />
      </div>
      <div className="space-y-1.5">
        <Label>Industry</Label>
        <Input value={fields.industry} onChange={(e) => set('industry', e.target.value)} placeholder="Bakery" />
      </div>
      <div className="space-y-1.5">
        <Label>Description</Label>
        <Textarea
          value={fields.description}
          onChange={(e) => set('description', e.target.value)}
          placeholder="A cozy neighborhood bakery known for sourdough and pastries."
          rows={3}
        />
      </div>
      <div className="space-y-1.5">
        <Label>Address</Label>
        <Input value={fields.address} onChange={(e) => set('address', e.target.value)} placeholder="12 Main St" />
      </div>
      <div className="space-y-1.5">
        <Label>Website</Label>
        <Input value={fields.website} onChange={(e) => set('website', e.target.value)} placeholder="https://rosasbakery.example" />
      </div>
      <div className="space-y-1.5">
        <Label>Google Maps link</Label>
        <Input
          value={fields.google_maps_url}
          onChange={(e) => set('google_maps_url', e.target.value)}
          placeholder="https://maps.app.goo.gl/..."
        />
      </div>

      {error && <p className="text-sm text-destructive">{error}</p>}

      <div className="flex items-center justify-between pt-2">
        <Button onClick={handleSave} disabled={saving || !fields.name?.trim()}>
          {saving ? 'Saving…' : isNew ? 'Create' : 'Save changes'}
        </Button>
        {!isNew && (
          <Button variant="ghost" className="text-destructive hover:text-destructive" onClick={() => setConfirmDelete(true)}>
            <Trash2 className="w-4 h-4 mr-1.5" /> Delete
          </Button>
        )}
      </div>

      <Dialog open={confirmDelete} onOpenChange={setConfirmDelete}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>Delete this business profile?</DialogTitle>
          </DialogHeader>
          <p className="text-sm text-muted-foreground">
            This permanently deletes <span className="font-medium text-foreground">{profile?.name}</span> and all its
            uploaded media. This cannot be undone.
          </p>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirmDelete(false)}>Cancel</Button>
            <Button variant="destructive" onClick={handleDelete}>Delete</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

// ─── Media Library tab ──────────────────────────────────────────────────────

function MediaCard({ item, onDelete }: { item: BusinessMediaItem; onDelete: () => void }) {
  return (
    <div className="relative group rounded-lg border bg-card overflow-hidden">
      <div className="h-32 bg-muted flex items-center justify-center">
        {item.kind === 'image' ? (
          <img src={item.url} alt={item.filename} className="w-full h-full object-cover" />
        ) : (
          <Film className="w-8 h-8 text-muted-foreground" />
        )}
      </div>
      <div className="p-2 space-y-0.5">
        <p className="text-xs font-medium truncate" title={item.filename}>{item.filename}</p>
        {item.kind === 'image' ? (
          <p className="text-[11px] text-muted-foreground line-clamp-2">{item.caption ?? 'No caption yet'}</p>
        ) : (
          <p className="text-[11px] text-muted-foreground">Not yet used in video generation</p>
        )}
      </div>
      <button
        onClick={onDelete}
        className="absolute top-1.5 right-1.5 p-1 rounded-full bg-background/90 border opacity-0 group-hover:opacity-100 transition-opacity hover:text-destructive"
        title="Delete"
      >
        <Trash2 className="w-3.5 h-3.5" />
      </button>
    </div>
  )
}

function MediaTab({ profileId }: { profileId: string }) {
  const [items, setItems] = useState<BusinessMediaItem[] | null>(null)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  async function refresh() {
    setItems(await listBusinessMedia(profileId))
  }

  useEffect(() => {
    refresh()
  }, [profileId])

  async function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setUploading(true)
    setError(null)
    try {
      await uploadBusinessMedia(profileId, file)
      await refresh()
    } catch (err) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      setError(detail ?? 'Upload failed. Please try again.')
    } finally {
      setUploading(false)
    }
  }

  async function handleDelete(itemId: string) {
    await deleteBusinessMedia(profileId, itemId)
    await refresh()
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <Button onClick={() => fileInputRef.current?.click()} disabled={uploading}>
          <Upload className="w-4 h-4 mr-1.5" />
          {uploading ? 'Uploading…' : 'Upload photo or video'}
        </Button>
        <input ref={fileInputRef} type="file" accept="image/*,video/*" className="hidden" onChange={handleFileChange} />
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}

      {items === null ? (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-44 rounded-lg" />)}
        </div>
      ) : items.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-16 text-center text-muted-foreground">
          <ImageIcon className="w-10 h-10 mb-3" />
          <p className="text-sm">No media uploaded yet.</p>
          <p className="text-xs mt-1">
            Uploaded photos are automatically matched to relevant scenes in campaign videos.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {items.map((item) => (
            <MediaCard key={item.id} item={item} onDelete={() => handleDelete(item.id)} />
          ))}
        </div>
      )}
    </div>
  )
}

// ─── Page ───────────────────────────────────────────────────────────────────

export default function ProfileDetailPage() {
  const { profileId } = useParams<{ profileId: string }>()
  const navigate = useNavigate()
  const isNew = profileId === 'new'

  const [profile, setProfile] = useState<BusinessProfile | null>(null)
  const [loading, setLoading] = useState(!isNew)
  const [tab, setTab] = useState<Tab>('details')

  useEffect(() => {
    if (isNew || !profileId) return
    getBusinessProfile(profileId)
      .then(setProfile)
      .finally(() => setLoading(false))
  }, [profileId, isNew])

  if (loading) {
    return (
      <div className="max-w-3xl mx-auto px-4 py-8">
        <Skeleton className="h-8 w-48 mb-6" />
        <Skeleton className="h-64 w-full" />
      </div>
    )
  }

  return (
    <div className="max-w-3xl mx-auto px-4 py-8">
      <button
        onClick={() => navigate('/profiles')}
        className="flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground transition-colors mb-4"
      >
        <ArrowLeft className="w-4 h-4" /> Business Profiles
      </button>

      <h1 className="text-2xl font-semibold tracking-tight mb-6">
        {isNew ? 'New Business Profile' : profile?.name}
      </h1>

      {!isNew && (
        <div className="flex gap-1.5 mb-6">
          <button
            onClick={() => setTab('details')}
            className={`px-3 py-1.5 rounded-md border text-xs font-medium transition-colors ${
              tab === 'details'
                ? 'bg-primary text-primary-foreground border-primary'
                : 'bg-background text-foreground border-input hover:bg-muted/50'
            }`}
          >
            Details
          </button>
          <button
            onClick={() => setTab('media')}
            className={`px-3 py-1.5 rounded-md border text-xs font-medium transition-colors ${
              tab === 'media'
                ? 'bg-primary text-primary-foreground border-primary'
                : 'bg-background text-foreground border-input hover:bg-muted/50'
            }`}
          >
            Media Library
          </button>
        </div>
      )}

      {isNew || tab === 'details' ? (
        <DetailsTab
          profile={profile}
          isNew={isNew}
          onSaved={(saved) => {
            if (isNew) {
              navigate(`/profiles/${saved.id}`, { replace: true })
            } else {
              setProfile(saved)
            }
          }}
          onDeleted={() => navigate('/profiles')}
        />
      ) : (
        <MediaTab profileId={profile!.id} />
      )}
    </div>
  )
}
