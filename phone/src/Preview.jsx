import { useEffect, useState } from 'react'
import Deck from './Deck'

// Made-up content, so the preview never shows real messages.
export const SAMPLE = {
  spotify: { status: 'paused', title: 'Song title', artist: 'Artist', art: null, duration: 214000, position: 72000, shuffle: false, repeat: true },
  system: { volume: 60, muted: false, recording: false },
  stats: { cpu: 24, temperature: 48, memory: 61, disk: 54, battery: 88, charging: false, download: 820000, upload: 64000 },
  whatsapp: { unread: 2, messages: [
    { id: 1, sender: 'Sam', text: 'Are we still on for tonight?', time: Date.now() },
    { id: 2, sender: 'Alex', group: 'Weekend', text: 'Found a place with parking', time: Date.now() - 600000 },
  ] },
  desktops: { desktops: [
    { id: 1, key: 'a', display: 1, number: 1, current: true, apps: ['Google Chrome'], title: 'Inbox', name: '', picture: null },
    { id: 2, key: 'b', display: 1, number: 2, current: false, apps: ['Code', 'Terminal'], title: 'main.py', name: 'Work', picture: null },
    { id: 3, key: 'c', display: 1, number: 3, current: false, apps: ['Spotify'], title: '', name: 'Music', picture: null },
    { id: 4, key: 'd', display: 1, number: 4, current: false, apps: [], title: '', name: '', picture: null },
  ] },
  shelf: { items: [
    { id: 'a', kind: 'file', name: 'Report.pdf', size: 2400000, added: 0 },
    { id: 'b', kind: 'folder', name: 'Photos', size: 48000000, added: 0 },
    { id: 'c', kind: 'text', name: 'Address', text: '12 High Street', size: 14, added: 0 },
  ] },
  clipboard: { entries: [
    { id: 'a', kind: 'text', text: 'Meeting moved to 4pm', added: Date.now() / 1000 - 30 },
    { id: 'b', kind: 'files', names: ['Invoice.pdf'], added: Date.now() / 1000 - 900 },
    { id: 'c', kind: 'text', text: 'https://example.com/a-long-link', added: Date.now() / 1000 - 7200 },
  ] },
  sessions: { installed: true, sessions: [
    { id: 'a', project: 'website', branch: 'main', title: 'Fix the checkout button', state: 'waiting', since: 40 },
    { id: 'b', project: 'api', branch: 'feat/search', title: 'Add search to orders', state: 'working', since: 300 },
  ] },
  notes: { connected: true, open: null, notes: [
    { id: 'a', title: 'Shopping', edited: Date.now() },
    { id: 'b', title: 'Ideas for the weekend', edited: Date.now() - 900000 },
  ] },
}

/** Shown in a frame on the settings page, which sends it each change. */
export default function Preview() {
  const [view, setView] = useState(null) // { settings, screen }
  useEffect(() => {
    const receive = (event) => { if (event.origin === location.origin && event.data.settings) setView(event.data) }
    window.addEventListener('message', receive)
    window.parent.postMessage('preview-ready', location.origin)
    return () => window.removeEventListener('message', receive)
  }, [])
  if (!view) return null
  return <Deck apps={{ ...SAMPLE, look: view.settings }} shown={view.screen} connected send={() => {}} />
}
