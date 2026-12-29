import { useState } from 'react'
import { api } from '../api'

export default function SignIn({ onDone, problem }) {
  const [isNew, setIsNew] = useState(false)
  const [error, setError] = useState(problem)
  const [busy, setBusy] = useState(false)

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      await api(isNew ? '/register' : '/login', {
        method: 'POST',
        body: Object.fromEntries(new FormData(event.target)),
      })
      onDone()
    } catch (e) {
      setError(e.message)
      setBusy(false)
    }
  }

  return (
    <main className="signin">
      <h1>VivaRoom</h1>
      <p>Upload your notes or project report, then get examined on them out loud.</p>
      <form className="sheet" onSubmit={submit}>
        <label>Name<input name="name" autoComplete="username" required minLength={3} maxLength={40} /></label>
        <label>
          Password
          <input name="password" type="password" required minLength={8}
            autoComplete={isNew ? 'new-password' : 'current-password'} />
        </label>
        {isNew && <label>Sign-up code, if you were given one<input name="code" autoComplete="off" /></label>}
        {error && <p className="error" role="alert">{error}</p>}
        <button disabled={busy}>{isNew ? 'Create account' : 'Sign in'}</button>
        <button type="button" className="link" onClick={() => setIsNew(!isNew)}>
          {isNew ? 'I already have an account' : 'Create an account'}
        </button>
      </form>
    </main>
  )
}
