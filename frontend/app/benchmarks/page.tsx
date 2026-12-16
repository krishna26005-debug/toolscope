import type { Metadata } from 'next'
import { BenchmarkResults } from '@/components/benchmarks/benchmark-results'

export const metadata: Metadata = { title: 'Benchmark Results' }

export default function BenchmarksPage() {
  return <BenchmarkResults />
}
