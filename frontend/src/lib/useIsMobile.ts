import { useEffect, useState } from 'react'

// Single source of truth for "is this a mobile viewport." Viewport-width
// based for now; a later phase may add detection for an actual
// native/wrapped mobile app (e.g. a Capacitor WebView or injected
// user-agent) — keep that logic confined to this hook so call sites don't
// need to change.
const MOBILE_QUERY = '(max-width: 767px)'

export function useIsMobile(): boolean {
  const [isMobile, setIsMobile] = useState(
    () => typeof window !== 'undefined' && window.matchMedia(MOBILE_QUERY).matches
  )

  useEffect(() => {
    const mql = window.matchMedia(MOBILE_QUERY)
    const onChange = (e: MediaQueryListEvent) => setIsMobile(e.matches)
    mql.addEventListener('change', onChange)
    setIsMobile(mql.matches)
    return () => mql.removeEventListener('change', onChange)
  }, [])

  return isMobile
}
