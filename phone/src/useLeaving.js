import { useCallback, useState } from 'react'

const LEAVE_TIME = 240 // ms, as long as the fold-away in style.css

/** Lets a list row fold away before it's removed. React would otherwise drop it at once,
 * and the rows below would jump up. `leave(id, then)` marks the row, then does `then`. */
export default function useLeaving() {
  const [leaving, setLeaving] = useState(() => new Set())
  const leave = useCallback((id, then) => {
    const quick = matchMedia('(prefers-reduced-motion: reduce)').matches
    setLeaving((old) => new Set(old).add(id))
    setTimeout(then, quick ? 0 : LEAVE_TIME)
    // If the Mac refuses, the row comes back rather than staying folded.
    setTimeout(() => setLeaving((old) => { const next = new Set(old); next.delete(id); return next }), 3000)
  }, [])
  return [leaving, leave]
}
