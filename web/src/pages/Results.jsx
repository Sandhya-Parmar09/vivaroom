import { useEffect, useState } from 'react'
import { api } from '../api'
import VivaList from '../VivaList'

export default function Results() {
  const [vivas, setVivas] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    document.title = 'Results - VivaRoom'
    api('/vivas').then(setVivas, (e) => setError(e.message))
  }, [])

  return (
    <>
      <h1>Results</h1>
      {error && <p className="error" role="alert">{error}</p>}
      {!vivas && !error && <p>Loading…</p>}
      {vivas?.length === 0 && <p>No vivas yet. <a href="#/">Pick a document</a> and sit your first one.</p>}
      {vivas?.length > 0 && <VivaList vivas={vivas} showDocument />}
    </>
  )
}
