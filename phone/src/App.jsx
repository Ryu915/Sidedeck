import { useEffect } from 'react'
import Deck from './Deck'
import { feelTouches, setHaptics } from './haptics'
import KeepAwake from './KeepAwake'
import RemoteCursor from './RemoteCursor'
import { useRemote } from './useRemote'

function Message({ title, children }) {
  return <main className="message" role="status"><h1>{title}</h1><p>{children}</p></main>
}

export default function App() {
  const { paired, connected, apps, notice, send } = useRemote()
  useEffect(feelTouches, [])
  useEffect(() => setHaptics(apps.look?.haptics), [apps.look?.haptics])
  if (!paired) return <Message title="Pair this phone">Start Sidedeck on your Mac, then scan the code it shows with your camera.</Message>
  if (!apps.look) return <Message title="Connecting to your Mac">Check that Sidedeck is running and both devices are on the same Wi-Fi.</Message>
  return (
    <Deck apps={apps} connected={connected} notice={notice} send={send}>
      {apps.look.keepAwake && <KeepAwake />}
      <RemoteCursor connected={connected} send={send} />
    </Deck>
  )
}
