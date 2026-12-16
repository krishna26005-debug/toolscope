'use client'

import Image from 'next/image'
import Link from 'next/link'
import { ArrowRight } from 'lucide-react'
import { useExperiments } from '@/lib/toolscope/hooks'
import { recordedId } from '@/lib/toolscope/api'

/** Replace /public/images/hero-agent-core.png to swap the hero visual. */
export const HERO_IMAGE_SRC = '/images/hero-agent-core.png'

export function HeroCard() {
  const { data } = useExperiments()
  const exp = data?.find((e) => e.agent === 'enhanced' && e.split === 'dev' && e.engine === 'offline_sim')
  const href = exp ? `/traces?run=${encodeURIComponent(recordedId(exp.experiment_id, 'D11'))}` : '/traces'
  return (
    <section className="surface relative isolate flex min-h-72 flex-col justify-between overflow-hidden p-6 md:p-7" aria-labelledby="hero-title">
      <Image
        src={HERO_IMAGE_SRC}
        alt="Glowing network of connected nodes representing an AI agent and its tools"
        fill
        priority
        sizes="(min-width: 1280px) 40vw, 100vw"
        className="-z-10 object-cover object-[70%_center]"
      />
      <div className="absolute inset-0 -z-10 bg-gradient-to-r from-background/95 via-background/60 to-transparent" aria-hidden />

      <div className="flex max-w-xs flex-col gap-2">
        <p className="text-sm text-muted-foreground">Fictional customer-support environment</p>
        <h2 id="hero-title" className="text-2xl font-bold leading-tight text-balance md:text-3xl">
          Is your agent using its tools right?
        </h2>
        <p className="text-sm leading-relaxed text-muted-foreground text-pretty">
          Trace every tool choice, argument, retry, and approval gate — then score it.
        </p>
      </div>

      <Link
        href={href}
        className="group mt-6 inline-flex w-fit items-center gap-2 rounded-xl bg-foreground/10 px-4 py-2.5 text-sm font-semibold backdrop-blur transition-colors hover:bg-primary"
      >
        Open a recorded refund trace
        <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" aria-hidden />
      </Link>
    </section>
  )
}
