import {
  BookOpen,
  ChartColumnBig,
  LayoutDashboard,
  Play,
  ScrollText,
  ShieldCheck,
  TriangleAlert,
  type LucideIcon,
} from 'lucide-react'

export interface NavItem {
  href: string
  label: string
  icon: LucideIcon
  description: string
}

export const NAV_SECTIONS: { title: string; items: NavItem[] }[] = [
  {
    title: 'Evaluate',
    items: [
      { href: '/', label: 'Overview', icon: LayoutDashboard, description: 'Health of your agent evaluations at a glance' },
      { href: '/scenarios', label: 'Scenario Runner', icon: Play, description: 'Pick a scenario and run an agent against it' },
      { href: '/traces', label: 'Trace Explorer', icon: ScrollText, description: 'Step through every reasoning and tool event' },
      { href: '/approvals', label: 'Approval Queue', icon: ShieldCheck, description: 'Review sensitive mock actions before they run' },
    ],
  },
  {
    title: 'Analyze',
    items: [
      { href: '/benchmarks', label: 'Benchmark Results', icon: ChartColumnBig, description: 'Compare agent configurations across metrics' },
      { href: '/failures', label: 'Failure Analysis', icon: TriangleAlert, description: 'Where and why agents go wrong' },
      { href: '/methodology', label: 'Methodology', icon: BookOpen, description: 'How ToolScope scores agent behavior' },
    ],
  },
]

export const ALL_NAV_ITEMS = NAV_SECTIONS.flatMap((s) => s.items)
