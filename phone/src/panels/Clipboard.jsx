import { useEffect, useState } from 'react'
import { Ellipsis, Files, Trash2, X } from 'lucide-react'
import Dialog from '../Dialog'
import usePicture from '../usePicture'
import useLeaving from '../useLeaving'

function ago(seconds) {
  const gone = Date.now() / 1000 - seconds
  if (gone < 60) return 'now'
  if (gone < 3600) return `${Math.floor(gone / 60)}m`
  if (gone < 86400) return `${Math.floor(gone / 3600)}h`
  return `${Math.floor(gone / 86400)}d`
}

function Entry({ entry, send, read, leaving, leave }) {
  const src = usePicture(entry.kind === 'picture' && `/clipboard/${entry.id}.png`)
  const label = entry.kind === 'text' ? entry.text : entry.kind === 'files' ? entry.names.join(', ') : 'Picture'
  return (
    <li className={`row ${leaving ? 'leaving' : ''}`}>
      <button className="clip" aria-label={`Copy ${label}`} onClick={() => send('clipboard', 'copy', entry.id)}>
        {entry.kind === 'picture' && <span className="thumb">{src && <img src={src} alt="" />}</span>}
        {entry.kind === 'files' && <Files size={18} aria-hidden className="quiet" />}
        <span className="body">{entry.kind === 'picture' ? 'Picture' : label}</span>
        <time>{ago(entry.added)}</time>
      </button>
      {/* An empty slot when there's no more to read, so the buttons line up from row to row. */}
      {entry.long ? <button className="icon-button" aria-label="Read all of it" onClick={() => read(entry.id)}><Ellipsis size={18} /></button>
        : <span className="icon-slot" />}
      <button className="icon-button" aria-label="Remove from the history" onClick={() => leave(entry.id, () => send('clipboard', 'remove', entry.id))}><X size={17} /></button>
    </li>
  )
}

/** Everything copied on the Mac. Tap one to copy it again, then Command-V on the Mac. */
export default function Clipboard({ state, send }) {
  const { entries = [] } = state
  const [clearing, setClearing] = useState(false)
  const [reading, setReading] = useState(null)
  const [leaving, leave] = useLeaving()

  // The whole of a long text arrives on its own, when asked for.
  useEffect(() => {
    const onClip = ({ detail }) => setReading(detail.text)
    window.addEventListener('mac-clip', onClip)
    return () => window.removeEventListener('mac-clip', onClip)
  }, [])

  return (
    <section className="glass clipboard" aria-label="Clipboard history">
      <h2>Clipboard
        {entries.length > 0 && <span className="actions">{clearing
          ? <button className="text-button danger" onClick={() => { send('clipboard', 'clear'); setClearing(false) }}>Forget all</button>
          : <button className="icon-button" aria-label="Forget everything" onClick={() => setClearing(true)}><Trash2 size={17} /></button>}</span>}
      </h2>
      {entries.length
        ? <ul>{entries.map((entry) => <Entry key={entry.id} entry={entry} send={send} read={(id) => send('clipboard', 'read', id)}
          leaving={leaving.has(entry.id)} leave={leave} />)}</ul>
        : <p className="quiet">Copy something on your Mac and it appears here for 30 minutes. Passwords are skipped.</p>}
      {reading !== null && <Dialog title="Copied text" close={() => setReading(null)}><p className="full-text">{reading}</p></Dialog>}
    </section>
  )
}
