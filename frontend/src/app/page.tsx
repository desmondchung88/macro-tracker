'use client'
import { useEffect, useState, useCallback, useRef } from 'react'
import { AreaChart, Area, BarChart, Bar, LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, ReferenceLine, Cell } from 'recharts'
import { TrendingUp, TrendingDown, Minus, RefreshCw, AlertTriangle, Newspaper, Search, WifiOff, X, Info, BarChart2, Clock, Share2, MessageSquare, Send, Bot, User } from 'lucide-react'

const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'

type Theme = { id: number; name: string; article_count: number; trend_score: number; status: string }
type Article = { id: number; title: string; source: string; published_at: string; theme: string; sentiment: number; url: string }
type Risk = { id: number; implication: string; asset_class: string; severity: string; theme_id: number; sources_json?: string; confidence?: number }
type Toast = { id: number; message: string; type: 'success' | 'error' | 'info' }
type TrendDebug = { z_score: number; rolling_mean: number; upper_band_hot_threshold: number; lower_band_cool_threshold: number; interpretation: string; algorithm: string } | null
type TimelinePoint = { date: string; count: number; sentiment: number }

const STATUS: Record<string, { label: string; color: string; bg: string; Icon: any }> = {
  hot:     { label: 'HOT',     color: '#ef4444', bg: '#ef444422', Icon: TrendingUp },
  cool:    { label: 'COOL',    color: '#3b82f6', bg: '#3b82f622', Icon: TrendingDown },
  neutral: { label: 'NEUTRAL', color: '#94a3b8', bg: '#94a3b822', Icon: Minus },
}
const SEV_COLOR: Record<string, string> = { high: '#ef4444', medium: '#f59e0b', low: '#10b981' }
const ASSET_ICON: Record<string, string> = { equities: '📈', fx: '💱', rates: '📊', credit: '🏦', general: '🌐' }

const THEME_CORRELATIONS: Record<string, {theme: string; correlation: number; reason: string}[]> = {
  'US Inflation': [
    { theme: 'Federal Reserve Policy',                    correlation: +0.9, reason: 'Inflation drives Fed decisions directly' },
    { theme: 'US Tariffs & Trade War',                    correlation: +0.8, reason: 'Tariffs raise import prices and CPI' },
    { theme: 'Japan Yield Curve Control & BoJ Policy',    correlation: -0.5, reason: 'Strong yen reduces Japanese import inflation' },
  ],
  'Federal Reserve Policy': [
    { theme: 'US Inflation',                              correlation: +0.9, reason: 'Inflation drives Fed decisions' },
    { theme: 'US Tariffs & Trade War',                    correlation: +0.5, reason: 'Tariff inflation complicates Fed cuts' },
    { theme: 'Japan Yield Curve Control & BoJ Policy',    correlation: -0.7, reason: 'BoJ hiking as Fed pauses — divergence' },
    { theme: 'Southeast Asia Capital Flows',              correlation: +0.4, reason: 'Lower US rates encourage EM capital inflows' },
  ],
  'China Economic Slowdown': [
    { theme: 'US Tariffs & Trade War',                    correlation: +0.7, reason: 'Trade war compounds China slowdown' },
    { theme: 'Southeast Asia Capital Flows',              correlation: -0.6, reason: 'China slowdown accelerates FDI shift to SEA' },
    { theme: 'Federal Reserve Policy',                    correlation: -0.4, reason: 'China eases as US tightens — divergence' },
  ],
  'US Tariffs & Trade War': [
    { theme: 'US Inflation',                              correlation: +0.8, reason: 'Tariffs raise import prices directly' },
    { theme: 'China Economic Slowdown',                   correlation: +0.7, reason: 'Trade war compounds China slowdown' },
    { theme: 'Southeast Asia Capital Flows',              correlation: -0.5, reason: 'Trade war accelerates China exodus to SEA' },
    { theme: 'Federal Reserve Policy',                    correlation: +0.5, reason: 'Tariff inflation complicates Fed cuts' },
  ],
  'Japan Yield Curve Control & BoJ Policy': [
    { theme: 'Federal Reserve Policy',                    correlation: -0.7, reason: 'BoJ hiking as Fed pauses — rate differential narrows' },
    { theme: 'US Inflation',                              correlation: -0.5, reason: 'Strong yen reduces Japanese import inflation' },
    { theme: 'Blockchain & Digital Assets',               correlation: +0.4, reason: 'Yen carry unwind triggers risk-off in crypto' },
  ],
  'Southeast Asia Capital Flows': [
    { theme: 'China Economic Slowdown',                   correlation: -0.6, reason: 'China slowdown accelerates FDI shift to SEA' },
    { theme: 'US Tariffs & Trade War',                    correlation: -0.5, reason: 'Trade war makes SEA manufacturing more attractive' },
    { theme: 'Federal Reserve Policy',                    correlation: +0.4, reason: 'Lower US rates encourage EM capital inflows to SEA' },
  ],
  'Blockchain & Digital Assets': [
    { theme: 'Federal Reserve Policy',                    correlation: -0.6, reason: 'Rate cuts drive crypto risk-on rally' },
    { theme: 'US Inflation',                              correlation: +0.5, reason: 'Bitcoin marketed as inflation hedge' },
    { theme: 'Japan Yield Curve Control & BoJ Policy',    correlation: +0.4, reason: 'Yen carry unwind triggers risk-off in crypto' },
    { theme: 'China Economic Slowdown',                   correlation: -0.4, reason: 'China crypto bans suppress global market' },
  ],
}

const THEME_KEYWORDS: Record<string, string[]> = {
  'US Inflation':              ['inflation', 'cpi', 'pce', 'consumer price', 'price index', 'cost of living', 'core inflation'],
  'Federal Reserve Policy':    ['federal reserve', 'fed', 'powell', 'rate hike', 'interest rate', 'fomc', 'monetary policy', 'rate cut', 'basis points'],
  'China Economic Slowdown':   ['china', 'chinese economy', 'yuan', 'renminbi', 'beijing', 'factory output', 'caixin'],

  'US Tariffs & Trade War':                ['tariff', 'trade war', 'trump tariff', 'import duty', 'trade policy', 'decoupling'],
  'Japan Yield Curve Control & BoJ Policy': ['boj', 'bank of japan', 'yen', 'yield curve', 'carry trade', 'jgb', 'ueda'],
  'Southeast Asia Capital Flows':           ['vietnam', 'indonesia', 'asean', 'fdi', 'china plus one', 'sea investment', 'singapore'],
  'Blockchain & Digital Assets': ['bitcoin', 'crypto', 'cryptocurrency', 'ethereum', 'blockchain', 'digital assets', 'btc', 'defi', 'stablecoin', 'cbdc', 'bitcoin etf', 'crypto regulation'],
}
const ALL_KEYWORDS = Object.entries(THEME_KEYWORDS).flatMap(([theme, words]) => words.map(word => ({ word, theme })))

const SOURCE_BADGE: Record<string, { label: string; color: string; icon: string }> = {
  centralbank: { label: 'Central Bank', color: '#f59e0b', icon: '🏛️' },
  regulatory:  { label: 'Regulatory',   color: '#8b5cf6', icon: '⚖️' },
  community:   { label: 'Community',    color: '#10b981', icon: '💬' },
  video:       { label: 'Video',        color: '#ef4444', icon: '▶️' },
  news:        { label: 'News',         color: '#3b82f6', icon: '📰' },
}

function Skeleton({ w = '100%', h = '1rem', r = '6px' }: { w?: string; h?: string; r?: string }) {
  return <div style={{ width: w, height: h, borderRadius: r, background: 'linear-gradient(90deg,#1e293b 25%,#334155 50%,#1e293b 75%)', backgroundSize: '200% 100%', animation: 'shimmer 1.5s infinite' }} />
}

function Sparkline({ data, color }: { data: number[]; color: string }) {
  const id = color.replace('#', 'c')
  return (
    <ResponsiveContainer width="100%" height={32}>
      <AreaChart data={data.map((v, i) => ({ i, v }))} margin={{ top: 2, right: 0, bottom: 0, left: 0 }}>
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
            <stop offset="5%" stopColor={color} stopOpacity={0.3} />
            <stop offset="95%" stopColor={color} stopOpacity={0} />
          </linearGradient>
        </defs>
        <Area type="monotone" dataKey="v" stroke={color} strokeWidth={1.5} fill={'url(#' + id + ')'} dot={false} />
      </AreaChart>
    </ResponsiveContainer>
  )
}

