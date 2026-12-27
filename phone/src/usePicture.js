import { useEffect, useRef, useState } from 'react'
import { getToken } from './useRemote'

/** Fetches a picture from the Mac. The token goes in a header, which an <img> can't send.
 * Give no url to show nothing. */
export default function usePicture(url) {
  const [src, setSrc] = useState(null)
  const shown = useRef(null)
  useEffect(() => {
    if (!url) return
    let cancelled = false
    fetch(url, { headers: { Authorization: `Bearer ${getToken()}` } })
      .then((response) => (response.ok ? response.blob() : null))
      .then((blob) => {
        if (!blob || cancelled) return
        // Keep the old picture up until the new one is ready, so it never flickers.
        if (shown.current) URL.revokeObjectURL(shown.current)
        shown.current = URL.createObjectURL(blob)
        setSrc(shown.current)
      }, () => {})
    return () => { cancelled = true }
  }, [url])
  useEffect(() => () => { if (shown.current) URL.revokeObjectURL(shown.current) }, [])
  return url ? src : null
}
