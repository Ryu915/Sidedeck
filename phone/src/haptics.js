// Short vibrations that make taps feel physical. Android's Chrome can vibrate from a web
// page; iPhones can't, and there this quietly does nothing.
//
// The patterns are milliseconds: buzz, pause, buzz. Phone motors need about 5 ms to be
// felt at all, and anything past about 20 ms stops feeling like a click and starts
// feeling like a buzz, so everything here stays short.

let on = true

export function setHaptics(value) { on = value !== false }

function buzz(pattern) {
  // Browsers only allow vibrating after the person has touched the page once.
  if (!on || !navigator.vibrate || navigator.userActivation?.hasBeenActive === false) return
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return
  navigator.vibrate(pattern)
}

export const haptic = {
  tap: () => buzz(8), // a button pressed
  tick: () => buzz(4), // a slider passing a step
  success: () => buzz([10, 60, 14]), // something worked: added, copied
  error: () => buzz([20, 80, 20]), // something went wrong
}

const PRESSABLE = 'button, .desktop, [role=button]'
const STEPS = 10 // a slider ticks at every tenth of its range

/** Feel every tap on a button, and the steps of a slider. Only real touches count,
 * not the Mac's cursor, since the phone is lying on the desk then. */
export function feelTouches() {
  const onDown = (event) => {
    if (event.pointerType !== 'touch' || !event.isTrusted) return
    if (event.target.closest?.(PRESSABLE) && !event.target.closest('[disabled]')) haptic.tap()
  }
  const lastStep = new WeakMap()
  const onInput = (event) => {
    const slider = event.target
    if (slider.type !== 'range' || !event.isTrusted) return
    const min = Number(slider.min || 0)
    const span = Number(slider.max || 100) - min
    const step = Math.round(((Number(slider.value) - min) / span) * STEPS)
    if (lastStep.has(slider) && lastStep.get(slider) !== step) haptic.tick()
    lastStep.set(slider, step)
  }
  document.addEventListener('pointerdown', onDown, { passive: true })
  document.addEventListener('input', onInput, { passive: true })
  return () => {
    document.removeEventListener('pointerdown', onDown)
    document.removeEventListener('input', onInput)
  }
}