function SmartSearch({ value, onChange, onThemeSwitch }: { value: string; onChange: (v: string) => void; onThemeSwitch: (theme: string) => void }) {
  const [focused, setFocused] = useState(false)
  const [activeIdx, setActiveIdx] = useState(-1)
  const ref = useRef<HTMLInputElement>(null)

  const suggestions = value.length >= 2 ? ALL_KEYWORDS.filter(k => k.word.includes(value.toLowerCase())).slice(0, 6) : []
  const showDrop = focused && (suggestions.length > 0 || !value || (value.length >= 2 && suggestions.length === 0))

  const handleKey = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setActiveIdx(i => Math.min(i + 1, suggestions.length - 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActiveIdx(i => Math.max(i - 1, -1)) }
    else if (e.key === 'Enter' && activeIdx >= 0) {
      const s = suggestions[activeIdx]; onChange(s.word); onThemeSwitch(s.theme); setFocused(false)
    } else if (e.key === 'Escape') { setFocused(false); onChange('') }
  }

  return (
    <div style={{ position: 'relative', flex: 1, maxWidth: '420px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', padding: '0.45rem 0.875rem', borderRadius: '10px', background: '#1e293b', border: '1px solid ' + (focused ? '#7c3aed' : '#334155') }}>
        <Search size={13} style={{ color: '#475569', flexShrink: 0 }} />
        <input ref={ref} value={value} onChange={e => onChange(e.target.value)} onFocus={() => setFocused(true)} onBlur={() => setTimeout(() => setFocused(false), 150)} onKeyDown={handleKey}
          placeholder="Search by keyword, source..." style={{ flex: 1, background: 'none', border: 'none', outline: 'none', fontSize: '0.82rem', color: '#e2e8f0', fontFamily: 'Georgia, serif' }} />
        {value && <button onMouseDown={() => onChange('')} style={{ background: 'none', border: 'none', cursor: 'pointer', color: '#475569', display: 'flex', padding: 0 }}><X size={12} /></button>}
      </div>
      {showDrop && (
        <div style={{ position: 'absolute', top: 'calc(100% + 4px)', left: 0, right: 0, background: '#0f1729', border: '1px solid #334155', borderRadius: '10px', zIndex: 999, maxHeight: '300px', overflowY: 'auto', boxShadow: '0 8px 32px rgba(0,0,0,0.4)' }}>
          {suggestions.map((s, i) => (
            <div key={i} onMouseDown={() => { onChange(s.word); onThemeSwitch(s.theme); setFocused(false) }}
              style={{ padding: '0.5rem 0.875rem', cursor: 'pointer', background: i === activeIdx ? '#1e293b' : 'transparent', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: '0.82rem', color: '#e2e8f0' }}>{s.word}</span>
              <span style={{ fontSize: '0.65rem', color: '#475569', background: '#1e293b', padding: '0.1rem 0.4rem', borderRadius: '999px' }}>{s.theme.replace(' Policy','').replace(' Crisis','')}</span>
            </div>
          ))}
          {!value && Object.entries(THEME_KEYWORDS).map(([theme, words]) => (
            <div key={theme} style={{ padding: '0.5rem 0.75rem', borderBottom: '1px solid #1e293b' }}>
              <div style={{ fontSize: '0.65rem', color: '#475569', marginBottom: '0.35rem', textTransform: 'uppercase' }}>{theme}</div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem' }}>
                {words.slice(0, 3).map(w => (
                  <button key={w} onMouseDown={() => { onChange(w); setFocused(false) }}
                    style={{ padding: '0.2rem 0.55rem', borderRadius: '999px', fontSize: '0.75rem', background: '#1e293b', border: '1px solid #334155', color: '#94a3b8', cursor: 'pointer', fontFamily: 'inherit' }}>
                    {w}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

// ── Timeline Chart Component ──────────────────────────────────────────────────
function TimelineChart({ data, themeName }: { data: TimelinePoint[]; themeName: string }) {
  const [hover, setHover] = useState<TimelinePoint | null>(null)
  if (!data.length) return (
    <div style={{ padding: '3rem 1rem', textAlign: 'center', color: '#475569', fontSize: '0.82rem' }}>
      No historical data yet — ingest news to start building your timeline
    </div>
  )

  const maxCount = Math.max(...data.map(d => d.count), 1)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
      {/* Article volume bar chart */}
      <div style={{ padding: '0.875rem 1rem', borderRadius: '10px', background: 'rgba(15,23,42,0.8)', border: '1px solid #1e293b' }}>
        <div style={{ fontSize: '0.68rem', color: '#475569', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: '0.75rem', display: 'flex', justifyContent: 'space-between' }}>
          <span>📰 Article Volume — 14-day window</span>
          <span style={{ color: '#334155' }}>Bollinger Band anomaly detection</span>
        </div>
        <ResponsiveContainer width="100%" height={120}>
          <BarChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: 0 }} barCategoryGap="20%">
            <XAxis dataKey="date" tick={{ fontSize: 9, fill: '#475569' }} axisLine={false} tickLine={false} />
            <YAxis hide />
            <Tooltip
              contentStyle={{ background: '#0f1729', border: '1px solid #334155', borderRadius: '8px', fontSize: '0.75rem' }}
              formatter={(v: any) => [v + ' articles', 'Volume']}
            />
            <Bar dataKey="count" radius={[3, 3, 0, 0]}>
              {data.map((entry, i) => (
                <Cell key={i} fill={entry.count >= maxCount * 0.8 ? '#ef4444' : entry.count >= maxCount * 0.5 ? '#f59e0b' : '#334155'} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
        <div style={{ display: 'flex', gap: '1rem', marginTop: '0.4rem' }}>
          {[['#ef4444','High volume (HOT signal)'],['#f59e0b','Elevated'],['#334155','Normal']].map(([c, l]) => (
            <div key={l} style={{ display: 'flex', alignItems: 'center', gap: '0.3rem' }}>
              <div style={{ width: 8, height: 8, borderRadius: '2px', background: c }} />
              <span style={{ fontSize: '0.62rem', color: '#475569' }}>{l}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Sentiment trend line */}
      <div style={{ padding: '0.875rem 1rem', borderRadius: '10px', background: 'rgba(15,23,42,0.8)', border: '1px solid #1e293b' }}>
        <div style={{ fontSize: '0.68rem', color: '#475569', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: '0.75rem', display: 'flex', justifyContent: 'space-between' }}>
          <span>📉 Sentiment Trend — ML Pipeline Output</span>
          <span style={{ color: '#334155' }}>avg score per day</span>
        </div>
        <ResponsiveContainer width="100%" height={100}>
          <LineChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: 0 }}>
            <XAxis dataKey="date" tick={{ fontSize: 9, fill: '#475569' }} axisLine={false} tickLine={false} />
            <YAxis hide domain={[-1, 1]} />
            <ReferenceLine y={0} stroke="#334155" strokeDasharray="3 3" />
            <Tooltip
              contentStyle={{ background: '#0f1729', border: '1px solid #334155', borderRadius: '8px', fontSize: '0.75rem' }}
              formatter={(v: any) => {
                const val = parseFloat(v)
                return [val.toFixed(2) + (val < -0.25 ? ' 🔴 Bearish' : val > 0.25 ? ' 🟢 Bullish' : ' ⚪ Neutral'), 'Avg Sentiment']
              }}
            />
            <Line type="monotone" dataKey="sentiment" stroke="#7c3aed" strokeWidth={2} dot={{ fill: '#7c3aed', r: 3 }} activeDot={{ r: 5 }} />
          </LineChart>
        </ResponsiveContainer>
        <div style={{ display: 'flex', gap: '1rem', marginTop: '0.4rem' }}>
          {[['#10b981','> 0 Bullish'],['#94a3b8','≈ 0 Neutral'],['#ef4444','< 0 Bearish']].map(([c, l]) => (
            <div key={l} style={{ display: 'flex', alignItems: 'center', gap: '0.3rem' }}>
              <div style={{ width: 8, height: 2, background: c }} />
              <span style={{ fontSize: '0.62rem', color: '#475569' }}>{l}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Summary row */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '0.6rem' }}>
        {[
          { label: 'Peak Day',    value: data.reduce((a, b) => b.count > a.count ? b : a, data[0])?.date || '—', sub: data.reduce((a, b) => b.count > a.count ? b : a, data[0])?.count + ' articles', color: '#ef4444' },
          { label: 'Total Articles', value: data.reduce((s, d) => s + d.count, 0), sub: 'over ' + data.length + ' days tracked', color: '#e2e8f0' },
          { label: 'Avg Sentiment', value: (data.reduce((s, d) => s + d.sentiment, 0) / data.length).toFixed(2), sub: data.reduce((s, d) => s + d.sentiment, 0) / data.length < -0.1 ? 'Broadly Bearish' : 'Broadly Neutral', color: data.reduce((s, d) => s + d.sentiment, 0) / data.length < -0.1 ? '#ef4444' : '#94a3b8' },
        ].map(s => (
          <div key={s.label} style={{ padding: '0.75rem', borderRadius: '8px', background: 'rgba(15,23,42,0.8)', border: '1px solid #1e293b' }}>
            <div style={{ fontSize: '0.62rem', color: '#475569', textTransform: 'uppercase', marginBottom: '0.25rem' }}>{s.label}</div>
            <div style={{ fontSize: '1rem', fontWeight: 700, color: s.color, fontFamily: 'monospace' }}>{s.value}</div>
            <div style={{ fontSize: '0.62rem', color: '#334155', marginTop: '0.1rem' }}>{s.sub}</div>
          </div>
        ))}
      </div>
    </div>
  )
}



// ── Deep Dive AI Chat (RAG) ───────────────────────────────────────────────────
type ChatMsg = { role: 'user' | 'assistant'; content: string; sources?: any[] }

const SUGGESTED_QUESTIONS = [
  "What are the key risks for equities right now?",
  "How is this theme affecting FX markets?",
  "What do central banks say about this?",
  "Which assets are most exposed to this theme?",
  "What's the short-term outlook based on recent news?",
]

function DeepDiveChat({ theme }: { theme: Theme }) {
  const [messages, setMessages] = useState<ChatMsg[]>([])
  const [input, setInput]       = useState('')
  const [loading, setLoading]   = useState(false)
  const [expandedSources, setExpandedSources] = useState<Record<number,boolean>>({})
  const bottomRef               = useRef<HTMLDivElement>(null)
  const inputRef                = useRef<HTMLInputElement>(null)

  useEffect(() => { setMessages([]); setInput('') }, [theme.id])
  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, loading])

  const sendMessage = async (question: string) => {
    if (!question.trim() || loading) return
    const q = question.trim()
    setInput('')
    setMessages(prev => [...prev, { role: 'user', content: q }])
    setLoading(true)
    try {
      const res = await fetch(API + '/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ theme: theme.name, question: q, history: messages.slice(-6).map(m => ({ role: m.role, content: m.content })) }),
      })
      const data = await res.json()
      setMessages(prev => [...prev, { role: 'assistant', content: data.answer || data.error, sources: data.sources }])
    } catch {
      setMessages(prev => [...prev, { role: 'assistant', content: 'Connection error — please try again.' }])
    }
    setLoading(false)
    inputRef.current?.focus()
  }

  const handleKey = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(input) }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '0' }}>

      {/* Terminal-style header bar */}
      <div style={{ padding: '0.75rem 1.25rem', borderRadius: '10px 10px 0 0', background: '#0a0f1e', border: '1px solid #1e293b', borderBottom: '1px solid #7c3aed', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
          {/* Terminal dots */}
          <div style={{ display: 'flex', gap: '0.35rem' }}>
            <div style={{ width: 10, height: 10, borderRadius: '50%', background: '#ef4444' }} />
            <div style={{ width: 10, height: 10, borderRadius: '50%', background: '#f59e0b' }} />
            <div style={{ width: 10, height: 10, borderRadius: '50%', background: '#10b981' }} />
          </div>
          <div style={{ width: '1px', height: 16, background: '#1e293b' }} />
          <Bot size={13} style={{ color: '#a78bfa' }} />
          <span style={{ fontSize: '0.78rem', fontWeight: 700, color: '#ffffff', letterSpacing: '0.04em' }}>
            AI Analyst — Deep Dive
          </span>
          <span style={{ fontSize: '0.65rem', padding: '0.15rem 0.5rem', borderRadius: '4px', background: '#7c3aed', color: '#fff', fontWeight: 600, letterSpacing: '0.03em' }}>
            RAG · Groq Llama 3.1
          </span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
          <div style={{ fontSize: '0.68rem', color: '#64748b' }}>
            Context: <span style={{ color: '#a78bfa', fontWeight: 600 }}>{theme.name}</span>
          </div>
          <div style={{ fontSize: '0.62rem', padding: '0.12rem 0.5rem', borderRadius: '4px', background: '#78160c22', border: '1px solid #f59e0b55', color: '#f59e0b', fontWeight: 700, letterSpacing: '0.03em' }}>
            ⚠ Not Financial Advice
          </div>
        </div>
      </div>

      {/* Chat area */}
      <div style={{ background: '#050c1a', border: '1px solid #1e293b', borderTop: 'none', padding: '1rem', minHeight: '320px', maxHeight: '440px', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '1rem' }}>

        {/* Empty state */}
        {messages.length === 0 && (
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '1rem', paddingBottom: '0.75rem', borderBottom: '1px solid #0f172a' }}>
              <div style={{ width: 2, height: 16, background: '#7c3aed', borderRadius: '2px' }} />
              <span style={{ fontSize: '0.72rem', color: '#64748b', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.08em' }}>
                Suggested questions
              </span>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
              {SUGGESTED_QUESTIONS.map((q, i) => (
                <button key={q} onClick={() => sendMessage(q)}
                  style={{ textAlign: 'left', padding: '0.65rem 1rem', borderRadius: '6px', background: '#0a1628', border: '1px solid #1e293b', color: '#cbd5e1', fontSize: '0.82rem', cursor: 'pointer', fontFamily: 'Georgia, serif', display: 'flex', alignItems: 'center', gap: '0.75rem', transition: 'all 0.15s' }}
                  onMouseEnter={e => { const el = e.currentTarget; el.style.borderColor = '#7c3aed'; el.style.background = '#0f1e3a'; el.style.color = '#f1f5f9' }}
                  onMouseLeave={e => { const el = e.currentTarget; el.style.borderColor = '#1e293b'; el.style.background = '#0a1628'; el.style.color = '#cbd5e1' }}>
                  <span style={{ fontSize: '0.65rem', color: '#475569', fontFamily: 'monospace', fontWeight: 700, flexShrink: 0 }}>0{i+1}</span>
                  <span>{q}</span>
                  <span style={{ marginLeft: 'auto', color: '#334155', fontSize: '0.72rem' }}>→</span>
                </button>
              ))}
            </div>
            <div style={{ marginTop: '1rem', padding: '0.6rem 0.875rem', borderRadius: '6px', background: '#0a1220', border: '1px solid #0f2040', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <span style={{ fontSize: '0.65rem', color: '#1d4ed8', fontFamily: 'monospace', fontWeight: 700 }}>ℹ</span>
              <span style={{ fontSize: '0.7rem', color: '#475569' }}>
                Answers are grounded exclusively in your ingested articles — the AI cannot hallucinate beyond the available data.
              </span>
            </div>
            <div style={{ marginTop: '0.5rem', padding: '0.6rem 0.875rem', borderRadius: '6px', background: '#1c100022', border: '1px solid #f59e0b33', display: 'flex', alignItems: 'flex-start', gap: '0.5rem' }}>
              <span style={{ fontSize: '0.65rem', color: '#f59e0b', flexShrink: 0, marginTop: '0.05rem' }}>⚠</span>
              <span style={{ fontSize: '0.68rem', color: '#92400e', lineHeight: 1.5 }}>
                <strong style={{ color: '#f59e0b' }}>Disclaimer:</strong> This tool provides factual news synthesis for informational purposes only. It does not constitute financial advice, investment recommendations, or trading signals. MacroSight is not licensed under the MAS Financial Advisers Act. Always consult a licensed financial adviser before making investment decisions.
              </span>
            </div>
          </div>
        )}

        {/* Messages */}
        {messages.map((msg, idx) => (
          <div key={idx} style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem' }}>
            {/* Role label */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
              <div style={{ width: 20, height: 20, borderRadius: '4px', background: msg.role === 'user' ? '#1e1b4b' : '#0a1628', border: '1px solid ' + (msg.role === 'user' ? '#7c3aed' : '#1e3a5f'), display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                {msg.role === 'user' ? <User size={10} style={{ color: '#a78bfa' }} /> : <Bot size={10} style={{ color: '#38bdf8' }} />}
              </div>
              <span style={{ fontSize: '0.65rem', fontWeight: 700, color: msg.role === 'user' ? '#a78bfa' : '#38bdf8', textTransform: 'uppercase', letterSpacing: '0.08em' }}>
                {msg.role === 'user' ? 'You' : 'AI Analyst'}
              </span>
              <div style={{ flex: 1, height: '1px', background: '#0f172a' }} />
            </div>

            {/* Message content */}
            <div style={{ marginLeft: '1.75rem', padding: '0.875rem 1rem', borderRadius: '0 8px 8px 8px', background: msg.role === 'user' ? '#0f1632' : '#071020', border: '1px solid ' + (msg.role === 'user' ? '#2e2b5a' : '#0f2040'), fontSize: '0.85rem', color: '#e2e8f0', lineHeight: 1.7, whiteSpace: 'pre-wrap' }}>
              {msg.content}
            </div>

            {/* Sources — expandable */}
            {msg.role === 'assistant' && msg.sources && msg.sources.length > 0 &&
             msg.sources[0] && !msg.content.startsWith('This platform provides factual news synthesis only') && (() => {
               const isExpanded = !!expandedSources[idx]
               const shown = isExpanded ? msg.sources : msg.sources.slice(0, 4)
               const hidden = msg.sources.length - 4
               return (
                 <div style={{ marginLeft: '1.75rem', padding: '0.625rem 0.875rem', borderRadius: '6px', background: '#020912', border: '1px solid #0f2040' }}>
                   <div style={{ fontSize: '0.62rem', color: '#1d4ed8', textTransform: 'uppercase', letterSpacing: '0.1em', fontWeight: 700, marginBottom: '0.4rem', display: 'flex', alignItems: 'center', gap: '0.3rem' }}>
                     <span>📎</span> Context articles used ({msg.sources.length})
                   </div>
                   <div style={{ display: 'flex', flexDirection: 'column', gap: '0.3rem' }}>
                     {shown.map((s: any, si: number) => (
                       <div key={si} style={{ display: 'flex', alignItems: 'flex-start', gap: '0.5rem' }}>
                         <span style={{ fontSize: '0.62rem', color: '#1d4ed8', fontFamily: 'monospace', fontWeight: 700, flexShrink: 0, marginTop: '0.1rem' }}>[{s.index}]</span>
                         <div style={{ display: 'flex', flexDirection: 'column', gap: '0.05rem' }}>
                           {s.url ? (
                             <a href={s.url} target="_blank" rel="noreferrer" style={{ fontSize: '0.72rem', color: '#60a5fa', textDecoration: 'none', fontWeight: 500, lineHeight: 1.4 }}>
                               {(s.title || '').slice(0, 70)}{(s.title || '').length > 70 ? '…' : ''}
                             </a>
                           ) : (
                             <span style={{ fontSize: '0.72rem', color: '#60a5fa', lineHeight: 1.4 }}>{(s.title || '').slice(0, 70)}</span>
                           )}
                           <span style={{ fontSize: '0.62rem', color: '#334155' }}>
                             {s.source} · {s.date}
                             {s.sentiment !== undefined && (
                               <span style={{ marginLeft: '0.4rem', color: s.sentiment > 0.2 ? '#10b981' : s.sentiment < -0.2 ? '#ef4444' : '#64748b', fontWeight: 600 }}>
                                 {s.sentiment > 0.2 ? '↑ Bullish' : s.sentiment < -0.2 ? '↓ Bearish' : '→ Neutral'}
                               </span>
                             )}
                           </span>
                         </div>
                       </div>
                     ))}
                   </div>
                   {hidden > 0 && (
                     <button
                       onClick={() => setExpandedSources(prev => ({ ...prev, [idx]: !isExpanded }))}
                       style={{ marginTop: '0.6rem', display: 'block', background: 'none', border: '1px solid #1e3a5f', borderRadius: '4px', color: '#60a5fa', fontSize: '0.65rem', padding: '0.25rem 0.75rem', cursor: 'pointer', fontFamily: 'inherit', fontWeight: 600 }}
                     >
                       {isExpanded ? '▲ Show less' : `▼ Show ${hidden} more article${hidden > 1 ? 's' : ''}`}
                     </button>
                   )}
                 </div>
               )
             })()}
          </div>
        ))}

        {/* Loading */}
        {loading && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
              <div style={{ width: 20, height: 20, borderRadius: '4px', background: '#0a1628', border: '1px solid #1e3a5f', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                <Bot size={10} style={{ color: '#38bdf8' }} />
              </div>
              <span style={{ fontSize: '0.65rem', fontWeight: 700, color: '#38bdf8', textTransform: 'uppercase', letterSpacing: '0.08em' }}>AI Analyst</span>
              <div style={{ flex: 1, height: '1px', background: '#0f172a' }} />
            </div>
            <div style={{ marginLeft: '1.75rem', padding: '0.875rem 1rem', borderRadius: '0 8px 8px 8px', background: '#071020', border: '1px solid #0f2040', display: 'flex', gap: '0.4rem', alignItems: 'center' }}>
              {[0,1,2].map(i => (
                <div key={i} style={{ width: 7, height: 7, borderRadius: '50%', background: '#38bdf8', animation: 'bounce 1.2s infinite', animationDelay: i * 0.2 + 's', opacity: 0.7 }} />
              ))}
              <span style={{ fontSize: '0.7rem', color: '#334155', marginLeft: '0.25rem' }}>Analysing articles...</span>
            </div>
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      {/* Input bar */}
      <div style={{ padding: '0.75rem 1rem', borderRadius: '0 0 10px 10px', background: '#0a0f1e', border: '1px solid #1e293b', borderTop: '1px solid #1e293b' }}>
        <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
          <div style={{ flex: 1, display: 'flex', alignItems: 'center', gap: '0.5rem', padding: '0.6rem 0.875rem', borderRadius: '6px', background: '#050c1a', border: '1px solid ' + (input ? '#7c3aed' : '#1e293b'), transition: 'border-color 0.15s' }}>
            <span style={{ fontSize: '0.72rem', color: '#7c3aed', fontFamily: 'monospace', fontWeight: 700, flexShrink: 0 }}>&gt;</span>
            <input ref={inputRef} value={input} onChange={e => setInput(e.target.value)} onKeyDown={handleKey}
              placeholder={`Ask about ${theme.name}...`}
              style={{ flex: 1, background: 'none', border: 'none', outline: 'none', fontSize: '0.85rem', color: '#f1f5f9', fontFamily: 'Georgia, serif' }}
              disabled={loading}
            />
          </div>
          <button onClick={() => sendMessage(input)} disabled={loading || !input.trim()}
            style={{ padding: '0.6rem 1rem', borderRadius: '6px', background: input.trim() && !loading ? '#7c3aed' : '#0f172a', color: input.trim() && !loading ? '#fff' : '#334155', border: '1px solid ' + (input.trim() && !loading ? '#7c3aed' : '#1e293b'), cursor: input.trim() && !loading ? 'pointer' : 'default', display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.8rem', fontWeight: 600, fontFamily: 'inherit', transition: 'all 0.15s' }}>
            <Send size={12} />
            <span>Ask</span>
          </button>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginTop: '0.4rem' }}>
          <span style={{ fontSize: '0.62rem', color: '#334155' }}>
            ⚠ For informational purposes only · Not financial advice · Not MAS-licensed
          </span>
          {messages.length > 0 && (
            <button onClick={() => setMessages([])}
              style={{ background: 'none', border: 'none', color: '#334155', fontSize: '0.65rem', cursor: 'pointer', fontFamily: 'inherit' }}>
              Clear conversation
            </button>
          )}
        </div>
      </div>

    </div>
  )
}

// ── Pearson Correlation Helper ───────────────────────────────────────────────
function pearsonCorr(a: number[], b: number[]): number {
  const n = Math.min(a.length, b.length)
  if (n < 2) return 0
  const ax = a.slice(-n), bx = b.slice(-n)
  const ma = ax.reduce((s, v) => s + v, 0) / n
  const mb = bx.reduce((s, v) => s + v, 0) / n
  const num = ax.reduce((s, v, i) => s + (v - ma) * (bx[i] - mb), 0)
  const da  = Math.sqrt(ax.reduce((s, v) => s + (v - ma) ** 2, 0))
  const db  = Math.sqrt(bx.reduce((s, v) => s + (v - mb) ** 2, 0))
  if (da === 0 || db === 0) return 0
  return parseFloat((num / (da * db)).toFixed(3))
}

// ── Correlation Network Graph ─────────────────────────────────────────────────
function CorrelationNetwork({ themes, allTimelines, articles, onThemeClick }: {
  themes: Theme[]
  allTimelines: Record<string, TimelinePoint[]>
  articles: Article[]
  onThemeClick: (name: string) => void
}) {
  const svgRef = useRef<SVGSVGElement>(null)
  const [tooltip, setTooltip] = useState<{ x: number; y: number; text: string } | null>(null)
  const [hoveredNode, setHoveredNode] = useState<string | null>(null)
  const [hoveredEdge, setHoveredEdge] = useState<string | null>(null)

  // Build correlation matrix
  const themeNames = themes.map(t => t.name)
  const edges: { source: string; target: string; corr: number; strength: number }[] = []

  for (let i = 0; i < themeNames.length; i++) {
    for (let j = i + 1; j < themeNames.length; j++) {
      const a = (allTimelines[themeNames[i]] || []).map(d => d.sentiment)
      const b = (allTimelines[themeNames[j]] || []).map(d => d.sentiment)
      const corr = pearsonCorr(a, b)
      if (Math.abs(corr) > 0.15) {
        edges.push({ source: themeNames[i], target: themeNames[j], corr, strength: Math.abs(corr) })
      }
    }
  }

  // Force-directed layout — fixed positions in a pentagon
  const W = 620, H = 380
  const cx = W / 2, cy = H / 2, r = 130
  const positions: Record<string, { x: number; y: number }> = {}
  themeNames.forEach((name, i) => {
    const angle = (i / themeNames.length) * 2 * Math.PI - Math.PI / 2
    positions[name] = { x: cx + r * Math.cos(angle), y: cy + r * Math.sin(angle) }
  })

  const STATUS_COLORS: Record<string, string> = { hot: '#ef4444', cool: '#3b82f6', neutral: '#94a3b8' }

  // Compute theme sentiment from articles
  const getThemeSentAvg = (name: string) => {
    const arts = articles.filter(a => a.theme === name)
    if (!arts.length) return 0
    return arts.reduce((s, a) => s + a.sentiment, 0) / arts.length
  }

  const shortName = (name: string) => name.replace(' Economic Slowdown','').replace(' Energy Crisis','').replace(' Policy','').replace(' Pressure','').replace(' Inflation','Inflation')

  if (!themes.length) return (
    <div style={{ padding: '3rem', textAlign: 'center', color: '#475569', fontSize: '0.82rem' }}>
      Loading correlation data...
    </div>
  )

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
      {/* Header */}
      <div style={{ padding: '0.875rem 1rem', borderRadius: '10px', background: 'rgba(15,23,42,0.8)', border: '1px solid #1e293b' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '0.5rem' }}>
          <div>
            <div style={{ fontSize: '0.68rem', color: '#475569', textTransform: 'uppercase', letterSpacing: '0.06em', fontWeight: 700 }}>
              🔗 Macro Theme Correlation Network
            </div>
            <div style={{ fontSize: '0.72rem', color: '#64748b', marginTop: '0.2rem' }}>
              Pearson correlation of 14-day sentiment series · Click any node to explore theme
            </div>
          </div>
          <div style={{ display: 'flex', gap: '0.75rem', fontSize: '0.65rem' }}>
            {[['#10b981','Strong positive (>0.6)'],['#f59e0b','Moderate (0.3–0.6)'],['#ef444488','Negative correlation']].map(([c, l]) => (
              <div key={l} style={{ display: 'flex', alignItems: 'center', gap: '0.3rem' }}>
                <div style={{ width: 20, height: 3, background: c, borderRadius: '2px' }} />
                <span style={{ color: '#475569' }}>{l}</span>
              </div>
            ))}
          </div>
        </div>

        {/* SVG Network */}
        <div style={{ position: 'relative', display: 'flex', justifyContent: 'center' }}>
          <svg ref={svgRef} width={W} height={H} style={{ overflow: 'visible' }}>
            <defs>
              {/* Glow filters */}
              <filter id="glow-red"><feGaussianBlur stdDeviation="4" result="coloredBlur"/><feMerge><feMergeNode in="coloredBlur"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
              <filter id="glow-blue"><feGaussianBlur stdDeviation="4" result="coloredBlur"/><feMerge><feMergeNode in="coloredBlur"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
              <filter id="glow-purple"><feGaussianBlur stdDeviation="6" result="coloredBlur"/><feMerge><feMergeNode in="coloredBlur"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
            </defs>

            {/* Edges */}
            {edges.map(edge => {
              const s = positions[edge.source], t = positions[edge.target]
              if (!s || !t) return null
              const isPos   = edge.corr > 0
              const isStrong = edge.strength > 0.6
              const isMed   = edge.strength > 0.3
              const color   = isPos ? (isStrong ? '#10b981' : '#f59e0b') : '#ef4444'
              const opacity = hoveredNode ? (hoveredNode === edge.source || hoveredNode === edge.target ? 1 : 0.08) : (hoveredEdge === edge.source + edge.target ? 1 : 0.5)
              const strokeW = isStrong ? 3.5 : isMed ? 2 : 1.2
              const edgeKey = edge.source + edge.target
              return (
                <g key={edgeKey}>
                  {/* Invisible thick hit area */}
                  <line x1={s.x} y1={s.y} x2={t.x} y2={t.y} stroke="transparent" strokeWidth={16}
                    style={{ cursor: 'pointer' }}
                    onMouseEnter={e => { setHoveredEdge(edgeKey); setTooltip({ x: (s.x+t.x)/2, y: (s.y+t.y)/2 - 12, text: `${edge.source.split(' ')[0]} ↔ ${edge.target.split(' ')[0]}: ${edge.corr > 0 ? '+' : ''}${edge.corr.toFixed(2)} ${isPos ? '(moves together)' : '(inverse)'}` }) }}
                    onMouseLeave={() => { setHoveredEdge(null); setTooltip(null) }}
                  />
                  <line x1={s.x} y1={s.y} x2={t.x} y2={t.y}
                    stroke={color} strokeWidth={strokeW} opacity={opacity}
                    strokeDasharray={isPos ? 'none' : '6 3'}
                    style={{ pointerEvents: 'none', transition: 'opacity 0.2s' }}
                  />
                  {/* Correlation label on strong edges */}
                  {isStrong && (
                    <text x={(s.x+t.x)/2} y={(s.y+t.y)/2 - 6} textAnchor="middle"
                      style={{ fontSize: '9px', fill: color, fontFamily: 'monospace', pointerEvents: 'none', opacity }}>
                      {edge.corr > 0 ? '+' : ''}{edge.corr.toFixed(2)}
                    </text>
                  )}
                </g>
              )
            })}

            {/* Nodes */}
            {themeNames.map(name => {
              const pos = positions[name]
              if (!pos) return null
              const theme     = themes.find(t => t.name === name)
              const status    = theme?.status || 'neutral'
              const nodeColor = STATUS_COLORS[status] || '#94a3b8'
              const sentAvg   = getThemeSentAvg(name)
              const isHovered = hoveredNode === name
              const connEdges = edges.filter(e => e.source === name || e.target === name)
              const nodeR     = 32 + Math.min(theme?.article_count || 0, 20)

              return (
                <g key={name} style={{ cursor: 'pointer' }}
                  onClick={() => onThemeClick(name)}
                  onMouseEnter={() => { setHoveredNode(name); setTooltip({ x: pos.x, y: pos.y - nodeR - 10, text: `${name} · ${connEdges.length} correlations · avg sentiment ${sentAvg.toFixed(2)}` }) }}
                  onMouseLeave={() => { setHoveredNode(null); setTooltip(null) }}>
                  {/* Outer glow ring */}
                  <circle cx={pos.x} cy={pos.y} r={nodeR + 8}
                    fill="none" stroke={nodeColor} strokeWidth={1}
                    opacity={isHovered ? 0.4 : 0.12}
                    style={{ transition: 'opacity 0.2s' }}
                  />
                  {/* Main node */}
                  <circle cx={pos.x} cy={pos.y} r={nodeR}
                    fill={`${nodeColor}22`}
                    stroke={nodeColor} strokeWidth={isHovered ? 2.5 : 1.5}
                    filter={isHovered ? 'url(#glow-purple)' : undefined}
                    style={{ transition: 'all 0.2s' }}
                  />
                  {/* Sentiment fill arc — visual indicator */}
                  {sentAvg !== 0 && (
                    <circle cx={pos.x} cy={pos.y} r={nodeR * 0.55}
                      fill={sentAvg < -0.1 ? '#ef444433' : sentAvg > 0.1 ? '#10b98133' : '#94a3b822'}
                      stroke="none"
                    />
                  )}
                  {/* Status badge */}
                  <rect x={pos.x - 18} y={pos.y - nodeR - 1} width={36} height={14} rx={7}
                    fill={nodeColor} opacity={0.9}
                  />
                  <text x={pos.x} y={pos.y - nodeR + 10} textAnchor="middle"
                    style={{ fontSize: '7px', fill: '#fff', fontWeight: 700, fontFamily: 'monospace', pointerEvents: 'none' }}>
                    {status.toUpperCase()}
                  </text>
                  {/* Theme short name */}
                  <text x={pos.x} y={pos.y - 6} textAnchor="middle"
                    style={{ fontSize: '10px', fill: '#e2e8f0', fontWeight: 700, fontFamily: 'Georgia, serif', pointerEvents: 'none' }}>
                    {shortName(name).split(' ')[0]}
                  </text>
                  <text x={pos.x} y={pos.y + 8} textAnchor="middle"
                    style={{ fontSize: '10px', fill: '#e2e8f0', fontFamily: 'Georgia, serif', pointerEvents: 'none' }}>
                    {shortName(name).split(' ').slice(1).join(' ')}
                  </text>
                  {/* Sentiment score */}
                  <text x={pos.x} y={pos.y + 22} textAnchor="middle"
                    style={{ fontSize: '9px', fill: sentAvg < -0.1 ? '#ef4444' : sentAvg > 0.1 ? '#10b981' : '#64748b', fontFamily: 'monospace', pointerEvents: 'none' }}>
                    {sentAvg > 0 ? '+' : ''}{sentAvg.toFixed(2)}
                  </text>
                </g>
              )
            })}

            {/* Tooltip */}
            {tooltip && (
              <g style={{ pointerEvents: 'none' }}>
                <rect x={tooltip.x - 120} y={tooltip.y - 18} width={240} height={22} rx={6}
                  fill="#0f1729" stroke="#334155" strokeWidth={1} opacity={0.95} />
                <text x={tooltip.x} y={tooltip.y - 3} textAnchor="middle"
                  style={{ fontSize: '10px', fill: '#e2e8f0', fontFamily: 'Georgia, serif' }}>
                  {tooltip.text}
                </text>
              </g>
            )}
          </svg>
        </div>
      </div>

      {/* Correlation table */}
      <div style={{ padding: '0.875rem 1rem', borderRadius: '10px', background: 'rgba(15,23,42,0.8)', border: '1px solid #1e293b' }}>
        <div style={{ fontSize: '0.68rem', color: '#475569', textTransform: 'uppercase', letterSpacing: '0.06em', fontWeight: 700, marginBottom: '0.75rem' }}>
          Correlation Matrix — 14-Day Sentiment Series
        </div>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.72rem' }}>
            <thead>
              <tr>
                <th style={{ padding: '0.35rem 0.5rem', textAlign: 'left', color: '#475569', fontWeight: 600 }}>Theme</th>
                {themeNames.map(n => (
                  <th key={n} style={{ padding: '0.35rem 0.5rem', textAlign: 'center', color: '#475569', fontWeight: 600, fontSize: '0.65rem' }}>
                    {shortName(n).split(' ')[0]}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {themeNames.map(row => (
                <tr key={row}>
                  <td style={{ padding: '0.35rem 0.5rem', color: '#94a3b8', fontWeight: 500, whiteSpace: 'nowrap' }}>{shortName(row)}</td>
                  {themeNames.map(col => {
                    if (row === col) return <td key={col} style={{ padding: '0.35rem 0.5rem', textAlign: 'center', color: '#334155', fontFamily: 'monospace' }}>—</td>
                    const a = (allTimelines[row] || []).map(d => d.sentiment)
                    const b = (allTimelines[col] || []).map(d => d.sentiment)
                    const corr = pearsonCorr(a, b)
                    const bg = corr > 0.6 ? '#10b98133' : corr > 0.3 ? '#f59e0b22' : corr < -0.3 ? '#ef444422' : 'transparent'
                    const col2 = corr > 0.3 ? '#10b981' : corr < -0.3 ? '#ef4444' : '#475569'
                    return (
                      <td key={col} style={{ padding: '0.35rem 0.5rem', textAlign: 'center', background: bg, borderRadius: '4px', color: col2, fontFamily: 'monospace', fontWeight: Math.abs(corr) > 0.3 ? 700 : 400 }}>
                        {corr > 0 ? '+' : ''}{corr.toFixed(2)}
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div style={{ marginTop: '0.6rem', fontSize: '0.62rem', color: '#334155' }}>
          Pearson r coefficient · Green = themes move together · Red = inverse relationship · Computed from daily sentiment averages
        </div>
      </div>
    </div>
  )
}

// ── Main Dashboard ────────────────────────────────────────────────────────────
export default function Dashboard() {
  const [themes, setThemes]               = useState<Theme[]>([])
  const [articles, setArticles]           = useState<Article[]>([])
  const [risks, setRisks]                 = useState<Risk[]>([])
  const [sparklines, setSparklines]       = useState<Record<string, number[]>>({})
  const [selectedTheme, setSelectedTheme] = useState<Theme | null>(null)
  const [search, setSearch]               = useState('')
  const [loading, setLoading]             = useState(true)
  const [ingesting, setIngesting]         = useState(false)
  const [apiStatus, setApiStatus]         = useState<'ok' | 'error' | 'checking'>('checking')
  const [sentimentEngine, setSentimentEngine] = useState<string>('')
  const [toasts, setToasts]               = useState<Toast[]>([])
  const [trendDebug, setTrendDebug]       = useState<TrendDebug>(null)
  const [showDebug, setShowDebug]         = useState(false)
  const [genRisks, setGenRisks]           = useState(false)
  const [riskSource, setRiskSource]       = useState<'groq-ai' | 'static' | null>(null)
  const [activeTab, setActiveTab]         = useState<'feed' | 'timeline' | 'network' | 'chat'>('feed')
  const [timelineData, setTimelineData]   = useState<TimelinePoint[]>([])
  const [themeSentiments, setThemeSentiments] = useState<Record<string, {label: string; color: string}>>({})
  const [allTimelines, setAllTimelines]       = useState<Record<string, TimelinePoint[]>>({})

  const toast = useCallback((message: string, type: Toast['type'] = 'info') => {
    const id = Date.now()
    setToasts(t => [...t, { id, message, type }])
    setTimeout(() => setToasts(t => t.filter(x => x.id !== id)), 4000)
  }, [])

  const checkHealth = useCallback(async () => {
    try {
      const r = await fetch(API + '/health', { signal: AbortSignal.timeout(3000) })
      const d = await r.json()
      setApiStatus(d.status === 'ok' ? 'ok' : 'error')
      if (d.sentiment_engine) setSentimentEngine(d.sentiment_engine)
    } catch { setApiStatus('error') }
  }, [])

  const fetchSparklines = useCallback(async (list: Theme[]) => {
    const out: Record<string, number[]> = {}
    await Promise.all(list.slice(0, 6).map(async t => {
      try {
        const r = await fetch(API + '/api/themes/' + encodeURIComponent(t.name) + '/timeline')
        const d = await r.json()
        out[t.name] = d.slice(-7).map((x: any) => x.count)
      } catch { out[t.name] = [] }
    }))
    setSparklines(out)
  }, [])

  // Fetch full sentiment for each theme (not limited by 200-article slice)
  const fetchThemeSentiments = useCallback(async (themeList: Theme[]) => {
    const out: Record<string, {label: string; color: string}> = {}
    await Promise.all(themeList.map(async t => {
      try {
        const r = await fetch(API + '/api/articles/?theme=' + encodeURIComponent(t.name) + '&limit=200')
        const d = await r.json()
        const arts: Article[] = d.articles || []
        if (!arts.length) { out[t.name] = { label: '→ Neutral', color: '#475569' }; return }
        const getW = (pub: string) => { const d = (Date.now() - new Date(pub).getTime()) / 86400000; return d <= 1 ? 1.0 : d <= 3 ? 0.7 : d <= 7 ? 0.4 : 0.1 }
        const tw = arts.reduce((s, a) => s + getW(a.published_at), 0) || 1
        const avg = arts.reduce((s, a) => s + a.sentiment * getW(a.published_at), 0) / tw
        const bearPct = Math.round((arts.reduce((s, a) => s + (a.sentiment < -0.3 ? getW(a.published_at) : 0), 0) / tw) * 100)
        const bullPct = Math.round((arts.reduce((s, a) => s + (a.sentiment >  0.3 ? getW(a.published_at) : 0), 0) / tw) * 100)
        const sent = (bearPct > 35 || avg < -0.25) ? 'Bearish' : (bullPct > 35 || avg > 0.25) ? 'Bullish' : 'Neutral'
        out[t.name] = {
          label: sent === 'Bearish' ? '↓ Bearish' : sent === 'Bullish' ? '↑ Bullish' : '→ Neutral',
          color: sent === 'Bearish' ? '#ef4444' : sent === 'Bullish' ? '#10b981' : '#475569'
        }
      } catch { out[t.name] = { label: '→ Neutral', color: '#475569' } }
    }))
    setThemeSentiments(out)
  }, [])

  const fetchAllTimelines = useCallback(async (themeList: Theme[]) => {
    try {
      const results = await Promise.all(themeList.map(async (th: Theme) => {
        try {
          const r = await fetch(API + '/api/themes/' + encodeURIComponent(th.name) + '/timeline')
          const d = await r.json()
          return [th.name, d.slice(-14).map((x: any) => ({ date: x.date, count: x.count, sentiment: parseFloat((x.sentiment || 0).toFixed(2)) }))]
        } catch { return [th.name, []] }
      }))
      const out: Record<string, TimelinePoint[]> = {}
      results.forEach(([name, data]: any) => { out[name] = data })
      setAllTimelines(out)
    } catch {}
  }, [])

  const fetchAll = useCallback(async () => {
    setLoading(true)
    try {
      const [t, a, r] = await Promise.all([
        fetch(API + '/api/themes/').then(r => r.json()).catch(() => []),
        fetch(API + '/api/articles/?limit=200').then(r => r.json()).catch(() => ({ articles: [] })),
        fetch(API + '/api/risks/').then(r => r.json()).catch(() => []),
      ])
      setThemes(t)
      setArticles(a.articles || [])
      setRisks(r)
      if (t.length > 0) {
        setSelectedTheme((prev: Theme | null) => prev ? t.find((x: Theme) => x.id === prev.id) || t[0] : t[0])
        fetchSparklines(t)
        fetchThemeSentiments(t)
        fetchAllTimelines(t)
      }
    } catch { toast('Failed to load dashboard', 'error') }
    setLoading(false)
  }, [toast, fetchSparklines, fetchThemeSentiments, fetchAllTimelines])

  const fetchTimeline = useCallback(async (name: string) => {
    try {
      const r = await fetch(API + '/api/themes/' + encodeURIComponent(name) + '/timeline')
      const d = await r.json()
      setTimelineData(d.slice(-14).map((x: any) => ({
        date: new Date(x.date).toLocaleDateString('en-SG', { day: 'numeric', month: 'short' }),
        count: x.count,
        sentiment: parseFloat((x.sentiment || 0).toFixed(2)),
      })))
    } catch { setTimelineData([]) }
  }, [])

  useEffect(() => {
    checkHealth(); fetchAll()
    const iv = setInterval(checkHealth, 30000)
    return () => clearInterval(iv)
  }, [checkHealth, fetchAll])

  useEffect(() => {
    if (selectedTheme) { fetchTimeline(selectedTheme.name); setActiveTab('feed') }
  }, [selectedTheme, fetchTimeline])

  const fetchDebug = async (name: string) => {
    try {
      const r = await fetch(API + '/api/themes/' + encodeURIComponent(name) + '/trend-debug')
      setTrendDebug(await r.json()); setShowDebug(true)
    } catch { toast('Could not load trend data', 'error') }
  }

  const ingestNews = async () => {
    setIngesting(true); toast('Fetching latest macro news...', 'info')
    try {
      await fetch(API + '/api/news/ingest', { method: 'POST' })
      setTimeout(async () => { await fetchAll(); setIngesting(false); toast('News ingestion complete', 'success') }, 5000)
    } catch { setIngesting(false); toast('News ingestion failed', 'error') }
  }

  const generateRisks = async (id: number, name: string) => {
    setGenRisks(true); toast('Generating risk analysis with AI...', 'info')
    try {
      const res = await fetch(API + '/api/risks/' + id + '/generate', { method: 'POST' })
      const data = await res.json()
      setRiskSource(data.source)
      setRisks(await fetch(API + '/api/risks/').then(r => r.json()))
      toast(data.source === 'groq-ai' ? 'AI-generated risks ready for ' + name : 'Risk implications loaded for ' + name, 'success')
    } catch { toast('Risk generation failed', 'error') }
    setGenRisks(false)
  }

  // Smart search: auto-switch theme
  useEffect(() => {
    if (!search || search.length < 3) return
    const sl = search.toLowerCase()
    for (const [themeName, keywords] of Object.entries(THEME_KEYWORDS)) {
      if (keywords.some(k => k.includes(sl) || sl.includes(k))) {
        const match = themes.find(t => t.name === themeName)
        if (match && match.id !== selectedTheme?.id) setSelectedTheme(match)
        return
      }
    }
    const counts: Record<string, number> = {}
    articles.forEach(a => { if (a.title.toLowerCase().includes(sl)) counts[a.theme] = (counts[a.theme] || 0) + 1 })
    const best = Object.entries(counts).sort((a, b) => b[1] - a[1])[0]
    if (best) { const match = themes.find(t => t.name === best[0]); if (match && match.id !== selectedTheme?.id) setSelectedTheme(match) }
  }, [search])

  const searchLower  = search.toLowerCase()
  const activeTheme  = selectedTheme
  const filtered     = articles.filter(a => {
    const byTheme  = activeTheme ? a.theme === activeTheme.name : true
    const bySearch = search ? a.title.toLowerCase().includes(searchLower) || (a.source || '').toLowerCase().includes(searchLower) : true
    return byTheme && bySearch
  })
  const themeRisks   = selectedTheme ? risks.filter(r => r.theme_id === selectedTheme.id) : risks.slice(0, 8)

  const sentStyle = (s: number) => {
    if (s < -0.3) return { border: '1px solid #ef444433', background: 'rgba(239,68,68,0.04)' }
    if (s > 0.3)  return { border: '1px solid #10b98133', background: 'rgba(16,185,129,0.04)' }
    return { border: '1px solid #1e293b', background: 'rgba(15,23,42,0.8)' }
  }
  const getSourceInfo = (source: string) => {
    const match = source?.match(/^\[(\w+)\]/)
    const key   = match?.[1]?.toLowerCase().replace('_', '') || 'news'
    return { cfg: SOURCE_BADGE[key] || SOURCE_BADGE.news, clean: source?.replace(/^\[\w+\]\s*/, '') || '' }
  }

  // Stats computation
  // Recency-weighted sentiment — recent articles matter more to asset managers
  const getRecencyWeight = (publishedAt: string): number => {
    const ageMs = Date.now() - new Date(publishedAt).getTime()
    const ageDays = ageMs / (1000 * 60 * 60 * 24)
    if (ageDays <= 1)  return 1.0   // today
    if (ageDays <= 3)  return 0.7   // 1-3 days
    if (ageDays <= 7)  return 0.4   // 4-7 days
    return 0.1                       // 8+ days old
  }
  const now = Date.now()
  const totalWeight  = filtered.reduce((s, a) => s + getRecencyWeight(a.published_at), 0) || 1
  const avgSent      = filtered.length ? filtered.reduce((s, a) => s + a.sentiment * getRecencyWeight(a.published_at), 0) / totalWeight : 0
  // Weighted counts for distribution bar
  const wBullish     = filtered.reduce((s, a) => s + (a.sentiment > 0.3  ? getRecencyWeight(a.published_at) : 0), 0)
  const wBearish     = filtered.reduce((s, a) => s + (a.sentiment < -0.3 ? getRecencyWeight(a.published_at) : 0), 0)
  const bullish      = filtered.filter(a => a.sentiment >  0.3).length
  const bearish      = filtered.filter(a => a.sentiment < -0.3).length
  const neutral      = filtered.length - bullish - bearish
  const total        = filtered.length || 1
  const bullPct      = Math.round((wBullish / totalWeight) * 100)
  const bearPct      = Math.round((wBearish / totalWeight) * 100)
  const neutPct      = 100 - bullPct - bearPct
  const sentLabel    = (bearPct > 35 || avgSent < -0.25) ? 'Bearish' : (bullPct > 35 || avgSent > 0.25) ? 'Bullish' : 'Neutral'
  const sentColor    = sentLabel === 'Bearish' ? '#ef4444' : sentLabel === 'Bullish' ? '#10b981' : '#94a3b8'
  const articlesToday = filtered.filter(a => new Date(a.published_at).toDateString() === new Date().toDateString()).length
  const latestDate  = filtered.length ? new Date(Math.max(...filtered.map(a => new Date(a.published_at).getTime()))) : null

  // ── API Offline Screen ───────────────────────────────────────────────────────
  if (apiStatus === 'error' && !loading && themes.length === 0) {
    return (
      <div style={{ minHeight: '100vh', background: '#0f172a', fontFamily: 'Georgia, serif', color: '#e2e8f0', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <div style={{ textAlign: 'center', maxWidth: '480px', padding: '2rem' }}>
          <div style={{ fontSize: '3rem', marginBottom: '1rem' }}>⚡</div>
          <h1 style={{ fontSize: '1.4rem', fontWeight: 800, color: '#ffffff', margin: '0 0 0.5rem' }}>
            <span style={{ color: '#a78bfa' }}>Macro</span>Sight
          </h1>
          <p style={{ fontSize: '0.82rem', color: '#64748b', fontStyle: 'italic', marginBottom: '2rem' }}>
            Know what moves markets before they move.
          </p>
          <div style={{ padding: '1.5rem', borderRadius: '12px', background: '#0a1220', border: '1px solid #ef444433', marginBottom: '1.5rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '0.5rem', marginBottom: '0.75rem' }}>
              <div style={{ width: 10, height: 10, borderRadius: '50%', background: '#ef4444' }} />
              <span style={{ fontSize: '0.82rem', fontWeight: 700, color: '#ef4444' }}>Backend API Offline</span>
            </div>
            <p style={{ fontSize: '0.75rem', color: '#475569', margin: '0 0 1rem', lineHeight: 1.6 }}>
              MacroSight cannot connect to the backend at <code style={{ color: '#a78bfa', background: '#1e1b4b', padding: '0.1rem 0.3rem', borderRadius: '3px' }}>localhost:8000</code>
            </p>
            <div style={{ textAlign: 'left', background: '#050c1a', borderRadius: '8px', padding: '1rem', border: '1px solid #1e293b' }}>
              <p style={{ fontSize: '0.7rem', color: '#64748b', margin: '0 0 0.5rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.08em' }}>To restart the backend:</p>
              <code style={{ fontSize: '0.72rem', color: '#10b981', display: 'block', lineHeight: 2 }}>
                docker compose up -d backend<br/>
                docker compose logs backend --tail=5
              </code>
            </div>
          </div>
          <button
            onClick={() => { setApiStatus('checking'); checkHealth(); fetchAll() }}
            style={{ padding: '0.6rem 1.5rem', borderRadius: '8px', background: '#7c3aed', border: 'none', color: '#ffffff', fontSize: '0.82rem', fontWeight: 700, cursor: 'pointer', fontFamily: 'inherit' }}
          >
            🔄 Retry Connection
          </button>
          <p style={{ fontSize: '0.65rem', color: '#334155', marginTop: '1rem' }}>
            Auto-retrying every 30 seconds
          </p>
        </div>
      </div>
    )
  }

  // ── Loading Screen ────────────────────────────────────────────────────────────
  if (loading && themes.length === 0) {
    return (
      <div style={{ minHeight: '100vh', background: '#0f172a', fontFamily: 'Georgia, serif', color: '#e2e8f0', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <div style={{ textAlign: 'center' }}>
          <h1 style={{ fontSize: '1.4rem', fontWeight: 800, color: '#ffffff', margin: '0 0 0.5rem' }}>
            <span style={{ color: '#a78bfa' }}>Macro</span>Sight
          </h1>
          <p style={{ fontSize: '0.78rem', color: '#64748b', marginBottom: '1.5rem', fontStyle: 'italic' }}>Connecting to backend...</p>
          <div style={{ display: 'flex', gap: '0.4rem', justifyContent: 'center' }}>
            {[0,1,2].map(i => (
              <div key={i} style={{ width: 8, height: 8, borderRadius: '50%', background: '#a78bfa', animation: 'bounce 1.2s infinite', animationDelay: i * 0.2 + 's', opacity: 0.7 }} />
            ))}
          </div>
        </div>
      </div>
    )
  }

  return (
    <div style={{ minHeight: '100vh', background: '#0f172a', fontFamily: 'Georgia, serif', color: '#e2e8f0' }}>

      {/* Toasts */}
      <div style={{ position: 'fixed', top: '1rem', right: '1rem', zIndex: 9999, display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
        {toasts.map(t => (
          <div key={t.id} style={{ padding: '0.75rem 1rem', borderRadius: '10px', fontSize: '0.85rem', animation: 'slideIn 0.3s ease', background: t.type === 'success' ? '#064e3b' : t.type === 'error' ? '#450a0a' : '#1e1b4b', border: '1px solid ' + (t.type === 'success' ? '#10b981' : t.type === 'error' ? '#ef4444' : '#7c3aed'), color: '#e2e8f0', maxWidth: '320px', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <span>{t.type === 'success' ? '✓' : t.type === 'error' ? '✗' : 'ℹ'}</span>
            {t.message}
          </div>
        ))}
      </div>

      {/* Bollinger Band Debug Modal */}
      {showDebug && trendDebug && (() => {
        const z = trendDebug.z_score
        const mean = trendDebug.rolling_mean
        const hot  = trendDebug.upper_band_hot_threshold
        const cool = trendDebug.lower_band_cool_threshold
        const status = z > 1 ? 'HOT' : z < -0.3 ? 'COOL' : 'NEUTRAL'
        const statusColor = status === 'HOT' ? '#ef4444' : status === 'COOL' ? '#3b82f6' : '#94a3b8'
        return (
          <div onClick={() => setShowDebug(false)} style={{ position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.7)', zIndex: 9998, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '1rem' }}>
            <div onClick={e => e.stopPropagation()} style={{ background: '#0f1729', border: '1px solid #7c3aed', borderRadius: '16px', padding: '1.5rem', maxWidth: '540px', width: '100%', animation: 'fadeIn 0.2s ease' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
                <div>
                  <h3 style={{ color: '#a78bfa', margin: '0 0 0.25rem', fontSize: '1rem' }}>📊 Why is this theme <span style={{ color: statusColor }}>{status}</span>?</h3>
                  <p style={{ color: '#475569', fontSize: '0.72rem', margin: 0 }}>Bollinger Band anomaly detection — same method as FT trending topics</p>
                </div>
                <button onClick={() => setShowDebug(false)} style={{ background: 'none', border: 'none', color: '#64748b', cursor: 'pointer' }}><X size={16} /></button>
              </div>
              <div style={{ background: status === 'HOT' ? '#ef444411' : status === 'COOL' ? '#3b82f611' : '#94a3b811', border: '1px solid ' + statusColor + '44', borderRadius: '10px', padding: '1rem', marginBottom: '1rem' }}>
                <p style={{ color: '#e2e8f0', fontSize: '0.88rem', lineHeight: 1.65, margin: 0 }}>
                  {status === 'HOT'     && <>This theme is receiving <strong style={{ color: '#ef4444' }}>{z.toFixed(1)}× more coverage than usual</strong>. The 14-day average is <strong>{mean.toFixed(1)} articles/day</strong> — today crossed the HOT threshold of <strong>{hot.toFixed(1)} articles/day</strong>, signalling an anomalous media spike asset managers should monitor.</>}
                  {status === 'COOL'    && <>This theme is receiving <strong style={{ color: '#3b82f6' }}>less coverage than usual</strong>. The 14-day average is <strong>{mean.toFixed(1)} articles/day</strong> — today dropped below the COOL threshold of <strong>{cool.toFixed(1)} articles/day</strong>, suggesting the theme is fading from market attention.</>}
                  {status === 'NEUTRAL' && <>This theme is receiving <strong style={{ color: '#94a3b8' }}>normal levels of coverage</strong>. The 14-day average is <strong>{mean.toFixed(1)} articles/day</strong>. Today's volume is within the expected range ({cool.toFixed(1)} – {hot.toFixed(1)} articles/day).</>}
                </p>
              </div>
              <div style={{ fontSize: '0.72rem', color: '#475569', marginBottom: '0.6rem', textTransform: 'uppercase', letterSpacing: '0.08em' }}>How it's calculated</div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.6rem', marginBottom: '1rem' }}>
                {[
                  { label: 'Z-Score (today vs history)', value: z.toFixed(2),    color: statusColor },
                  { label: '14-day avg (articles/day)',  value: mean.toFixed(2), color: '#e2e8f0' },
                  { label: 'HOT threshold (μ + 1σ)',     value: hot.toFixed(2),  color: '#ef4444' },
                  { label: 'COOL threshold (μ − 0.3σ)',  value: cool.toFixed(2), color: '#3b82f6' },
                ].map(item => (
                  <div key={item.label} style={{ background: '#1e293b', borderRadius: '8px', padding: '0.75rem' }}>
                    <div style={{ fontSize: '0.68rem', color: '#64748b', marginBottom: '0.25rem' }}>{item.label}</div>
                    <div style={{ fontSize: '1.1rem', fontWeight: 700, color: item.color, fontFamily: 'monospace' }}>{item.value}</div>
                  </div>
                ))}
              </div>
              <div style={{ background: '#1e293b', borderRadius: '8px', padding: '0.875rem' }}>
                <div style={{ fontSize: '0.68rem', color: '#475569', marginBottom: '0.5rem', textTransform: 'uppercase' }}>Volume band (14-day window)</div>
                <div style={{ position: 'relative', height: '8px', background: '#0f172a', borderRadius: '999px', marginBottom: '0.5rem' }}>
                  <div style={{ position: 'absolute', left: '20%', right: '20%', top: 0, bottom: 0, background: '#1e3a2f', borderRadius: '999px' }} />
                  <div style={{ position: 'absolute', left: '20%', width: '2px', top: '-3px', bottom: '-3px', background: '#3b82f6' }} />
                  <div style={{ position: 'absolute', right: '20%', width: '2px', top: '-3px', bottom: '-3px', background: '#ef4444' }} />
                  <div style={{ position: 'absolute', left: '50%', width: '2px', top: '-3px', bottom: '-3px', background: '#475569' }} />
                  <div style={{ position: 'absolute', left: Math.min(95, Math.max(2, 50 + z * 15)) + '%', width: '10px', height: '10px', borderRadius: '50%', background: statusColor, top: '-1px', transform: 'translateX(-50%)', boxShadow: '0 0 6px ' + statusColor }} />
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.65rem', color: '#475569' }}>
                  <span style={{ color: '#3b82f6' }}>← COOL ({cool.toFixed(1)})</span>
                  <span>NEUTRAL ZONE</span>
                  <span style={{ color: '#ef4444' }}>HOT ({hot.toFixed(1)}) →</span>
                </div>
              </div>
            </div>
          </div>
        )
      })()}

      {/* Header */}
      <header style={{ background: '#0f1729', borderBottom: '1px solid #1e293b', padding: '0.875rem 1.5rem' }}>
        <div style={{ maxWidth: '1400px', margin: '0 auto', display: 'flex', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
          <div style={{ flex: 1, minWidth: '200px' }}>
            <h1 style={{ fontSize: '1.2rem', fontWeight: 800, color: '#ffffff', margin: 0, letterSpacing: '-0.01em' }}>
              <span style={{ color: '#a78bfa' }}>Macro</span><span style={{ color: '#ffffff' }}>Sight</span>
            </h1>
            <p style={{ fontSize: '0.72rem', color: '#64748b', margin: '0.15rem 0 0', fontStyle: 'italic', letterSpacing: '0.01em' }}>Know what moves markets before they move.</p>
          </div>
          <SmartSearch value={search} onChange={v => setSearch(v)} onThemeSwitch={name => { const t = themes.find(th => th.name === name); if (t) setSelectedTheme(t) }} />
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', fontSize: '0.75rem' }}>
            {sentimentEngine && (
              <span style={{ fontSize: '0.65rem', padding: '0.15rem 0.6rem', borderRadius: '999px', background: sentimentEngine.includes('FinBERT') ? '#7c3aed22' : '#1e293b', border: '1px solid ' + (sentimentEngine.includes('FinBERT') ? '#7c3aed' : '#334155'), color: sentimentEngine.includes('FinBERT') ? '#a78bfa' : '#475569' }} title={sentimentEngine}>
                {sentimentEngine.includes('FinBERT') ? '🧠 FinBERT Active' : '📝 Keyword Scorer'}
              </span>
            )}
            {apiStatus === 'ok'    ? <><div style={{ width: 8, height: 8, borderRadius: '50%', background: '#10b981', boxShadow: '0 0 6px #10b981' }} /><span style={{ color: '#10b981' }}>API Connected</span></> : null}
            {apiStatus === 'error' ? <><WifiOff size={12} style={{ color: '#ef4444' }} /><span style={{ color: '#ef4444' }}>API Offline</span></> : null}
            {apiStatus === 'checking' ? <><div style={{ width: 8, height: 8, borderRadius: '50%', background: '#f59e0b' }} /><span style={{ color: '#f59e0b' }}>Checking...</span></> : null}
          </div>
          <button onClick={ingestNews} disabled={ingesting} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', padding: '0.5rem 1rem', borderRadius: '8px', fontSize: '0.85rem', background: ingesting ? '#1e293b' : '#7c3aed', color: '#fff', border: 'none', cursor: ingesting ? 'wait' : 'pointer', fontFamily: 'inherit' }}>
            <RefreshCw size={13} className={ingesting ? 'spin' : ''} />
            {ingesting ? 'Fetching...' : 'Ingest News'}
          </button>
        </div>
      </header>

      <div style={{ maxWidth: '1400px', margin: '0 auto', padding: '1.25rem 1.5rem' }}>
        <div className="dashboard-grid" style={{ display: 'grid', gridTemplateColumns: '260px 1fr 280px', gap: '1.25rem', alignItems: 'start' }}>

          {/* Sidebar — Theme list */}
          <div className="sidebar">
            <div style={{ fontSize: '0.72rem', fontWeight: 800, letterSpacing: '0.12em', color: '#64748b', textTransform: 'uppercase', marginBottom: '0.75rem', borderBottom: '1px solid #1e293b', paddingBottom: '0.5rem' }}>Macro Themes</div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
              {loading ? Array(5).fill(0).map((_, i) => (
                <div key={i} style={{ padding: '0.875rem', borderRadius: '12px', background: 'rgba(15,23,42,0.8)', border: '1px solid #1e293b' }}>
                  <div style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.5rem' }}><Skeleton w="48px" h="18px" r="999px" /><Skeleton w="60px" h="18px" r="999px" /></div>
                  <Skeleton h="14px" />
                  <div style={{ marginTop: '0.5rem' }}><Skeleton h="32px" r="4px" /></div>
                </div>
              )) : themes.map(theme => {
                const cfg = STATUS[theme.status] || STATUS.neutral
                const isSelected = selectedTheme?.id === theme.id
                const themeArticles = articles.filter(a => a.theme === theme.name)
                // Use pre-fetched per-theme sentiment (full dataset, not truncated 200-slice)
                const sentInfo = themeSentiments[theme.name] || { label: '→ Neutral', color: '#475569' }
                const themeSentLabel = sentInfo.label
                const themeSentColor = sentInfo.color
                return (
                  <button key={theme.id} onClick={() => setSelectedTheme(theme)} style={{ width: '100%', textAlign: 'left', padding: '0.875rem', borderRadius: '12px', cursor: 'pointer', background: isSelected ? '#1e1b4b' : 'rgba(15,23,42,0.8)', border: isSelected ? '1px solid #7c3aed' : '1px solid #1e293b' }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '0.4rem' }}>
                      <span style={{ fontSize: '0.7rem', fontWeight: 700, padding: '0.18rem 0.6rem', borderRadius: '999px', background: cfg.bg, color: cfg.color, letterSpacing: '0.04em' }}>{cfg.label}</span>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                        <span style={{ fontSize: '0.7rem', color: themeSentColor, fontWeight: 700 }}>{themeSentLabel}</span>
                        <span style={{ fontSize: '0.7rem', color: '#64748b', fontWeight: 500 }}>{themeArticles.length || theme.article_count}</span>
                        <button onClick={e => { e.stopPropagation(); fetchDebug(theme.name) }} style={{ background: 'none', border: 'none', cursor: 'pointer', color: '#475569', padding: 0, display: 'flex' }} title="Why this status?"><Info size={12} /></button>
                      </div>
                    </div>
                    <p style={{ fontSize: '0.88rem', fontWeight: 600, color: '#f1f5f9', margin: '0 0 0.5rem', lineHeight: 1.3 }}>{theme.name}</p>
                    {(sparklines[theme.name] || []).length > 1 && <Sparkline data={sparklines[theme.name]} color={cfg.color} />}
                  </button>
                )
              })}
            </div>
          </div>

          {/* Main Panel */}
          <div className="main-panel" style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
            {!loading && selectedTheme && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', animation: 'fadeIn 0.3s ease' }}>

                {/* Top stat row — 4 cards */}
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4,1fr)', gap: '0.6rem' }}>
                  {[
                    { label: 'Articles Today', value: articlesToday > 0 ? String(articlesToday) : '0', sub: articlesToday === 0 && latestDate ? 'Last: ' + latestDate.toLocaleDateString('en-SG', { day:'numeric', month:'short' }) : articlesToday > 0 ? 'ingested today' : 'Run Ingest News', color: articlesToday > 0 ? '#e2e8f0' : '#475569' },
                    { label: 'Total Articles',  value: String(filtered.length),  sub: selectedTheme.name.replace(' Slowdown','').replace(' Crisis',''), color: '#e2e8f0' },
                    { label: 'Sentiment',       value: sentLabel,                 sub: 'weighted avg ' + avgSent.toFixed(2), color: sentColor },
                    { label: 'Z-Score',         value: selectedTheme.trend_score?.toFixed(2) ?? '—', sub: (STATUS[selectedTheme.status] || STATUS.neutral).label + ' trend', color: (STATUS[selectedTheme.status] || STATUS.neutral).color },
                  ].map(s => (
                    <div key={s.label} style={{ padding: '0.75rem 1rem', borderRadius: '10px', background: 'rgba(15,23,42,0.8)', border: '1px solid #1e293b' }}>
                      <div style={{ fontSize: '0.65rem', color: '#64748b', marginBottom: '0.25rem', textTransform: 'uppercase', letterSpacing: '0.06em', fontWeight: 600 }}>{s.label}</div>
                      <div style={{ fontSize: '1.2rem', fontWeight: 700, color: s.color, fontFamily: 'monospace' }}>{s.value}</div>
                      <div style={{ fontSize: '0.68rem', color: '#475569', marginTop: '0.2rem', fontWeight: 500 }}>{s.sub}</div>
                    </div>
                  ))}
                </div>

                {/* Sentiment distribution bar */}
                {filtered.length > 0 && (
                  <div style={{ padding: '0.875rem 1rem', borderRadius: '10px', background: 'rgba(15,23,42,0.8)', border: '1px solid #1e293b' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.5rem' }}>
                      <span style={{ fontSize: '0.68rem', color: '#475569', textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: 700 }}>Sentiment Distribution — Recency-Weighted ML Output</span>
                      <span style={{ fontSize: '0.68rem', color: '#475569' }}>{filtered.length} articles analysed</span>
                    </div>

                    {/* Correlated themes row */}
                    {(() => {
                      const corrs = THEME_CORRELATIONS[selectedTheme?.name || ''] || []
                      if (!corrs.length) return null
                      return (
                        <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', alignItems: 'center', marginBottom: '0.5rem' }}>
                          <span style={{ fontSize: '0.65rem', color: '#475569', textTransform: 'uppercase', letterSpacing: '0.05em', flexShrink: 0 }}>🔗 Correlated:</span>
                          {corrs.map(c => {
                            const isPos = c.correlation > 0
                            const col = isPos ? '#f59e0b' : '#3b82f6'
                            return (
                              <button key={c.theme} onClick={() => { const t = themes.find(th => th.name === c.theme); if (t) setSelectedTheme(t) }} title={c.reason}
                                style={{ fontSize: '0.68rem', padding: '0.15rem 0.5rem', borderRadius: '999px', background: col + '15', color: col, border: '1px solid ' + col + '44', cursor: 'pointer', fontFamily: 'inherit' }}>
                                {c.theme.replace(' Policy','').replace(' Crisis','').replace(' Pressure','').replace(' Slowdown','')}
                                <span style={{ fontWeight: 700, marginLeft: '0.25rem' }}>{isPos ? '+' : ''}{c.correlation.toFixed(1)}</span>
                              </button>
                            )
                          })}
                        </div>
                      )
                    })()}

                    {/* Stacked bar */}
                    <div style={{ display: 'flex', height: '10px', borderRadius: '999px', overflow: 'hidden', gap: '1px', marginBottom: '0.5rem' }}>
                      {bullPct > 0 && <div style={{ width: bullPct + '%', background: 'linear-gradient(90deg,#10b981,#34d399)', transition: 'width 0.6s ease' }} title={bullPct + '% Bullish'} />}
                      {neutPct > 0 && <div style={{ width: neutPct + '%', background: '#334155', transition: 'width 0.6s ease' }} title={neutPct + '% Neutral'} />}
                      {bearPct > 0 && <div style={{ width: bearPct + '%', background: 'linear-gradient(90deg,#f97316,#ef4444)', transition: 'width 0.6s ease' }} title={bearPct + '% Bearish'} />}
                    </div>
                    <div style={{ display: 'flex', gap: '1.25rem' }}>
                      {[{ label:'Bullish', pct:bullPct, count:bullish, color:'#10b981' },{ label:'Neutral', pct:neutPct, count:neutral, color:'#94a3b8' },{ label:'Bearish', pct:bearPct, count:bearish, color:'#ef4444' }].map(item => (
                        <div key={item.label} style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                          <div style={{ width: 9, height: 9, borderRadius: '50%', background: item.color, flexShrink: 0 }} />
                          <span style={{ fontSize: '0.78rem', color: item.color, fontWeight: 700 }}>{item.pct}%</span>
                          <span style={{ fontSize: '0.75rem', color: '#94a3b8', fontWeight: 500 }}>{item.label}</span>
                          <span style={{ fontSize: '0.7rem', color: '#475569' }}>({item.count})</span>
                        </div>
                      ))}
                      <div style={{ marginLeft: 'auto', fontSize: '0.72rem', color: '#64748b', fontWeight: 500 }}>avg: <span style={{ color: sentColor, fontWeight: 700, fontFamily: 'monospace', fontSize: '0.75rem' }}>{avgSent.toFixed(2)}</span></div>
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* Tab bar */}
            {!loading && selectedTheme && (
              <div>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '0.75rem' }}>
                  <div style={{ display: 'flex', gap: '0', borderRadius: '8px', overflow: 'hidden', border: '1px solid #1e293b' }}>
                    {([['feed', Newspaper, 'News Feed'], ['timeline', BarChart2, '14-Day History'], ['network', Share2, 'Correlation Network'], ['chat', MessageSquare, 'Deep Dive AI']] as const).map(([tab, Icon, label]) => (
                      <button key={tab} onClick={() => setActiveTab(tab as any)}
                        style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', padding: '0.45rem 0.9rem', fontSize: '0.76rem', fontWeight: activeTab === tab ? 700 : 500, background: activeTab === tab ? '#7c3aed' : 'rgba(15,23,42,0.8)', color: activeTab === tab ? '#fff' : '#94a3b8', border: 'none', cursor: 'pointer', fontFamily: 'inherit' }}>
                        <Icon size={12} />{label}
                      </button>
                    ))}
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                    <div style={{ fontSize: '0.7rem', fontWeight: 700, letterSpacing: '0.1em', color: '#475569', textTransform: 'uppercase', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                      <Newspaper size={11} />{selectedTheme ? selectedTheme.name : 'All Themes'}{search && <span style={{ color: '#7c3aed' }}>· "{search}"</span>}
                    </div>
                    <span style={{ fontSize: '0.72rem', color: '#334155' }}>{filtered.length} articles</span>
                  </div>
                </div>

                {/* Timeline Tab */}
                {activeTab === 'timeline' && <TimelineChart data={timelineData} themeName={selectedTheme?.name || ''} />}

                {/* Correlation Network Tab */}
                {activeTab === 'network' && <CorrelationNetwork themes={themes} allTimelines={allTimelines} articles={articles} onThemeClick={(name) => { const t = themes.find(th => th.name === name); if (t) { setSelectedTheme(t); setActiveTab('feed') } }} />}

                {/* Deep Dive AI Chat Tab */}
                {activeTab === 'chat' && selectedTheme && <DeepDiveChat theme={selectedTheme} />}

                {/* Feed Tab */}
                {activeTab === 'feed' && (
                  loading ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
                      {Array(5).fill(0).map((_, i) => (
                        <div key={i} style={{ padding: '0.875rem', borderRadius: '12px', background: 'rgba(15,23,42,0.8)', border: '1px solid #1e293b' }}>
                          <Skeleton h="16px" w="85%" /><div style={{ marginTop: '0.5rem', display: 'flex', gap: '0.5rem' }}><Skeleton h="12px" w="60px" /><Skeleton h="12px" w="80px" /></div>
                        </div>
                      ))}
                    </div>
                  ) : filtered.length === 0 ? (
                    <div style={{ padding: '2.5rem 1.5rem', textAlign: 'center', border: '1px dashed #334155', borderRadius: '12px' }}>
                      {search ? (
                        <div>
                          <p style={{ color: '#64748b', margin: '0 0 1rem', fontSize: '0.9rem' }}>No articles matching <strong style={{ color: '#f59e0b' }}>"{search}"</strong></p>
                          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', justifyContent: 'center' }}>
                            {(THEME_KEYWORDS[selectedTheme?.name || ''] || Object.values(THEME_KEYWORDS).flat()).slice(0, 8).map(w => (
                              <button key={w} onClick={() => setSearch(w)} style={{ padding: '0.25rem 0.65rem', borderRadius: '999px', fontSize: '0.78rem', background: '#1e293b', border: '1px solid #7c3aed44', color: '#a78bfa', cursor: 'pointer', fontFamily: 'inherit' }}>{w}</button>
                            ))}
                          </div>
                        </div>
                      ) : (
                        <p style={{ color: '#475569', margin: 0 }}>No articles yet — click <strong style={{ color: '#7c3aed' }}>Ingest News</strong> to fetch the latest macro news</p>
                      )}
                    </div>
                  ) : (
                    <div>
                      {/* Source diversity bar */}
                      {(() => {
                        const counts: Record<string, number> = {}
                        filtered.forEach(a => { const key = (a.source?.match(/^\[(\w+)\]/)?.[1] || 'NEWS').toLowerCase().replace('_', ''); counts[key] = (counts[key] || 0) + 1 })
                        return (
                          <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', marginBottom: '0.75rem', padding: '0.5rem 0.75rem', background: 'rgba(15,23,42,0.6)', borderRadius: '8px', border: '1px solid #1e293b', alignItems: 'center' }}>
                            <span style={{ fontSize: '0.68rem', color: '#64748b', fontWeight: 700, letterSpacing: '0.06em', marginRight: '0.25rem' }}>SOURCES:</span>
                            {Object.entries(counts).map(([type, count]) => {
                              const b = SOURCE_BADGE[type] || SOURCE_BADGE.news
                              return <span key={type} style={{ fontSize: '0.7rem', padding: '0.18rem 0.55rem', borderRadius: '999px', background: b.color + '28', color: b.color, fontWeight: 500 }}>{b.icon} {b.label} <strong>{count}</strong></span>
                            })}
                          </div>
                        )
                      })()}

                      {/* Article cards */}
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem', maxHeight: '60vh', overflowY: 'auto', paddingRight: '0.25rem' }}>
                        {filtered.slice(0, 100).map((article, idx) => {
                          const { cfg, clean } = getSourceInfo(article.source)
                          return (
                            <div key={article.id} style={{ padding: '0.875rem', borderRadius: '12px', animation: 'fadeIn 0.2s ease', animationDelay: (idx * 0.03) + 's', animationFillMode: 'both', ...sentStyle(article.sentiment) }}>
                              <p style={{ fontSize: '0.88rem', fontWeight: 500, color: '#e2e8f0', margin: '0 0 0.4rem', lineHeight: 1.45 }}>{article.title.replace(/^\[VIDEO\]\s*/, '')}</p>
                              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                                <span style={{ fontSize: '0.65rem', fontWeight: 700, padding: '0.1rem 0.45rem', borderRadius: '999px', background: cfg.color + '22', color: cfg.color }}>{cfg.icon} {cfg.label}</span>
                                <span style={{ fontSize: '0.72rem', fontWeight: 600, color: '#7c3aed' }}>{clean}</span>
                                <span style={{ fontSize: '0.72rem', color: '#334155' }}>{article.published_at ? new Date(article.published_at).toLocaleDateString('en-SG', { day:'numeric', month:'short' }) : ''}</span>
                                <span style={{ fontSize: '0.68rem', fontWeight: 600, padding: '0.1rem 0.45rem', borderRadius: '999px', background: article.sentiment < -0.3 ? '#ef444422' : article.sentiment > 0.3 ? '#10b98122' : '#94a3b822', color: article.sentiment < -0.3 ? '#ef4444' : article.sentiment > 0.3 ? '#10b981' : '#94a3b8' }}>
                                  {article.sentiment < -0.3 ? '↓ Bearish' : article.sentiment > 0.3 ? '↑ Bullish' : '→ Neutral'}
                                </span>
                                {article.url && <a href={article.url} target="_blank" rel="noreferrer" style={{ fontSize: '0.72rem', color: '#3b82f6', marginLeft: 'auto', textDecoration: 'none' }}>Read →</a>}
                              </div>
                            </div>
                          )
                        })}
                      </div>
                    </div>
                  )
                )}
              </div>
            )}
          </div>

          {/* Risk Panel */}
          <div className="risk-panel">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '0.75rem' }}>
              <div style={{ fontSize: '0.7rem', fontWeight: 700, letterSpacing: '0.15em', color: '#475569', textTransform: 'uppercase', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                <AlertTriangle size={11} /> Risk Implications
                {riskSource === 'groq-ai' && <span style={{ fontSize: '0.62rem', padding: '0.1rem 0.4rem', borderRadius: '999px', background: '#7c3aed22', color: '#a78bfa', border: '1px solid #7c3aed44' }}>✨ AI</span>}
              </div>
              {selectedTheme && (
                <button onClick={() => generateRisks(selectedTheme.id, selectedTheme.name)} disabled={genRisks}
                  style={{ fontSize: '0.72rem', padding: '0.25rem 0.6rem', borderRadius: '8px', background: '#f59e0b22', color: '#f59e0b', border: '1px solid #f59e0b44', cursor: genRisks ? 'wait' : 'pointer', fontFamily: 'inherit' }}>
                  {genRisks ? '...' : '✨ Generate'}
                </button>
              )}
            </div>

            {/* Competitive context banner */}
            {!loading && themeRisks.length === 0 && (
              <div style={{ marginBottom: '0.75rem', padding: '0.6rem 0.75rem', background: '#1e1b4b', border: '1px solid #7c3aed44', borderRadius: '8px', fontSize: '0.72rem', color: '#a78bfa', lineHeight: 1.5 }}>
                💡 <strong>Bloomberg Terminal</strong> costs $24k/yr per seat. Click Generate for instant AI risk analysis — free.
              </div>
            )}

            {loading ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
                {Array(4).fill(0).map((_, i) => (
                  <div key={i} style={{ padding: '0.875rem', borderRadius: '12px', background: 'rgba(15,23,42,0.8)', border: '1px solid #1e293b' }}>
                    <div style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.5rem' }}><Skeleton w="20px" h="20px" r="4px" /><Skeleton w="50px" h="16px" r="4px" /></div>
                    <Skeleton h="12px" /><div style={{ marginTop: '0.35rem' }}><Skeleton h="12px" w="75%" /></div>
                  </div>
                ))}
              </div>
            ) : themeRisks.length === 0 ? (
              <div style={{ padding: '2rem 1rem', textAlign: 'center', border: '1px dashed #334155', borderRadius: '12px' }}>
                <p style={{ color: '#475569', fontSize: '0.82rem', margin: 0 }}>Select a theme and click ✨ Generate to load AI risk analysis</p>
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem', maxHeight: '70vh', overflowY: 'auto', paddingRight: '0.25rem' }}>
                {themeRisks.map((risk, idx) => {
                  let sources: {title: string; url: string; source: string}[] = []
                  try { sources = JSON.parse(risk.sources_json || '[]') } catch {}
                  const conf = risk.confidence || 0
                  const confColor = conf >= 0.8 ? '#10b981' : conf >= 0.5 ? '#f59e0b' : '#94a3b8'
                  const confLabel = conf >= 0.8 ? 'High' : conf >= 0.5 ? 'Medium' : 'Low'
                  return (
                    <div key={risk.id} style={{ padding: '0.875rem', borderRadius: '12px', animation: 'fadeIn 0.2s ease', animationDelay: (idx * 0.05) + 's', animationFillMode: 'both', background: 'rgba(15,23,42,0.8)', border: '1px solid ' + SEV_COLOR[risk.severity] + '33', borderLeft: '3px solid ' + SEV_COLOR[risk.severity] }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginBottom: '0.4rem' }}>
                        <span style={{ fontSize: '1rem' }}>{ASSET_ICON[risk.asset_class] || '🌐'}</span>
                        <span style={{ fontSize: '0.68rem', fontWeight: 700, color: SEV_COLOR[risk.severity], textTransform: 'uppercase' }}>{risk.severity}</span>
                        <span style={{ fontSize: '0.68rem', color: '#475569', textTransform: 'capitalize' }}>{risk.asset_class}</span>
                        {conf > 0 && (
                          <span style={{ marginLeft: 'auto', fontSize: '0.65rem', padding: '0.1rem 0.4rem', borderRadius: '999px', background: confColor + '22', color: confColor, border: '1px solid ' + confColor + '44' }} title="AI confidence based on supporting headlines">
                            {confLabel} confidence
                          </span>
                        )}
                      </div>
                      <p style={{ fontSize: '0.82rem', color: '#94a3b8', lineHeight: 1.55, margin: '0 0 0.6rem' }}>{risk.implication}</p>
                      {sources.length > 0 && (
                        <div style={{ borderTop: '1px solid #1e293b', paddingTop: '0.5rem' }}>
                          <div style={{ fontSize: '0.62rem', color: '#475569', marginBottom: '0.3rem', textTransform: 'uppercase', letterSpacing: '0.08em' }}>📎 Sources cited</div>
                          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
                            {sources.map((s, si) => (
                              <div key={si} style={{ display: 'flex', alignItems: 'flex-start', gap: '0.35rem' }}>
                                <span style={{ color: '#475569', fontSize: '0.65rem', flexShrink: 0, marginTop: '0.1rem' }}>↳</span>
                                {s.url ? (
                                  <a href={s.url} target="_blank" rel="noreferrer" style={{ fontSize: '0.72rem', color: '#7c3aed', textDecoration: 'none', lineHeight: 1.4 }}>
                                    {s.title.length > 60 ? s.title.slice(0, 60) + '…' : s.title}
                                    <span style={{ color: '#475569', marginLeft: '0.3rem' }}>({s.source})</span>
                                  </a>
                                ) : (
                                  <span style={{ fontSize: '0.72rem', color: '#64748b', lineHeight: 1.4 }}>
                                    {s.title.length > 60 ? s.title.slice(0, 60) + '…' : s.title}
                                    <span style={{ color: '#475569', marginLeft: '0.3rem' }}>({s.source})</span>
                                  </span>
                                )}
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            )}
          </div>

        </div>
      </div>
    </div>
  )
}
