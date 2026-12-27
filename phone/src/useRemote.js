import { ackFor, answered } from './hop'
import { useCallback, useEffect, useRef, useState } from 'react'
import { haptic } from './haptics'

const TOKEN_KEY = 'sidedeck.token'
const NOT_PAIRED = 4401 // must match NOT_PAIRED in server/main.py
const SILENCE_LIMIT = 12000 // the Mac sends updates every second, so this long means it's gone

// The QR code opens ".../#token=abc". Save the token, then clean the address bar.
function loadToken() {
  const match = location.hash.match(/token=([\w-]+)/)
  if (match) {
    localStorage.setItem(TOKEN_KEY, match[1])
    history.replaceState(null, '', location.pathname)
  }
  return localStorage.getItem(TOKEN_KEY)
}

/** For requests outside the connection, like desktop pictures. */
export const getToken = () => localStorage.getItem(TOKEN_KEY)

/** Connects to the Mac, reconnects when the link drops, and shares the latest state. */
export function useRemote() {
  const [token, setToken] = useState(loadToken)
  const [connected, setConnected] = useState(false)
  const [apps, setApps] = useState({}) // e.g. { spotify: {...}, whatsapp: {...} }
  const [notice, setNotice] = useState('') // an error or a short confirmation
  const socketRef = useRef(null)

  // Scanning a new code while the page is already open only changes the hash.
  useEffect(() => {
    const onHash = () => setToken(loadToken())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  useEffect(() => {
    if (!token) return
    let stopped = false
    let retryTimer
    let silenceTimer
    let delay = 1000

    function connect() {
      clearTimeout(retryTimer)
      // wss is the encrypted kind, used when the page itself came over HTTPS.
      const socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`)
      socketRef.current = socket

      const restartSilenceTimer = () => {
        clearTimeout(silenceTimer)
        silenceTimer = setTimeout(() => lost(socket), SILENCE_LIMIT)
      }
      restartSilenceTimer()

      socket.onopen = () => socket.send(JSON.stringify({ token }))
      socket.onmessage = (event) => {
        if (socket !== socketRef.current) return
        restartSilenceTimer()
        const message = JSON.parse(event.data)
        if (message.type === 'state') {
          setConnected(true)
          delay = 1000
          // receivedAt lets the progress bar move smoothly between updates.
          setApps((old) => ({ ...old, [message.app]: { ...message.state, receivedAt: Date.now() } }))
        } else if (message.type === 'cursor') {
          // Moves arrive many times a second, so they skip React state and its re-rendering.
          window.dispatchEvent(new CustomEvent('mac-cursor', { detail: message }))
        } else if (message.type === 'key') {
          window.dispatchEvent(new CustomEvent('mac-key', { detail: message }))
        } else if (message.type === 'clip') {
          window.dispatchEvent(new CustomEvent('mac-clip', { detail: message }))
        } else if (message.type === 'done') {
          answered(message.ack, true)
        } else if (message.type === 'lyrics') {
          window.dispatchEvent(new CustomEvent('mac-lyrics', { detail: message }))
        } else {
          if (message.type === 'error') { haptic.error(); answered(message.ack, false) }
          else if (message.type === 'notice') haptic.success()
          setNotice(message.message)
        }
      }
      socket.onclose = (event) => {
        if (event.code === NOT_PAIRED) {
          localStorage.removeItem(TOKEN_KEY)
          setToken(null)
        }
        lost(socket)
      }
    }

    function lost(socket) {
      // Ignore old sockets, so one drop never starts two reconnects.
      if (stopped || socket !== socketRef.current) return
      socketRef.current = null
      clearTimeout(silenceTimer)
      socket.close()
      setConnected(false)
      retryTimer = setTimeout(connect, delay)
      delay = Math.min(delay * 2, 10000) // wait longer each time, up to 10 seconds
    }

    // Android pauses background tabs, so reconnect as soon as the screen is back.
    function onVisible() {
      if (!document.hidden && !socketRef.current) connect()
    }

    connect()
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      stopped = true
      clearTimeout(retryTimer)
      clearTimeout(silenceTimer)
      document.removeEventListener('visibilitychange', onVisible)
      socketRef.current?.close()
      socketRef.current = null
    }
  }, [token])

  useEffect(() => {
    if (!notice) return
    const timer = setTimeout(() => setNotice(''), 5000)
    return () => clearTimeout(timer)
  }, [notice])

  const send = useCallback((app, action, value = null) => {
    const socket = socketRef.current
    if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ app, action, value, ack: ackFor() }))
  }, [])

  return { paired: Boolean(token), connected, apps, notice, send }
}
