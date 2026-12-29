export async function api(path, { method = 'GET', body } = {}) {
  const isFile = body instanceof FormData
  let response
  try {
    response = await fetch('/api' + path, {
      method,
      headers: body && !isFile ? { 'Content-Type': 'application/json' } : undefined,
      body: isFile ? body : body && JSON.stringify(body),
    })
  } catch {
    throw new Error('Cannot reach the server. Is it running?')
  }
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    // Validation errors come back as a list rather than a sentence.
    const message = Array.isArray(data.detail)
      ? data.detail.map((d) => `${d.loc.at(-1)}: ${d.msg}`).join('. ')
      : data.detail
    const error = new Error(message || `Something went wrong (${response.status}).`)
    error.status = response.status
    throw error
  }
  return data
}
