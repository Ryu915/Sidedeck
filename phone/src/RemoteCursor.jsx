import { useEffect, useRef } from 'react'

// React tracks an input's value itself, so use the browser's own setter, then
// send the event React listens for. Setting `input.value` alone would be ignored.
const setValue = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set
function slideTo(input, x) {
  const box = input.getBoundingClientRect()
  const ratio = Math.max(0, Math.min(1, (x - box.left) / box.width))
  setValue.call(input, Math.round(ratio * Number(input.max)))
  input.dispatchEvent(new Event('input', { bubbles: true }))
}

/** Put the text cursor where you clicked, or leave the note if you clicked elsewhere. */
function clickText(target, x, y) {
  if (!target) return document.activeElement?.blur()
  if (target.tagName !== 'TEXTAREA') return
  target.focus()
  const spot = document.caretPositionFromPoint?.(x, y)
  if (spot?.offsetNode === target) target.setSelectionRange(spot.offset, spot.offset)
}

const CLICKABLE = 'button, textarea, input[type=range], .backdrop'

/** Draws the Mac's cursor on the phone, and turns its clicks into taps. */
export default function RemoteCursor({ connected, send }) {
  const dot = useRef(null)
  const tag = useRef(null) // names what's being dragged over from the Mac
  const sendRef = useRef(send)
  sendRef.current = send

  // The Mac needs to know how big this screen is, and when it's turned.
  useEffect(() => {
    if (!connected) return
    const report = () => send('cursor', 'size', { w: window.innerWidth, h: window.innerHeight })
    report()
    window.addEventListener('resize', report)
    return () => window.removeEventListener('resize', report)
  }, [connected, send])

  useEffect(() => {
    let x = 0
    let y = 0
    let hovered = null
    let pressed = null // the button or slider the mouse went down on
    let drawnX = 0 // where the dot is drawn, which glides towards x and y
    let drawnY = 0
    let frame = 0
    let swiped = 0 // how far the current sideways scroll has gone
    let lastSwipe = 0
    let moved = false
    let carrying = false // something is being dragged over from the Mac
    let dropTarget = null // the Shelf, while a drag is over it
    let held = null // the Shelf item the cursor pressed on, which it can drag off to the Mac

    const carry = (label) => {
      carrying = Boolean(label)
      tag.current.textContent = label || ''
      tag.current.hidden = !carrying
      document.body.classList.toggle('carrying', carrying)
      if (!carrying) aim(null)
    }
    const aim = (shelf) => {
      dropTarget?.classList.remove('drop-here')
      shelf?.classList.add('drop-here')
      dropTarget = shelf
    }

    const under = (selector) => document.elementFromPoint(x, y)?.closest(selector) ?? null
    const hover = (element) => {
      hovered?.classList.remove('hovered')
      element?.classList.add('hovered')
      hovered = element
    }
    // One sideways scroll moves one screen. A trackpad keeps sending movement after
    // your fingers lift, so after moving, wait for that to fade out.
    const swipe = (amount) => {
      const now = performance.now()
      if (now - lastSwipe > 150) { swiped = 0; moved = false }
      if (!amount) return
      lastSwipe = now
      swiped += amount
      if (moved || Math.abs(swiped) < 60 || document.querySelector('.dialog')) return
      moved = true
      window.dispatchEvent(new CustomEvent('step-screen', { detail: Math.sign(swiped) }))
    }
    const letGo = () => {
      if (pressed?.type === 'range') {
        slideTo(pressed, x)
        pressed.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }))
      }
      pressed = null
      dot.current.classList.remove('pressed')
    }

    // Wi-Fi delivers updates unevenly, which looks jerky. Drawing once per screen
    // refresh, and covering most of the remaining distance each time, smooths it.
    function draw() {
      drawnX += (x - drawnX) * 0.6
      drawnY += (y - drawnY) * 0.6
      const arrived = Math.abs(x - drawnX) + Math.abs(y - drawnY) < 0.5
      dot.current.style.transform = `translate3d(${arrived ? x : drawnX}px, ${arrived ? y : drawnY}px, 0)`
      // Finding what's underneath is slow, so do it here and not for every message.
      if (pressed?.type === 'range') slideTo(pressed, x)
      else if (carrying) aim(under('.shelf'))
      else hover(under('button, [data-shelf-id]')) // a Shelf item can be picked up
      frame = arrived ? 0 : requestAnimationFrame(draw)
    }

    function onCursor({ detail }) {
      if (detail.hidden) {
        carry(null)
        held = null // the Mac has it now, if it was carried off
        letGo()
        hover(null)
        document.activeElement?.blur() // the cursor went back to the Mac, so the keyboard does too
        dot.current.hidden = true
        cancelAnimationFrame(frame)
        frame = 0
      } else if ('x' in detail) {
        x = detail.x
        y = detail.y
        if (detail.carrying) carry(detail.carrying)
        if (dot.current.hidden) { // just arrived, so start here and don't glide in
          dot.current.hidden = false
          drawnX = x
          drawnY = y
        }
        frame ||= requestAnimationFrame(draw)
      } else if ('scroll' in detail) {
        under('.messages ul, .notes ul, .shelf ul, .clipboard ul, textarea, .apps, .dialog-body')?.scrollBy(0, detail.scroll)
        swipe(detail.scrollX)
      } else if (detail.dropping) {
        // The Mac holds the drop until it hears whether it was over the Shelf.
        sendRef.current('cursor', 'drop', Boolean(under('.shelf')))
        carry(null)
        letGo()
      } else if (detail.pressed) {
        pressed = under(CLICKABLE)
        held = pressed ? null : under('[data-shelf-id]')?.dataset.shelfId ?? null
        if (held) sendRef.current('shelf', 'hold', held)
        dot.current.classList.add('pressed')
        if (pressed?.type === 'range') slideTo(pressed, x)
      } else {
        // Like a real click, it counts only if you let go where you pressed.
        const target = pressed
        const same = target && target === under(CLICKABLE)
        letGo()
        if (held) { sendRef.current('shelf', 'hold', null); held = null }
        if (same || !target) clickText(target, x, y)
        if (same && target.type !== 'range') target.click()
      }
    }
    window.addEventListener('mac-cursor', onCursor)
    return () => { window.removeEventListener('mac-cursor', onCursor); cancelAnimationFrame(frame) }
  }, [])

  // If the Mac disappears mid-visit, don't leave its cursor behind.
  useEffect(() => { if (!connected) dot.current.hidden = true }, [connected])

  return <div ref={dot} className="remote-cursor" hidden aria-hidden><span ref={tag} className="carried" hidden /></div>
}
