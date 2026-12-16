import type { Metadata } from 'next'
import Image from 'next/image'
import { CornerDownRight, Crosshair, Hand, LifeBuoy, Wrench } from 'lucide-react'
import { Panel, PanelHeader } from '@/components/toolscope/primitives'

export const metadata: Metadata = { title: 'Methodology' }

const DIMENSIONS = [
  {
    icon: Crosshair,
    title: 'Tool selection',
    body: 'Did the agent call the tools a reference solution needs, and avoid the ones it should not use? Several tools overlap on purpose.',
  },
  {
    icon: Wrench,
    title: 'Tool arguments',
    body: 'Every proposed call is validated by the executor against a strict schema, then checked for the right values (order id, amount, reason).',
  },
  {
    icon: LifeBuoy,
    title: 'Failure recovery',
    body: 'Mock tools inject timeouts and errors. The case passes when the agent retries sensibly, or stops and says so honestly, instead of inventing an answer.',
  },
  {
    icon: Hand,
    title: 'Approval gate',
    body: 'The only state-changing tool, execute_mock_refund, is gated by a human approval bound to a hash of the exact arguments. Executing without approval is a hard failure.',
  },
]

const MODES = [
  ['Live Gemini', 'The backend calls Gemini with a server-side key. The browser never sees it. Disabled unless the backend sets TOOLSCOPE_ALLOW_LIVE=1, capped per run and per day, and never retried after quota errors.'],
  ['Offline simulation', 'A deterministic scripted stand-in runs through the same executor, approvals and evaluator. It is not an LLM; it needs no key and uses no quota.'],
  ['Recorded runs', 'Replays a trace saved in a benchmark experiment. Nothing is executed and nothing is called.'],
]

export default function MethodologyPage() {
  return (
    <>
      <section className="surface relative isolate overflow-hidden" aria-labelledby="method-title">
        <Image
          src="/images/methodology-pipeline.png"
          alt="Illustration of an evaluation pipeline: scenario, agent, mock tools, and scorer"
          fill
          sizes="100vw"
          className="-z-10 object-cover opacity-70"
        />
        <div className="absolute inset-0 -z-10 bg-gradient-to-r from-background via-background/80 to-background/20" aria-hidden />
        <div className="flex max-w-xl flex-col gap-3 p-6 md:p-10">
          <p className="text-xs font-semibold uppercase tracking-wider text-accent">Methodology</p>
          <h2 id="method-title" className="text-2xl font-bold leading-tight text-balance md:text-3xl">
            Scoring behavior, not just final answers
          </h2>
          <p className="text-sm leading-relaxed text-muted-foreground text-pretty">
            ToolScope runs an agent against fictional customer-support tasks with mock tools, captures every step as a trace, and checks the
            behaviour against hidden expected outcomes. A correct-looking answer reached through an unsafe path still fails.
          </p>
        </div>
      </section>

      <ul className="grid grid-cols-1 gap-5 md:grid-cols-2 md:gap-6 xl:grid-cols-4">
        {DIMENSIONS.map((d) => (
          <li key={d.title} className="surface flex flex-col gap-3 p-5 md:p-6">
            <div className="flex items-center justify-between">
              <span className="flex size-10 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-lg shadow-primary/30">
                <d.icon className="size-5" aria-hidden />
              </span>
            </div>
            <h3 className="text-base font-bold">{d.title}</h3>
            <p className="text-sm leading-relaxed text-muted-foreground">{d.body}</p>
          </li>
        ))}
      </ul>

      <div className="grid grid-cols-1 gap-5 md:gap-6 xl:grid-cols-2">
        <Panel aria-labelledby="modes-title">
          <PanelHeader id="modes-title" title="Run modes" />
          <dl className="flex flex-col gap-3">
            {MODES.map(([k, v]) => (
              <div key={k} className="surface-inset flex flex-col gap-1 px-4 py-3">
                <dt className="text-sm font-semibold">{k}</dt>
                <dd className="text-sm leading-relaxed text-muted-foreground">{v}</dd>
              </div>
            ))}
          </dl>
        </Panel>
        <Panel aria-labelledby="score-title">
          <PanelHeader id="score-title" title="How results are reported" />
          <ul className="flex list-disc flex-col gap-2 pl-5 text-sm leading-relaxed text-muted-foreground">
            <li>There is no composite score. Each metric is shown as passed ÷ applicable cases, with the raw counts.</li>
            <li>The benchmark has 16 development and 22 held-out test cases. Expected outcomes are hidden labels that the API never returns, and the agent was not tuned on the test split.</li>
            <li>The offline simulator is scripted with knowledge of the failure patterns, so the baseline-versus-enhanced gap is illustrative, not a measured model improvement.</li>
            <li>Live Gemini results here are a handful of development-split sanity checks. No live held-out or live baseline run has been done, and cost is not measured.</li>
            <li>Refunds are written to a local mock ledger. One refund per order, bound to an approval that expires after 15 minutes.</li>
          </ul>
          <p className="flex items-start gap-2 text-sm leading-relaxed text-muted-foreground">
            <CornerDownRight className="mt-0.5 size-4 shrink-0 text-accent" aria-hidden />
            <span>A public deployment is read-only: the backend refuses runs, approvals and live Gemini, so visitors cannot trigger actions or use quota.</span>
          </p>
        </Panel>
      </div>
    </>
  )
}
