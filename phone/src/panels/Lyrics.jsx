import { useEffect, useLayoutEffect, useRef, useState } from 'react'

const LEAD = 250 // ms: light a line a moment early, as karaoke does, so it never feels late

/** The words of the song playing now, with the line being sung lit up and kept in the middle. */
export default function Lyrics({ id, position, send }) {
  const [words, setWords] = useState(null)
  const box = useRef(null)
  const list = useRef(null)

  useEffect(() => {
    setWords(null)
    if (!id) return
    const onLyrics = ({ detail }) => { if (detail.id === id) setWords(detail) }
    window.addEventListener('mac-lyrics', onLyrics)
    send('spotify', 'lyrics', id)
    return () => window.removeEventListener('mac-lyrics', onLyrics)
  }, [id]) // eslint-disable-line react-hooks/exhaustive-deps

  const lines = words?.lines
  let current = -1
  if (lines) for (let i = 0; i < lines.length && lines[i][0] <= position + LEAD; i++) current = i

  // Slide the list so the current line sits in the middle of the window.
  useLayoutEffect(() => {
    const line = list.current?.children[Math.max(0, current)]
    if (!line) return
    const offset = line.offsetTop + line.offsetHeight / 2 - box.current.clientHeight / 2
    list.current.style.translate = `0 ${-offset}px` // always in the middle, clear of the faded edges
  }, [current, lines])

  if (!lines) return null
  return (
    <div className="lyrics" ref={box} aria-live="off">
      <ol ref={list}>{lines.map(([ms, text], i) => (
        <li key={`${ms}-${i}`} className={i === current ? 'sung' : i < current ? 'gone' : ''}
          aria-current={i === current ? 'true' : undefined}>{text || '♪'}</li>))}</ol>
    </div>
  )
}
