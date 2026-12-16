import { ActivityChart } from '@/components/overview/activity-chart'
import { BenchmarkCard } from '@/components/overview/benchmark-card'
import { ComplianceGauge } from '@/components/overview/compliance-gauge'
import { FailureSummary } from '@/components/overview/failure-summary'
import { HeroCard } from '@/components/overview/hero-card'
import { KpiCards } from '@/components/overview/kpi-cards'
import { PendingApprovals } from '@/components/overview/pending-approvals'
import { RecentRuns } from '@/components/overview/recent-runs'
import { ToolUsageCard } from '@/components/overview/tool-usage-card'

export default function OverviewPage() {
  return (
    <>
      <KpiCards />
      <div className="grid grid-cols-1 gap-5 md:gap-6 xl:grid-cols-12">
        <div className="xl:col-span-5">
          <HeroCard />
        </div>
        <div className="md:grid md:grid-cols-2 md:gap-6 xl:col-span-7 flex flex-col gap-5">
          <ComplianceGauge />
          <BenchmarkCard />
        </div>
      </div>
      <div className="grid grid-cols-1 gap-5 md:gap-6 xl:grid-cols-12">
        <div className="xl:col-span-7">
          <ActivityChart />
        </div>
        <div className="xl:col-span-5">
          <ToolUsageCard />
        </div>
      </div>
      <div className="grid grid-cols-1 gap-5 md:gap-6 xl:grid-cols-12">
        <div className="xl:col-span-7">
          <RecentRuns />
        </div>
        <div className="xl:col-span-5">
          <PendingApprovals />
        </div>
      </div>
      <FailureSummary />
    </>
  )
}
