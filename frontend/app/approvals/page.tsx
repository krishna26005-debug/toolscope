import type { Metadata } from 'next'
import { ApprovalQueue } from '@/components/approvals/approval-queue'

export const metadata: Metadata = { title: 'Approval Queue' }

export default async function ApprovalsPage({ searchParams }: { searchParams: Promise<{ id?: string }> }) {
  const { id } = await searchParams
  return <ApprovalQueue initialId={id} />
}
