import { useEffect, useRef, useState } from 'react'

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition

// Dictation through the browser. Chrome and Edge have it; elsewhere students type.
export function useDictation(onText) {
  const [listening, setListening] = useState(false)
  const recogniser = useRef(null)
  const callback = useRef(onText)
  useEffect(() => {
    callback.current = onText
  })
  useEffect(() => () => recogniser.current?.abort(), [])

  function start() {
    const r = new Recognition()
    r.continuous = true
    r.lang = navigator.language
    r.onresult = (event) => {
      for (let i = event.resultIndex; i < event.results.length; i++) {
        if (event.results[i].isFinal) callback.current(event.results[i][0].transcript.trim())
      }
    }
    r.onend = () => setListening(false)
    recogniser.current = r
    window.speechSynthesis?.cancel()
    r.start()
    setListening(true)
  }

  return { supported: Boolean(Recognition), listening, start, stop: () => recogniser.current?.stop() }
}

export function speak(text) {
  if (!window.speechSynthesis) return
  window.speechSynthesis.cancel()
  window.speechSynthesis.speak(new SpeechSynthesisUtterance(text))
}
