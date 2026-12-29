import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'

export default function Shelf() {
  const [documents, setDocuments] = useState(null)
  const [error, setError] = useState('')
  const [uploading, setUploading] = useState(false)

  const load = useCallback(() => api('/documents').then(setDocuments, (e) => setError(e.message)), [])
  useEffect(() => {
    document.title = 'Documents - VivaRoom'
    load()
  }, [load])

  const reading = documents?.some((d) => d.status === 'reading')
  useEffect(() => {
    if (!reading) return
    const timer = setInterval(load, 2000)
    return () => clearInterval(timer)
  }, [reading, load])

  async function upload(event) {
    const input = event.target
    const body = new FormData()
    body.append('file', input.files[0])
    setError('')
    setUploading(true)
    try {
      await api('/documents', { method: 'POST', body })
      await load()
    } catch (e) {
      setError(e.message)
    }
    input.value = ''
    setUploading(false)
  }

  async function remove(doc) {
    if (!window.confirm(`Delete "${doc.title}" and all its vivas?`)) return
    try {
      await api(`/documents/${doc.id}`, { method: 'DELETE' })
      load()
    } catch (e) {
      setError(e.message)
    }
  }

  return (
    <>
      <div className="row">
        <h1>Your documents</h1>
        <label className={uploading ? 'button off' : 'button'}>
          {uploading ? 'Uploading…' : 'Upload a file'}
          <input type="file" className="hidden" accept=".pdf,.txt,.md" onChange={upload} disabled={uploading} />
        </label>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      {documents?.length === 0 && (
        <ol className="steps">
          <li>Upload lecture notes, a project report or your CV. PDF, .txt and .md files work.</li>
          <li>Wait a moment while the topics are picked out.</li>
          <li>Choose an examiner and answer out loud or by typing.</li>
        </ol>
      )}
      {!documents && !error && <p>Loading…</p>}
      <ul className="list">
        {documents?.map((d) => (
          <li key={d.id}>
            <div>
              {d.status === 'ready' ? <a href={`#/document/${d.id}`}>{d.title}</a> : <strong>{d.title}</strong>}
              <small>
                {d.status === 'reading' && 'Finding the topics. This can take up to a minute…'}
                {d.status === 'failed' && <span className="red">{d.error}</span>}
                {d.status === 'ready' && `${d.topic_count} topics, ${d.pages} ${d.pages === 1 ? 'page' : 'pages'}`}
                {d.due_count > 0 && <span className="red">, {d.due_count} due for revision</span>}
              </small>
            </div>
            {d.status === 'ready' && <a className="button" href={`#/document/${d.id}`}>Practise</a>}
            <button className="link" onClick={() => remove(d)} aria-label={`Delete ${d.title}`}>Delete</button>
          </li>
        ))}
      </ul>
    </>
  )
}
