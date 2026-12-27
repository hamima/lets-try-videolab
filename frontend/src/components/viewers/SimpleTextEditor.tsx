import { useEffect, useState } from 'react'
import { AutoTextarea, SaveFooter } from './ResearchEditor'

// ─── Simple single-field text editor ───────────────────────────────────────
//
// For plain-text ("text"/"markdown" kind) step outputs that are just one
// freeform field — e.g. the Music Prompt (step 12) — rather than the
// structured sections/scenes/captions the other editors handle. Mirrors
// ResearchEditor's dirty/saving/saved pattern but for a single AutoTextarea.

interface Props {
  content: string
  onSave: (content: string) => Promise<void>
}

export default function SimpleTextEditor({ content: initial, onSave }: Props) {
  const [content, setContent] = useState(initial)
  const [dirty, setDirty]     = useState(false)
  const [saving, setSaving]   = useState(false)
  const [saved, setSaved]     = useState(false)

  useEffect(() => {
    setContent(initial)
    setDirty(false)
    setSaved(false)
  }, [initial])

  function update(v: string) {
    setContent(v)
    setDirty(true)
    setSaved(false)
  }

  async function handleSave() {
    setSaving(true)
    try {
      await onSave(content)
      setDirty(false)
      setSaved(true)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-5">
      <AutoTextarea value={content} onChange={update} />
      <SaveFooter dirty={dirty} saving={saving} saved={saved} onSave={handleSave} />
    </div>
  )
}
