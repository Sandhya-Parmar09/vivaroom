export default function Sources({ sources }) {
  if (!sources.length) return null
  const pages = [...new Set(sources.map((s) => s.page))].sort((a, b) => a - b)
  return (
    <details>
      <summary>See page {pages.join(', ')}</summary>
      {sources.map((s, i) => (
        <blockquote key={i}>
          {pages.length > 1 && <b>Page {s.page}. </b>}
          {s.text}
        </blockquote>
      ))}
    </details>
  )
}
