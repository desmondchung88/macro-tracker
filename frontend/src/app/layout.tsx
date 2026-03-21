import type { Metadata } from 'next'
import './globals.css'

export const metadata: Metadata = {
  title: 'MacroSight — Know what moves markets before they move.',
  description: 'AI-powered macro intelligence for asset managers. FinBERT sentiment, Bollinger Band trend detection, RAG-powered analysis.',
}

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  )
}
