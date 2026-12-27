import { useEffect, useRef, useState } from 'react'
import type { ResearchSection } from '@/api/tasks'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'

// ─── Auto-growing textarea ────────────────────────────────────────────────────

export function AutoTextarea({
  value,
  onChange,
  disabled = false,
}: {
  value: string
  onChange: (v: string) => void
  disabled?: boolean
}) {
  const ref = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    if (ref.current) {
      ref.current.style.height = 'auto'
      ref.current.style.height = ref.current.scrollHeight + 'px'
    }
  }, [value])

  return (
    <textarea
      ref={ref}
      value={value}
      onChange={e => onChange(e.target.value)}
      disabled={disabled}
      className="w-full resize-none text-sm leading-relaxed bg-transparent border border-input rounded-md px-3 py-2 focus:outline-none focus:ring-1 focus:ring-ring overflow-hidden disabled:opacity-50 disabled:cursor-not-allowed"
      style={{ minHeight: 40 }}
    />
  )
}

// ─── Save footer (shared) ─────────────────────────────────────────────────────

export function SaveFooter({
  dirty,
  saving,
  saved,
  onSave,
  sticky = true,
}: {
  dirty: boolean
  saving: boolean
  saved: boolean
  onSave: () => void
  /** Pin to the bottom of the scroll area on mobile. Set false for footers
   *  that repeat per-item (e.g. one per expandable scene) — several of
   *  those pinned at once would stack and overlap. */
  sticky?: boolean
}) {
  return (
    <>
      <Separator className={sticky ? 'hidden sm:block' : undefined} />
      <div
        className={
          sticky
            ? `sticky bottom-0 z-10 flex items-center justify-end gap-3 pt-2.5 px-5 -mx-5 border-t bg-background/95 backdrop-blur
               pb-[max(0.625rem,env(safe-area-inset-bottom))]
               sm:static sm:border-0 sm:bg-transparent sm:backdrop-blur-none sm:px-0 sm:mx-0 sm:pt-0 sm:pb-2`
            : 'flex items-center justify-end gap-3 pb-2'
        }
      >
        {saved && !dirty && <span className="text-xs text-emerald-600">Saved</span>}
        <Button size="sm" onClick={onSave} disabled={!dirty || saving}>
          {saving ? 'Saving…' : 'Save Changes'}
        </Button>
      </div>
    </>
  )
}

// ─── Research / Story editor ──────────────────────────────────────────────────

interface Props {
  sections: ResearchSection[]
  onSave: (sections: ResearchSection[]) => Promise<void>
}

export default function ResearchEditor({ sections: initial, onSave }: Props) {
  const [sections, setSections] = useState<ResearchSection[]>(initial)
  const [dirty, setDirty]   = useState(false)
  const [saving, setSaving] = useState(false)
  const [saved, setSaved]   = useState(false)

  useEffect(() => {
    setSections(initial)
    setDirty(false)
    setSaved(false)
  }, [initial])

  function update(idx: number, content: string) {
    setSections(prev => prev.map((s, i) => i === idx ? { ...s, content } : s))
    setDirty(true)
    setSaved(false)
  }

  async function handleSave() {
    setSaving(true)
    try {
      await onSave(sections)
      setDirty(false)
      setSaved(true)
    } finally {
      setSaving(false)
    }
  }

  if (sections.length === 0) {
    return <p className="text-sm text-muted-foreground">No content yet.</p>
  }

  return (
    <div className="space-y-5">
      {sections.map((section, idx) => (
        <div key={idx} className="space-y-1.5">
          <p className="text-[11px] font-semibold uppercase tracking-widest text-muted-foreground select-none">
            {section.label}
          </p>
          <AutoTextarea value={section.content} onChange={v => update(idx, v)} />
        </div>
      ))}
      <SaveFooter dirty={dirty} saving={saving} saved={saved} onSave={handleSave} />
    </div>
  )
}
