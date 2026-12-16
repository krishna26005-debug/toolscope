import type { Metadata } from 'next'
import { FailureAnalysis } from '@/components/failures/failure-analysis'

export const metadata: Metadata = { title: 'Failure Analysis' }

export default function FailuresPage() {
  return <FailureAnalysis />
}
