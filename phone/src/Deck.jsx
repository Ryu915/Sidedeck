import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Maximize, Minimize } from 'lucide-react'
import { IKIGAI } from './ikigai'
import Clipboard from './panels/Clipboard'
import Desktops from './panels/Desktops'
import Launcher from './panels/Launcher'
import Notes from './panels/Notes'
import Sessions from './panels/Sessions'
import Shelf from './panels/Shelf'
import Spotify from './panels/Spotify'
import Stats from './panels/Stats'
import System from './panels/System'
import WhatsApp from './panels/WhatsApp'

/** Hides the browser's bars. Browsers only allow this after a tap.
 * With onlyToEnter, it disappears once the phone is full screen, for screens without quick apps. */
function FullScreenButton({ onlyToEnter = false }) {
  const [full, setFull] = useState(Boolean(document.fullscreenElement))
  useEffect(() => {
    const update = () => setFull(Boolean(document.fullscreenElement))
    document.addEventListener('fullscreenchange', update)
    return () => document.removeEventListener('fullscreenchange', update)
  }, [])
  if (!document.fullscreenEnabled || (onlyToEnter && full)) return null
  const toggle = () => full ? document.exitFullscreen() : document.documentElement.requestFullscreen().catch(() => {})
  return (
    <button className={`icon-button ${onlyToEnter ? 'floating' : ''}`} aria-label={full ? 'Leave full screen' : 'Full screen'} onClick={toggle}>
      {full ? <Minimize size={18} /> : <Maximize size={18} />}
    </button>
  )
}

/** One screen: its apps, then its panels. Panels that are switched off leave their space to the rest. */
function Screen({ screen, apps, active, current, send }) {
  const { look, spotify, whatsapp, system, stats } = apps
  const { panels } = screen
  const controls = (panels.system || panels.media) && system
  const notes = panels.notes && apps.notes &&
    <Notes state={apps.notes} keyboard={apps.keyboard} active={active} send={send} />
  // Notes get a side of their own when there's room, or share with the messages.
  const ownSide = panels.whatsapp && !panels.spotify
  // Desktops take the right-hand side if it's free, or join the middle.
  const desktops = panels.desktops && apps.desktops && <Desktops state={apps.desktops} send={send} />
  const desktopsInMiddle = panels.desktops && (panels.spotify || (ownSide && panels.notes))
  const shelf = panels.shelf && apps.shelf && <Shelf state={apps.shelf} send={send} />
  const clipboard = panels.clipboard && apps.clipboard && !apps.clipboard.off && <Clipboard state={apps.clipboard} send={send} />
  const sessions = panels.sessions && apps.sessions && <Sessions state={apps.sessions} />
  const middle = panels.whatsapp || controls || panels.stats || panels.notes || desktopsInMiddle || panels.shelf || panels.clipboard || panels.sessions
  return (
    // "inert" keeps the screens you can't see out of reach of keyboards and screen readers.
    <section className={`columns ${panels.apps ? '' : 'no-dock'}`} aria-label={screen.name} inert={!current}>
      {panels.apps ? <div className="glass dock">
        <Launcher apps={screen.apps} showNames={look.showNames} send={send} />
        <FullScreenButton />
      </div> : <FullScreenButton onlyToEnter />}
      {middle && <div className="middle">
        {sessions}
        {panels.whatsapp && whatsapp && <WhatsApp state={whatsapp} send={send} />}
        {!ownSide && notes}
        {controls && <System state={system} showSystem={panels.system} showMedia={panels.media}
          showVolume={panels.system && !panels.spotify} send={send} />}
        {panels.stats && stats && <Stats state={stats} />}
        {desktopsInMiddle && desktops}
        {shelf}
        {clipboard}
      </div>}
      {ownSide && notes}
      {!desktopsInMiddle && desktops}
      {panels.spotify && spotify && <Spotify state={spotify} system={system} send={send} lyrics={look.lyrics} />}
      {!middle && !panels.spotify && !panels.desktops && <p className="quiet empty">Choose panels for {screen.name} in Sidedeck on your Mac.</p>}
    </section>
  )
}

const LAST_SCREEN = 'sidedeck.screen'

/** Which screen is showing. The browser does the swiping; this follows along. */
function useScreens(screens, shown) {
  const pages = useRef(null)
  const [current, setCurrent] = useState(() => shown ?? localStorage.getItem(LAST_SCREEN))
  const index = Math.max(0, screens.findIndex((s) => s.id === current))
  const ids = screens.map((s) => s.id).join()

  const scrollTo = (i, behavior) => pages.current.scrollTo({ left: i * pages.current.clientWidth, behavior })
  const go = (i) => scrollTo(Math.max(0, Math.min(screens.length - 1, i)), 'smooth')
  const onScroll = () => {
    const screen = screens[Math.round(pages.current.scrollLeft / pages.current.clientWidth)]
    if (!screen || screen.id === current) return
    setCurrent(screen.id)
    if (!shown) localStorage.setItem(LAST_SCREEN, screen.id)
  }

  // Event handlers below outlive a render, so they read the newest values from here.
  const latest = useRef(null)
  latest.current = { index, go }

  // The settings page chooses what its preview shows.
  useEffect(() => { if (shown) setCurrent(shown) }, [shown])
  // Stay on the same screen when the phone is turned, or screens are added or moved.
  useLayoutEffect(() => {
    const stay = () => scrollTo(latest.current.index, 'instant')
    stay()
    window.addEventListener('resize', stay)
    return () => window.removeEventListener('resize', stay)
  }, [ids, current === shown])

  // The Mac's cursor swipes too, with a sideways scroll.
  useEffect(() => {
    const step = (event) => latest.current.go(latest.current.index + event.detail)
    window.addEventListener('step-screen', step)
    return () => window.removeEventListener('step-screen', step)
  }, [])
  return { pages, index, go, onScroll }
}

