// 1500000 bytes per second becomes "1.5 MB/s"
const speed = (bytes) =>
  bytes >= 1e6 ? `${(bytes / 1e6).toFixed(1)} MB/s` : `${Math.round(bytes / 1e3)} KB/s`

// Where each figure turns from green to yellow, and from yellow to red.
const LIMITS = {
  cpu: [50, 80],
  temperature: [70, 90], // °C: Apple silicon runs warm without trouble until about 90
  memory: [75, 90],
  disk: [80, 90],
}

/** "ok", "warn" or "high". Battery runs the other way: low is the worry, unless it's charging. */
function level(kind, value, charging) {
  if (kind === 'battery') return charging || value > 40 ? 'ok' : value > 20 ? 'warn' : 'high'
  const [warn, high] = LIMITS[kind]
  return value >= high ? 'high' : value >= warn ? 'warn' : 'ok'
}

const Meter = ({ label, value, kind, charging, unit = '%' }) => (
  <div className={`stat ${level(kind, value, charging)}`}>
    <span>{label}</span><strong>{value}{unit}</strong>
    <div className="bar" aria-hidden><i style={{ width: `${Math.min(value, 100)}%` }} /></div>
  </div>
)

export default function Stats({ state }) {
  return (
    <section className="glass stats" aria-label="Mac stats">
      <Meter label="CPU" value={state.cpu} kind="cpu" />
      {state.temperature !== null && <Meter label="Temp" value={state.temperature} kind="temperature" unit="°C" />}
      <Meter label="Memory" value={state.memory} kind="memory" />
      <Meter label="Storage" value={state.disk} kind="disk" />
      {state.battery !== null && <Meter label={state.charging ? 'Charging' : 'Battery'} value={state.battery} kind="battery" charging={state.charging} />}
      <div className="stat net" aria-label="Network speed"><span>↓ {speed(state.download)}</span><span>↑ {speed(state.upload)}</span></div>
    </section>
  )
}
