import { useEffect, useState } from 'react'
import { api } from '../api'
import Sources from '../Sources'
import VivaList from '../VivaList'

const EXAMINERS = [
  ['supervisor', 'Supervisor', 'Patient, wants you to do well'],
  ['external', 'External', 'Formal and brief'],
  ['sceptic', 'Sceptic', 'Presses you twice on weak answers'],
]

export default function DocumentPage({ id }) {
  const [doc, setDoc] = useState(null)
  const [error, setError] = useState('')
  const [examiner, setExaminer] = useState('external')
  const [questions, setQuestions] = useState(5)
  const [picked, setPicked] = useState([])
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api(`/documents/${id}`).then((d) => {
      setDoc(d)
      document.title = `${d.title} - VivaRoom`
    }, (e) => setError(e.message))
  }, [id])

  async function start() {
    setBusy(true)
    setError('')
    try {
      const viva = await api(`/documents/${id}/vivas`, {
        method: 'POST', body: { examiner, questions, topic_ids: picked },
      })
      window.location.hash = `#/viva/${viva.id}`
    } catch (e) {
      setError(e.message)
      setBusy(false)
    }
  }

  const toggle = (topic) =>
    setPicked(picked.includes(topic) ? picked.filter((t) => t !== topic) : [...picked, topic])

  if (!doc) return error ? <p className="error" role="alert">{error}</p> : <p>Loading…</p>

  const unfinished = doc.vivas.find((v) => !v.finished)

  return (
    <>
      <a href="#/">All documents</a>
      <h1>{doc.title}</h1>
      {unfinished && (
        <p className="row resume">
          You left a viva halfway.
          <a className="button" href={`#/viva/${unfinished.id}`}>Continue it</a>
        </p>
      )}
      <div className="columns">
        <section>
          <h2>Sit a viva</h2>
          <fieldset>
            <legend>Examiner</legend>
            {EXAMINERS.map(([value, name, about]) => (
              <label key={value} className="choice">
                <input type="radio" name="examiner" checked={examiner === value} onChange={() => setExaminer(value)} />
                <span>{name}<small>{about}</small></span>
              </label>
            ))}
          </fieldset>
          <label>
            Main questions
            <select value={questions} onChange={(e) => setQuestions(Number(e.target.value))}>
              {[3, 5, 8, 12].map((n) => <option key={n}>{n}</option>)}
            </select>
          </label>
          {error && <p className="error" role="alert">{error}</p>}
          <button onClick={start} disabled={busy || doc.status !== 'ready'}>
            {busy ? 'Calling the examiner…' : 'Begin'}
          </button>
        </section>
        <section>
          <h2>Topics</h2>
          <p className="hint">Tick the ones you want. With none ticked, due and weak topics come first.</p>
          <ul className="topics">
            {doc.topics.map((t) => (
              <li key={t.id}>
                <label>
                  <input type="checkbox" checked={picked.includes(t.id)} onChange={() => toggle(t.id)} />
                  {t.name}
                </label>
                <span className={t.due ? 'red' : undefined}>
                  {t.last_mark === null ? 'not asked' : `${t.last_mark}/10${t.due ? ', due' : ''}`}
                </span>
              </li>
            ))}
          </ul>
        </section>
      </div>
      <AskNotes id={id} />
      {doc.vivas.length > 0 && (
        <section>
          <h2>Past vivas</h2>
          <VivaList vivas={doc.vivas} />
        </section>
      )}
    </>
  )
}

function AskNotes({ id }) {
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event) {
    event.preventDefault()
    const question = new FormData(event.target).get('question')
    setBusy(true)
    setError('')
    setResult(null)
    try {
      setResult(await api(`/documents/${id}/ask`, { method: 'POST', body: { question } }))
    } catch (e) {
      setError(e.message)
    }
    setBusy(false)
  }

  return (
    <section>
      <h2>Look something up</h2>
      <form className="ask" onSubmit={submit}>
        <input name="question" aria-label="Question about this document" required minLength={3} maxLength={500}
          placeholder="Ask your notes a question" />
        <button disabled={busy}>{busy ? 'Looking…' : 'Ask'}</button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      {result && (
        <div className="sheet" aria-live="polite">
          <p>{result.answer}</p>
          <Sources sources={result.sources} />
        </div>
      )}
    </section>
  )
}
