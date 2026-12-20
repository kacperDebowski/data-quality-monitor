import { Link } from 'react-router-dom'
import { PageHeader } from '../components/layout/PageHeader'

export function NotFoundPage() {
  return (
    <>
      <PageHeader title="Nie znaleziono strony" />
      <section className="flex flex-col items-start gap-3 rounded-xl border border-zinc-800 bg-zinc-900 p-5 text-sm">
        <p>Strona o podanym adresie nie istnieje.</p>
        <Link to="/dashboard" className="text-sky-300 hover:text-sky-200">
          Przejdź do dashboardu
        </Link>
      </section>
    </>
  )
}
