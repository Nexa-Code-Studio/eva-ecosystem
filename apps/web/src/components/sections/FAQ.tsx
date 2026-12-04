import { AlertCircle, ChevronDown, HelpCircle, RotateCcw, Sparkles } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Container, SectionHeading } from '@/components/ui'
import { cn } from '@/lib/cn'
import { fetchPublicFaqs, type FaqEntry } from '@/lib/portalStore'

export function FAQ() {
  const [faqs, setFaqs] = useState<FaqEntry[]>([])
  const [loading, setLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [openId, setOpenId] = useState<string | null>(null)
  const [userToggled, setUserToggled] = useState(false)

  const loadFaqs = useCallback(() => {
    let active = true
    void Promise.resolve()
      .then(() => {
        if (!active) return null
        setLoading(true)
        setErrorMsg(null)
        return fetchPublicFaqs()
      })
      .then((res) => {
        if (!active || !res) return
        setFaqs(res.items)
        setOpenId((prev) => prev ?? res.items[0]?.id ?? null)
      })
      .catch((err: unknown) => {
        if (!active) return
        setErrorMsg(err instanceof Error ? err.message : 'Gagal memuat daftar FAQ dari server.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    return loadFaqs()
  }, [loadFaqs])

  const activeOpenId = useMemo(() => {
    if (userToggled) {
      return openId && faqs.some((item) => item.id === openId) ? openId : null
    }
    return openId && faqs.some((item) => item.id === openId) ? openId : (faqs[0]?.id ?? null)
  }, [faqs, openId, userToggled])

  const toggle = (id: string) => {
    setUserToggled(true)
    setOpenId((prev) => (prev === id ? null : id))
  }

  return (
    <section
      id="faq"
      aria-labelledby="faq-title"
      className="relative isolate flex min-h-[100dvh] w-full flex-col justify-center overflow-hidden bg-canvas py-16 sm:py-20 lg:py-24 border-t border-border-subtle/50"
    >
      <Container className="flex flex-col justify-center my-auto">
        <SectionHeading
          id="faq-title"
          title={
            <>
              Pertanyaan yang sering <span className="text-primary">ditanyakan</span>
            </>
          }
          description="Transparansi penuh tentang cara EVA menjaga privasimu, batas klinis, hingga akses gratis selama masa beta."
        />

        <div className="mx-auto mt-14 max-w-3xl space-y-4">
          {loading ? (
            <div className="space-y-3" role="status" aria-live="polite">
              {[1, 2, 3].map((n) => (
                <div
                  key={n}
                  className="h-20 animate-pulse rounded-[22px] border border-border-subtle/60 bg-white/70"
                />
              ))}
            </div>
          ) : errorMsg ? (
            <div className="rounded-[22px] border border-[#FECACA] bg-[#FEF2F2] px-6 py-8 text-center text-body-md text-[#991B1B] shadow-subtle">
              <AlertCircle className="mx-auto mb-2 size-6" aria-hidden="true" />
              <p className="font-semibold">{errorMsg}</p>
              <button
                type="button"
                onClick={loadFaqs}
                className="mt-4 inline-flex cursor-pointer items-center gap-1.5 rounded-[10px] border border-[#FCA5A5] bg-white px-4 py-2 text-xs font-semibold text-[#991B1B] hover:bg-[#FEF2F2]"
              >
                <RotateCcw className="size-3.5" aria-hidden="true" />
                <span>Muat Ulang FAQ</span>
              </button>
            </div>
          ) : faqs.length === 0 ? (
            <div className="rounded-[20px] border border-border-subtle/80 bg-white/80 px-6 py-8 text-center text-body-md text-ink-muted shadow-subtle">
              Belum ada pertanyaan FAQ yang dipublikasikan saat ini.
            </div>
          ) : (
            faqs.map((item) => {
              const isOpen = activeOpenId === item.id
              const panelId = `faq-panel-${item.id}`
              const triggerId = `faq-trigger-${item.id}`

              return (
                <div
                  key={item.id}
                  className={cn(
                    'reveal overflow-hidden rounded-[22px] border-[1.2px] transition-[border-color,background-color,box-shadow] duration-300 ease-luna',
                    isOpen
                      ? 'border-primary/30 bg-white shadow-nav'
                      : 'border-border-subtle/80 bg-white/80 shadow-subtle hover:border-primary/20 hover:bg-white',
                  )}
                >
                  <h3>
                    <button
                      id={triggerId}
                      type="button"
                      aria-expanded={isOpen}
                      aria-controls={panelId}
                      data-cursor={isOpen ? 'TUTUP' : 'BUKA'}
                      onClick={() => toggle(item.id)}
                      className="flex w-full items-center justify-between gap-4 p-5 text-left sm:p-6"
                    >
                      <div className="flex flex-col gap-1">
                        <span className="text-[10px] font-extrabold tracking-widest text-primary uppercase">
                          {item.category}
                        </span>
                        <span className="text-title-md sm:text-[17px] font-bold text-ink">
                          {item.question}
                        </span>
                      </div>
                      <span
                        aria-hidden="true"
                        className={cn(
                          'flex size-9 shrink-0 items-center justify-center rounded-full transition-colors duration-300',
                          isOpen
                            ? 'bg-primary text-white shadow-btn'
                            : 'bg-primary-container/60 text-primary',
                        )}
                      >
                        <ChevronDown
                          className={cn(
                            'size-4 transition-transform duration-300 ease-luna',
                            isOpen && 'rotate-180',
                          )}
                        />
                      </span>
                    </button>
                  </h3>

                  <div
                    id={panelId}
                    role="region"
                    aria-labelledby={triggerId}
                    className={cn(
                      'grid transition-[grid-template-rows,opacity] duration-300 ease-luna',
                      isOpen ? 'grid-rows-[1fr] opacity-100' : 'grid-rows-[0fr] opacity-0',
                    )}
                  >
                    <div className="overflow-hidden">
                      <p className="border-t border-border-subtle/60 px-5 pt-4 pb-6 text-body-md leading-relaxed text-ink-soft sm:px-6">
                        {item.answer}
                      </p>
                    </div>
                  </div>
                </div>
              )
            })
          )}
        </div>

        {/* Calming micro-prompt below FAQ */}
        <div className="mx-auto mt-10 flex max-w-3xl flex-col items-center justify-between gap-4 rounded-[20px] border border-primary/15 bg-primary-container/40 px-6 py-4 sm:flex-row">
          <div className="flex items-center gap-3 text-center sm:text-left">
            <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-white text-primary shadow-subtle">
              <HelpCircle className="size-4" />
            </span>
            <p className="text-body-md font-medium text-ink">
              Sedang merasa cemas saat membaca halaman ini? Ambil jeda napas terpandu dulu.
            </p>
          </div>
          <button
            type="button"
            data-cursor="TENANG"
            onClick={() => window.dispatchEvent(new CustomEvent('eva:open-breathing'))}
            className="inline-flex shrink-0 items-center gap-2 rounded-pill bg-white px-4 py-2.5 text-caption !tracking-normal font-bold text-primary shadow-subtle transition-all hover:-translate-y-0.5 hover:shadow-nav"
          >
            <Sparkles className="size-3.5" /> Coba Tarik Napas 30d
          </button>
        </div>
      </Container>
    </section>
  )
}