/** The calm theme's rule: no more beside the player than fits without squeezing. A list such as
 * WhatsApp counts as a whole panel, a slim strip such as Stats as half, and two panels fit beside the
 * player. What doesn't fit goes on to pages of its own after it, four panels to a page.
 * Only how screens are shown changes: what's saved stays as you set it up. */
const SLIM = new Set(['controls', 'stats'])
const size = (key) => SLIM.has(key) ? 0.5 : 1

export function spread(screen) {
  const p = screen.panels
  // Panels that go in the middle column, in the order Screen draws them. Desktops join them
  // only when the player has the right-hand side.
  const keys = ['sessions', 'whatsapp', 'notes', 'controls', 'stats', ...(p.spotify ? ['desktops'] : []), 'shelf', 'clipboard']
  const on = keys.filter((k) => k === 'controls' ? p.system || p.media : p[k])
  const groups = [[]]
  let room = 2
  for (const key of on) {
    if (size(key) > room) { groups.push([]); room = 4 }
    groups.at(-1).push(key)
    room -= size(key)
  }
  if (groups.length === 1) return [screen]
  const panelsFor = (chosen) => Object.fromEntries(keys.flatMap((k) => k === 'controls'
    ? [['system', chosen.includes(k) && p.system], ['media', chosen.includes(k) && p.media]]
    : [[k, chosen.includes(k)]]))
  return groups.map((group, i) => i === 0
    ? { ...screen, panels: { ...p, ...panelsFor(group) } }
    : { ...screen, id: `${screen.id}~${i + 1}`, name: `${screen.name} ${i + 1}`,
      panels: { ...p, spotify: false, ...(p.spotify ? { desktops: false } : {}), ...panelsFor(group) } })
}

const THEMES = ['classic', 'calm', 'glass', 'ikigai']
// Panels already have a class called glass, so the Glass theme goes by another name on the page.
const THEME_CLASS = { glass: 'frosted' }

/** The glass theme's background: the album cover, blurred into soft colour, and three slow lights
 * drifting behind the panels, so the frosted glass always has something to frost. */
function Ambient({ art }) {
  return (
    <div className="ambient" aria-hidden>
      {art && <img key={art} src={art} alt="" />}
      <i /><i /><i />
    </div>
  )
}

/** The whole control panel. It only draws what it's given, so settings can preview it too. */
export default function Deck({ apps, connected, notice, send, shown, children }) {
  const { look } = apps
  const theme = THEMES.includes(look.theme) ? look.theme : 'classic'
  // Every theme but the original builds on calm, and spreads crowded screens out the same way.
  const screens = theme === 'classic' ? look.screens : look.screens.flatMap(spread)
  const { pages, index, go, onScroll } = useScreens(screens, shown)
  const style = {
    '--accent': look.accent, '--icon': `${look.iconSize}px`, '--note-size': `${look.noteSize ?? 18}px`,
    '--message-size': `${look.messageSize ?? 15}px`, '--desktop-size': `${look.desktopSize ?? 150}px`,
    '--glass': look.glass / 100, '--glow': look.glow / 100,
  }
  if (theme === 'ikigai') {
    const colours = IKIGAI[look.ikigaiColours] ?? IKIGAI.shu
    Object.assign(style, { '--accent': colours.accent, '--text': colours.text, '--quiet': colours.quiet, '--ground': colours.ground })
  }
  const many = screens.length > 1
  return (
    <main className={`deck ${theme === 'classic' ? '' : `calm ${THEME_CLASS[theme] ?? theme}`} ${look.playerSide === 'left' ? 'mirrored' : ''} ${many ? 'many' : ''} ${theme === 'glass' && look.glassCover === false ? 'plain' : ''} ${theme === 'ikigai' && IKIGAI[look.ikigaiColours]?.light ? 'light' : ''}`} style={style}>
      {theme === 'glass' && look.glassCover !== false && <Ambient art={apps.spotify?.art} />}
      {/* "inert" blocks taps while there's nothing to send them to. */}
      <div className="pages" ref={pages} onScroll={onScroll} inert={!connected}>
        {screens.map((screen, i) => <Screen key={screen.id} screen={screen} apps={apps} current={i === index} active={connected && i === index} send={send} />)}
      </div>
      {many && <nav className="dots" aria-label="Screens">{screens.map((screen, i) => (
        <button key={screen.id} aria-label={screen.name} aria-current={i === index} onClick={() => go(i)} />))}</nav>}
      {children}
      {!connected ? <p className="toast" role="status">Lost your Mac. Reconnecting…</p>
        : notice && <p className="toast" role="status">{notice}</p>}
    </main>
  )
}
