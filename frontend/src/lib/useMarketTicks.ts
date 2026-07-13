'use client'
import { useEffect, useRef, useState } from 'react'

// Points at the Kotlin/Spring Boot market-service, NOT the FastAPI backend.
const MARKET_API =
  process.env.NEXT_PUBLIC_MARKET_API_URL || 'http://localhost:8090'

export type Tick = {
  symbol: string
  price: number
  change: number
  percentChange: number
  high: number
  low: number
  open: number
  previousClose: number
  timestamp: string
}

/**
 * Rapidly polls the Spring Boot @RestController for the latest tick of a symbol.
 *
 * The dashboard read-cadence (default 5s) is deliberately decoupled from the
 * server ingest-cadence — the poller writes on its own schedule; the UI just
 * reads whatever is freshest. Poll a touch slower than the server to avoid
 * fetching the same row twice.
 */
export function useLatestTick(symbol: string, intervalMs = 5000) {
  const [tick, setTick] = useState<Tick | null>(null)
  const [error, setError] = useState<string | null>(null)
  const timer = useRef<ReturnType<typeof setInterval> | null>(null)

  useEffect(() => {
    let cancelled = false

    async function poll() {
      try {
        const res = await fetch(
          `${MARKET_API}/api/market/ticks/${symbol}/latest`,
          { cache: 'no-store' },
        )
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        const data: Tick = await res.json()
        if (!cancelled) {
          setTick(data)
          setError(null)
        }
      } catch (e) {
        if (!cancelled) setError((e as Error).message)
      }
    }

    poll() // immediate first paint
    timer.current = setInterval(poll, intervalMs)
    return () => {
      cancelled = true
      if (timer.current) clearInterval(timer.current)
    }
  }, [symbol, intervalMs])

  return { tick, error }
}
