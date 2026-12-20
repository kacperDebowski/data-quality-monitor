import { useState, type FormEvent } from 'react'
import { Navigate, useSearchParams } from 'react-router-dom'
import { safeNextPath } from '../auth/redirect'
import { useAuth } from '../auth/useAuth'
import { Logo } from '../components/layout/Logo'
import { Button } from '../components/ui/Button'
import { InlineAlert } from '../components/ui/InlineAlert'
import { Input } from '../components/ui/Input'
import { normalizeError } from '../lib/errors'

export function LoginPage() {
  const { status, login } = useAuth()
  const [searchParams] = useSearchParams()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  // Also covers a successful login: the status change redirects to `next`.
  if (status === 'authenticated') {
    return <Navigate to={safeNextPath(searchParams.get('next'))} replace />
  }
  if (status === 'loading') {
    return null
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      await login(email.trim(), password)
    } catch (loginError) {
      setError(normalizeError(loginError).message)
      setSubmitting(false)
    }
  }

  return (
    <main className="grid min-h-screen place-items-center px-4 py-10">
      <div className="flex w-full max-w-[360px] flex-col gap-6 rounded-xl border border-zinc-800 bg-zinc-900 p-6">
        <div className="flex items-center gap-2.5">
          <Logo size={32} />
          <div className="flex flex-col leading-tight">
            <h1 className="text-[15px] font-semibold text-zinc-50">Data Quality Monitor</h1>
            <span className="text-xs text-zinc-400">Zaloguj się, aby kontynuować</span>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="flex flex-col gap-4">
          <Input
            label="Adres e-mail"
            type="email"
            name="email"
            autoComplete="username"
            required
            autoFocus
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
          <Input
            label="Hasło"
            type="password"
            name="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          <Button type="submit" variant="primary" disabled={submitting}>
            {submitting ? 'Logowanie…' : 'Zaloguj się'}
          </Button>
          {error && <InlineAlert tone="error">{error}</InlineAlert>}
        </form>
      </div>
    </main>
  )
}
