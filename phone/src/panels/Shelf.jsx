import { useState } from 'react'
import { ClipboardPaste, Copy, File, Folder, Trash2, Type, X } from 'lucide-react'
import usePicture from '../usePicture'
import useLeaving from '../useLeaving'

export function size(bytes) {
  if (bytes < 1000) return `${bytes} B`
  const units = ['KB', 'MB', 'GB']
  let amount = bytes / 1000
  let unit = 0
  while (amount >= 1000 && unit < units.length - 1) { amount /= 1000; unit++ }
  return `${amount < 10 ? amount.toFixed(1) : Math.round(amount)} ${units[unit]}`
}

const ICONS = { file: File, folder: Folder, text: Type }

function Item({ item, send, leaving, leave }) {
  const src = usePicture(item.kind === 'picture' && `/shelf/${item.id}`)
  const Icon = ICONS[item.kind] ?? File
  return (
    // data-shelf-id lets the Mac's cursor pick the item up and drag it off the phone.
    <li className={`shelf-item row ${leaving ? 'leaving' : ''}`} data-shelf-id={item.id}>
      <span className="thumb">{src ? <img src={src} alt="" draggable={false} /> : <Icon size={22} aria-hidden />}</span>
      <span className="label">
        <span className="name">{item.kind === 'text' ? item.text : item.name}</span>
        <small>{item.kind === 'text' ? 'Text' : item.kind === 'folder' ? `Folder, ${size(item.size)}` : size(item.size)}</small>
      </span>
      <button className="icon-button" aria-label={`Copy ${item.name}`} onClick={() => send('shelf', 'copy', item.id)}><Copy size={18} /></button>
      <button className="icon-button" aria-label={`Remove ${item.name}`} onClick={() => leave(item.id, () => send('shelf', 'remove', item.id))}><X size={18} /></button>
    </li>
  )
}

/** Files, pictures and text put aside from the Mac. Drag them in across the edge, or paste. */
export default function Shelf({ state, send }) {
  const { items = [] } = state
  const [clearing, setClearing] = useState(false)
  const [leaving, leave] = useLeaving()
  return (
    <section className="glass shelf" aria-label="Shelf">
      <h2>Shelf
        <span className="actions">
          {items.length > 0 && (clearing
            ? <button className="text-button danger" onClick={() => { send('shelf', 'clear'); setClearing(false) }}>Remove all</button>
            : <button className="icon-button" aria-label="Remove everything" onClick={() => setClearing(true)}><Trash2 size={17} /></button>)}
          <button className="icon-button" aria-label="Paste from your Mac" onClick={() => { setClearing(false); send('shelf', 'paste') }}><ClipboardPaste size={18} /></button>
        </span>
      </h2>
      {items.length
        ? <ul>{items.map((item) => <Item key={item.id} item={item} send={send} leaving={leaving.has(item.id)} leave={leave} />)}</ul>
        : <p className="quiet drop-hint">Drag files here across the edge, or copy something on your Mac and tap paste.</p>}
      <div className="drop-cover" aria-hidden>Drop here</div>
    </section>
  )
}
