/**
 * Fail-fast readiness gate for the real stack.
 *
 * Playwright runs this once before any spec. If the compose edge or the API
 * behind it is not healthy we abort immediately with an actionable message
 * rather than letting every test time out with a confusing UI error.
 */
const baseURL = (process.env.E2E_BASE_URL ?? 'http://localhost:8080').replace(/\/+$/, '')

interface Probe {
  path: string
  label: string
  validate: (body: unknown) => string | null
}

const PROBES: Probe[] = [
  {
    path: '/healthz',
    label: 'GET /healthz (nginx edge liveness)',
    validate: (body) =>
      isRecord(body) && body.status === 'ok' ? null : `expected {"status":"ok"}, got ${stringify(body)}`,
  },
  {
    path: '/readyz',
    label: 'GET /readyz (API -> PostgreSQL + Redis)',
    validate: (body) => {
      if (!isRecord(body)) return `expected an object, got ${stringify(body)}`
      if (body.status !== 'ready') return `expected {"status":"ready"}, got ${stringify(body)}`
      if (body.db !== 'ok') return `database not ready: ${stringify(body)}`
      // The real stack runs Redis-backed login limiting; readyz reports redis:"ok".
      if (body.redis !== 'ok' && body.redis !== 'disabled') {
        return `redis not ready: ${stringify(body)}`
      }
      return null
    },
  },
  {
    path: '/api/v1/version',
    label: 'GET /api/v1/version (API build identity)',
    validate: (body) =>
      isRecord(body) && typeof body.version === 'string' && body.api === '/api/v1'
        ? null
        : `expected a version payload, got ${stringify(body)}`,
  },
]

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function stringify(value: unknown): string {
  try {
    return JSON.stringify(value)
  } catch {
    return String(value)
  }
}

async function fetchProbe(probe: Probe): Promise<void> {
  const url = `${baseURL}${probe.path}`
  let response: Response
  try {
    response = await fetch(url, { signal: AbortSignal.timeout(8000) })
  } catch (error) {
    throw new Error(
      `E2E stack not reachable: ${probe.label} failed to connect to ${url}\n` +
        `  -> ${error instanceof Error ? error.message : String(error)}\n` +
        `Start the stack first: bash scripts/e2e/run.sh   (or docker compose -p xme2e2e up -d --build)`,
    )
  }
  if (!response.ok) {
    const text = await response.text().catch(() => '')
    throw new Error(`E2E stack unhealthy: ${probe.label} returned HTTP ${response.status}: ${text}`)
  }
  const body: unknown = await response.json().catch(() => null)
  const problem = probe.validate(body)
  if (problem) {
    throw new Error(`E2E stack unhealthy: ${probe.label} -> ${problem}`)
  }
}

export default async function globalSetup(): Promise<void> {
  for (const probe of PROBES) {
    await fetchProbe(probe)
  }
  // eslint-disable-next-line no-console
  console.log(`[e2e] stack ready at ${baseURL}`)
}
