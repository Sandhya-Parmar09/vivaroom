import { useEffect, useState } from 'react'
import { api } from './api'
import DocumentPage from './pages/DocumentPage'
import Results from './pages/Results'
import Shelf from './pages/Shelf'
import SignIn from './pages/SignIn'
import VivaPage from './pages/VivaPage'

function useHash() {
  const [hash, setHash] = useState(window.location.hash)
  useEffect(() => {
    const update = () => {
      setHash(window.location.hash)
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  return hash.replace(/^#\/?/, '').split('/')
}

export default function App() {
  const [user, setUser] = useState(undefined)
  const [problem, setProblem] = useState('')
  const [page, id] = useHash()

  const loadUser = () =>
    api('/me').then(setUser, (e) => {
      if (e.status !== 401) setProblem(e.message)
      setUser(null)
    })
  useEffect(() => {
    loadUser()
  }, [])

  if (user === undefined) return null
  if (!user) return <SignIn onDone={loadUser} problem={problem} />

  async function signOut() {
    await api('/logout', { method: 'POST' })
    window.location.hash = ''
    setUser(null)
  }

  return (
    <>
      <header className="bar">
        <a href="#/" className="brand">VivaRoom</a>
        <nav>
          <a href="#/" aria-current={page === '' || page === 'document' ? 'page' : undefined}>Documents</a>
          <a href="#/results" aria-current={page === 'results' ? 'page' : undefined}>Results</a>
        </nav>
        <span className="who">{user.name}</span>
        <button className="link" onClick={signOut}>Sign out</button>
      </header>
      {user.practice_mode && (
        <p className="notice">
          Practice mode: no Gemini key is set, so questions and marks come from simple rules.
        </p>
      )}
      <main>
        {page === 'document' ? <DocumentPage key={id} id={id} />
          : page === 'viva' ? <VivaPage key={id} id={id} />
          : page === 'results' ? <Results />
          : <Shelf />}
      </main>
    </>
  )
}
