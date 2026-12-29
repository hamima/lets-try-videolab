import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Building2, Plus } from 'lucide-react'
import { listBusinessProfiles } from '@/api/tasks'
import type { BusinessProfile } from '@/api/tasks'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'

function ProfileCard({ profile, onClick }: { profile: BusinessProfile; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className="w-full text-left rounded-xl border bg-card p-5 hover:border-primary/50 hover:shadow-md transition-all focus:outline-none focus:ring-2 focus:ring-ring"
    >
      <div className="flex items-start justify-between mb-2">
        <p className="text-sm font-medium text-foreground truncate">{profile.name}</p>
        {profile.industry && (
          <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-muted text-muted-foreground shrink-0 ml-2">
            {profile.industry}
          </span>
        )}
      </div>
      {profile.address && <p className="text-xs text-muted-foreground line-clamp-1">{profile.address}</p>}
      {profile.description && (
        <p className="text-xs text-muted-foreground mt-2 line-clamp-2">{profile.description}</p>
      )}
    </button>
  )
}

export default function ProfilesListPage() {
  const navigate = useNavigate()
  const [profiles, setProfiles] = useState<BusinessProfile[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    listBusinessProfiles()
      .then(setProfiles)
      .finally(() => setLoading(false))
  }, [])

  return (
    <div className="max-w-7xl mx-auto px-4 py-8">
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Business Profiles</h1>
          <p className="text-sm text-muted-foreground mt-1">
            {profiles.length} business{profiles.length !== 1 ? 'es' : ''} — used by the Generate flow's Campaign tab
          </p>
        </div>
        <Button onClick={() => navigate('/profiles/new')}>
          <Plus className="w-4 h-4 mr-1.5" />
          New Business Profile
        </Button>
      </div>

      {loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {Array.from({ length: 3 }).map((_, i) => (
            <Skeleton key={i} className="h-28 rounded-xl" />
          ))}
        </div>
      ) : profiles.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-24 text-center">
          <Building2 className="w-12 h-12 text-muted-foreground mb-4" />
          <p className="text-lg font-medium">No business profiles yet</p>
          <p className="text-sm text-muted-foreground mt-1">
            Create one to generate campaign videos for a specific business.
          </p>
          <Button className="mt-4" onClick={() => navigate('/profiles/new')}>
            <Plus className="w-4 h-4 mr-1.5" /> New Business Profile
          </Button>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {profiles.map((p) => (
            <ProfileCard key={p.id} profile={p} onClick={() => navigate(`/profiles/${p.id}`)} />
          ))}
        </div>
      )}
    </div>
  )
}
