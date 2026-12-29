import { useEffect, useState } from 'react'
import { api } from '../api'
import Sources from '../Sources'
import { speak, useDictation } from '../useSpeech'

export default function VivaPage({ id }) {
  const [viva, setViva] = useState(null)
  const [answer, setAnswer] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [aloud, setAloud] = useState(localStorage.getItem('aloud') !== 'no')
  const dictation = useDictation((text) => setAnswer((a) => (a ? `${a} ${text}` : text)))

  useEffect(() => {
    api(`/vivas/${id}`).then((v) => {
      setViva(v)
      document.title = `${v.document} - VivaRoom`
    }, (e) => setError(e.message))
  }, [id])

  // Marks come back first; the next question loads while the student reads them.
  const preparing = viva?.preparing
  useEffect(() => {
    if (preparing) carryOn()
  }, [preparing])

  async function carryOn() {
    setBusy(true)
    setError('')
    try {
      setViva(await api(`/vivas/${id}/continue`, { method: 'POST' }))
    } catch (e) {
      setError(e.message)
    }
    setBusy(false)
  }

  const question = viva?.question
  useEffect(() => {
    if (question && aloud) speak(question)
    return () => window.speechSynthesis?.cancel()
  }, [question, aloud])

  async function send(text) {
    dictation.stop()
    setBusy(true)
    setError('')
    try {
      setViva(await api(`/vivas/${id}/answer`, { method: 'POST', body: { turn: viva.turns.length, answer: text } }))
      setAnswer('')
      setBusy(false)
    } catch (e) {
      setBusy(false)
      setError(e.message)
      // The answer may already be saved, so show whatever state the server is in.
      await api(`/vivas/${id}`).then(setViva, () => {})
    }
  }

  function toggleAloud() {
    localStorage.setItem('aloud', aloud ? 'no' : 'yes')
    setAloud(!aloud)
  }

  if (!viva) return error ? <p className="error" role="alert">{error}</p> : <p>Loading…</p>
  if (viva.finished) return <Report viva={viva} />

  const asked = viva.turns.filter((t) => !t.probe).length
  const last = viva.turns.at(-1)

  return (
    <>
      <div className="row">
        <a href={`#/document/${viva.document_id}`}>Leave and finish later</a>
        <button className="link" onClick={toggleAloud}>{aloud ? 'Stop reading aloud' : 'Read questions aloud'}</button>
      </div>
      <progress value={Math.min(asked - (viva.preparing ? 0 : viva.probe), viva.total)} max={viva.total}
        aria-label="Progress" />
      {last && <Turn turn={last} />}
      {viva.preparing ? (
        <div className="sheet" aria-live="polite">
          {error ? (
            <>
              <p>{error} Your answer is saved.</p>
              <button onClick={carryOn}>Try again</button>
            </>
          ) : <p>{viva.ending ? 'Writing your report…' : 'The next question is coming…'}</p>}
        </div>
      ) : (
        <form className="sheet" onSubmit={(e) => { e.preventDefault(); send(answer) }}>
          <p className="hint">
            {viva.probe ? 'Follow-up' : `Question ${asked + 1} of ${viva.total}`}: {viva.topic}
          </p>
          <p className="question" aria-live="polite">{viva.question}</p>
          <textarea className="ruled" rows={7} value={answer} maxLength={5000} aria-label="Your answer"
            placeholder={dictation.supported ? 'Speak or type your answer' : 'Type your answer'}
            onKeyDown={(e) => e.key === 'Enter' && e.ctrlKey && answer.trim() && send(answer)}
            onChange={(e) => setAnswer(e.target.value)} disabled={busy} />
          {dictation.listening && <p className="hint">Listening. Fix any misheard words before you submit.</p>}
          <div className="row start">
            <button disabled={busy || !answer.trim()}>{busy ? 'Marking…' : 'Submit answer'}</button>
            {dictation.supported && (
              <button type="button" className="plain" disabled={busy}
                onClick={dictation.listening ? dictation.stop : dictation.start}>
                {dictation.listening ? 'Stop dictating' : 'Dictate'}
              </button>
            )}
            <button type="button" className="link" disabled={busy} onClick={() => send('')}>I don't know</button>
          </div>
        </form>
      )}
      {error && !viva.preparing && <p className="error" role="alert">{error}</p>}
    </>
  )
}

function Turn({ turn }) {
  return (
    <article className="turn">
      <strong className="mark" aria-label={`Mark: ${turn.mark} out of 10`}>{turn.mark}</strong>
      <div>
        <h3>{turn.question}</h3>
        <p>{turn.answer || <em>No answer</em>}</p>
        <p className="red">{turn.comment}</p>
        {turn.missed.length > 0 && <p>A full answer also covers:</p>}
        {turn.missed.length > 0 && <ul className="red">{turn.missed.map((m) => <li key={m}>{m}</li>)}</ul>}
        <Sources sources={turn.sources} />
      </div>
    </article>
  )
}

function Report({ viva }) {
  const { report } = viva
  const weak = report.topics.filter((t) => t.mark < 6)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function retry() {
    setBusy(true)
    setError('')
    try {
      const next = await api(`/documents/${viva.document_id}/vivas`, {
        method: 'POST',
        body: { examiner: viva.examiner, questions: weak.length, topic_ids: weak.map((t) => t.id) },
      })
      window.location.hash = `#/viva/${next.id}`
    } catch (e) {
      setError(e.message)
      setBusy(false)
    }
  }
  return (
    <>
      <a href={`#/document/${viva.document_id}`}>{viva.document}</a>
      <div className="row">
        <h1>Examiner's report</h1>
        <strong className="mark total">{report.score}/10</strong>
      </div>
      <p>{report.summary}</p>
      <div className="row start actions">
        {weak.length > 0 && (
          <button onClick={retry} disabled={busy}>
            {busy ? 'Calling the examiner…' : `Practise the ${weak.length === 1 ? 'weak topic' : `${weak.length} weak topics`} again`}
          </button>
        )}
        <a className="button plain" href={`#/document/${viva.document_id}`}>Back to the document</a>
        <button className="link" onClick={() => window.print()}>Print or save as PDF</button>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {report.revise.length > 0 && (
        <>
          <h2>Before the real one</h2>
          <ul>{report.revise.map((r) => <li key={r}>{r}</li>)}</ul>
        </>
      )}
      <h2>By topic</h2>
      <table>
        <thead><tr><th>Topic</th><th>Pages</th><th>Mark</th></tr></thead>
        <tbody>
          {report.topics.map((t) => (
            <tr key={t.id}><td>{t.name}</td><td>{t.pages.join(', ')}</td><td className="red">{t.mark}</td></tr>
          ))}
        </tbody>
      </table>
      <h2>Question by question</h2>
      {report.turns.map((t, i) => <Turn key={i} turn={t} />)}
    </>
  )
}
