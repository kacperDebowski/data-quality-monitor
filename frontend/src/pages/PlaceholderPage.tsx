import { PageHeader } from '../components/layout/PageHeader'

// Temporary screen for routes whose pages arrive in later steps (docs/FRONTEND.md, section 9).
export function PlaceholderPage({ title }: { title: string }) {
  return (
    <>
      <PageHeader title={title} />
      <section className="rounded-xl border border-zinc-800 bg-zinc-900 p-5 text-sm text-zinc-400">W budowie</section>
    </>
  )
}
