// A button "hops" once the Mac has actually done what it asked, not merely when it's
// pressed, so you can see the tap worked. Only the calm theme draws the hop (see calm.css).

let lastButton = null
let lastAt = 0
const waiting = new Map() // ack number: the button that's waiting to hear back
let next = 1

// Clicks are watched on the way in, before the button's own handler sends anything.
// That covers taps and the Mac cursor's clicks alike.
window.addEventListener('click', (event) => {
  lastButton = event.target.closest?.('button') ?? null
  lastAt = performance.now()
}, { capture: true })

/** A number to send with an action, when a button was just tapped. */
export function ackFor() {
  if (!lastButton || performance.now() - lastAt > 300) return undefined
  const ack = next++
  waiting.set(ack, lastButton)
  lastButton = null
  setTimeout(() => waiting.delete(ack), 10000) // the Mac never answered: forget it
  return ack
}

/** The Mac answered: a success hops, a failure doesn't. */
export function answered(ack, ok) {
  const button = waiting.get(ack)
  waiting.delete(ack)
  if (!ok || !button?.isConnected) return
  button.classList.remove('hop')
  void button.offsetWidth // forget the last hop, so a quick second one plays from the start
  button.classList.add('hop')
  button.addEventListener('animationend', () => button.classList.remove('hop'), { once: true })
}
