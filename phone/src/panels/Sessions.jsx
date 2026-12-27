/** Your Claude Code sessions on the Mac: which are working, and which are waiting for you. */

const LABEL = { waiting: 'Your turn', working: 'Working', shell: 'In the shell', idle: 'Idle' }

function since(seconds) {
  if (seconds == null) return ''
  if (seconds < 60) return 'just now'
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h`
  return `${Math.floor(seconds / 86400)}d`
}

export default function Sessions({ state }) {
  const { installed = true, sessions = [] } = state
  const waiting = sessions.filter((s) => s.state === 'waiting').length
  return (
    <section className="glass sessions" aria-label="Claude Code sessions">
      <h2>Claude Code {waiting > 0 && <span className="badge" aria-label={`${waiting} waiting for you`}>{waiting}</span>}</h2>
      {sessions.length
        ? <ul>{sessions.map((s) => (
          <li key={s.id} className={`row session ${s.state}`}>
            {/* The light: steady green when it's your turn, breathing while it works. */}
            <span className="light" aria-hidden />
            <span className="body">
              <b>{s.project}{s.branch && <small> · {s.branch}</small>}</b>
              {s.title && <span className="title">{s.title}</span>}
            </span>
            <span className="status">{LABEL[s.state]}<time>{since(s.since)}</time></span>
          </li>))}</ul>
        : <p className="quiet">{installed ? 'No Claude Code sessions are open on your Mac.' : 'Claude Code isn’t set up on this Mac.'}</p>}
    </section>
  )
}
