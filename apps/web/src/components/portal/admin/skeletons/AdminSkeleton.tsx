import { cn } from '@/lib/cn'

export function SkeletonBlock({ className }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn('animate-pulse rounded-[8px] bg-slate-200/80', className)}
    />
  )
}

export function KpiGridSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div
      role="status"
      aria-busy="true"
      aria-label="Memuat ringkasan metrik"
      className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 xl:grid-cols-4"
    >
      {Array.from({ length: count }).map((_, idx) => (
        <div
          key={idx}
          className="rounded-[12px] border border-[#E2E8F0] bg-white p-4 shadow-2xs"
        >
          <div className="flex items-start justify-between gap-2">
            <SkeletonBlock className="h-3.5 w-28" />
            <SkeletonBlock className="size-8 rounded-[8px]" />
          </div>
          <SkeletonBlock className="mt-3 h-7 w-24" />
          <SkeletonBlock className="mt-2 h-3 w-36" />
        </div>
      ))}
      <span className="sr-only">Memuat data...</span>
    </div>
  )
}

export function TableSectionSkeleton({
  columns = 5,
  rows = 5,
  showToolbar = false,
}: {
  columns?: number
  rows?: number
  showToolbar?: boolean
}) {
  return (
    <div
      role="status"
      aria-busy="true"
      aria-label="Memuat tabel data"
      className="overflow-hidden rounded-[12px] border border-[#E2E8F0] bg-white shadow-2xs"
    >
      {showToolbar && (
        <div className="flex flex-col gap-3 border-b border-[#E2E8F0] p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1.5">
            <SkeletonBlock className="h-4 w-44" />
            <SkeletonBlock className="h-3 w-64" />
          </div>
          <SkeletonBlock className="h-9 w-full sm:w-64" />
        </div>
      )}

      {/* Mobile card skeleton (< md) */}
      <div className="divide-y divide-[#E2E8F0] md:hidden">
        {Array.from({ length: Math.min(rows, 4) }).map((_, rIdx) => (
          <div key={rIdx} className="space-y-2.5 p-4">
            <div className="flex items-start justify-between gap-2">
              <div className="space-y-1.5">
                <SkeletonBlock className="h-4 w-40" />
                <SkeletonBlock className="h-3 w-28" />
              </div>
              <SkeletonBlock className="h-5 w-16 rounded-[6px]" />
            </div>
            <div className="flex items-center justify-between gap-2 pt-1">
              <SkeletonBlock className="h-6 w-24" />
              <SkeletonBlock className="h-8 w-24" />
            </div>
          </div>
        ))}
      </div>

      {/* Desktop table skeleton (>= md) */}
      <div className="hidden overflow-x-auto md:block">
        <table className="w-full border-collapse text-left">
          <thead>
            <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC]">
              {Array.from({ length: columns }).map((_, cIdx) => (
                <th key={cIdx} className="px-4 py-3">
                  <SkeletonBlock className="h-3 w-20" />
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {Array.from({ length: rows }).map((_, rIdx) => (
              <tr key={rIdx}>
                {Array.from({ length: columns }).map((__, cIdx) => (
                  <td key={cIdx} className="px-4 py-3.5">
                    <SkeletonBlock
                      className={cn(
                        'h-4',
                        cIdx === 0
                          ? 'w-36'
                          : cIdx === columns - 1
                            ? 'ml-auto w-20'
                            : 'w-24',
                      )}
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <span className="sr-only">Memuat data...</span>
    </div>
  )
}

export function AdminDashboardSkeleton() {
  return (
    <div
      role="status"
      aria-busy="true"
      aria-label="Memuat dashboard admin"
      className="space-y-6"
    >
      {/* Layer 1: Header banner skeleton */}
      <div className="flex flex-col justify-between gap-3 rounded-[14px] border border-[#E2E8F0] bg-white p-5 sm:flex-row sm:items-center">
        <div className="space-y-2">
          <SkeletonBlock className="h-6 w-56" />
          <SkeletonBlock className="h-3.5 w-72" />
        </div>
        <SkeletonBlock className="h-9 w-40" />
      </div>

      {/* Layer 2: 4 KPI cards */}
      <KpiGridSkeleton count={4} />

      {/* Layer 3: Analytics grid */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="rounded-[12px] border border-[#E2E8F0] bg-white p-5 lg:col-span-8">
          <div className="flex items-center justify-between gap-3">
            <div className="space-y-1.5">
              <SkeletonBlock className="h-4 w-44" />
              <SkeletonBlock className="h-3 w-64" />
            </div>
            <SkeletonBlock className="h-8 w-28" />
          </div>
          <SkeletonBlock className="mt-5 h-56 w-full rounded-[10px]" />
        </div>

        <div className="rounded-[12px] border border-[#E2E8F0] bg-white p-5 lg:col-span-4">
          <SkeletonBlock className="h-4 w-36" />
          <SkeletonBlock className="mt-1.5 h-3 w-48" />
          <div className="mt-5 space-y-3">
            {Array.from({ length: 5 }).map((_, idx) => (
              <div key={idx} className="space-y-1.5">
                <div className="flex justify-between">
                  <SkeletonBlock className="h-3 w-20" />
                  <SkeletonBlock className="h-3 w-12" />
                </div>
                <SkeletonBlock className="h-2.5 w-full rounded-full" />
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-[12px] border border-[#E2E8F0] bg-white p-5 lg:col-span-8">
          <SkeletonBlock className="h-4 w-40" />
          <div className="mt-4 space-y-3">
            {Array.from({ length: 4 }).map((_, idx) => (
              <div
                key={idx}
                className="flex items-center justify-between gap-3 rounded-[10px] border border-[#E2E8F0] p-3"
              >
                <div className="space-y-1.5">
                  <SkeletonBlock className="h-4 w-44" />
                  <SkeletonBlock className="h-3 w-56" />
                </div>
                <SkeletonBlock className="h-7 w-24" />
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-[12px] border border-[#E2E8F0] bg-white p-5 lg:col-span-4">
          <SkeletonBlock className="h-4 w-40" />
          <div className="mt-6 flex flex-col items-center gap-4">
            <SkeletonBlock className="size-36 rounded-full" />
            <div className="w-full space-y-2">
              <SkeletonBlock className="h-3.5 w-full" />
              <SkeletonBlock className="h-3.5 w-5/6" />
            </div>
          </div>
        </div>
      </div>
      <span className="sr-only">Memuat dashboard admin...</span>
    </div>
  )
}

export function FormSplitSkeleton() {
  return (
    <div
      role="status"
      aria-busy="true"
      aria-label="Memuat formulir dan daftar konfigurasi"
      className="mt-5 grid grid-cols-1 gap-6 lg:grid-cols-12"
    >
      <div className="space-y-4 rounded-[12px] border border-[#E2E8F0] bg-white p-5 lg:col-span-5">
        <SkeletonBlock className="h-4 w-44" />
        <SkeletonBlock className="h-3 w-64" />
        <div className="space-y-3 pt-2">
          {Array.from({ length: 4 }).map((_, idx) => (
            <div key={idx} className="space-y-1.5">
              <SkeletonBlock className="h-3 w-28" />
              <SkeletonBlock className="h-10 w-full" />
            </div>
          ))}
        </div>
        <SkeletonBlock className="h-10 w-full" />
      </div>

      <div className="space-y-3 rounded-[12px] border border-[#E2E8F0] bg-white p-5 lg:col-span-7">
        <SkeletonBlock className="h-4 w-48" />
        <SkeletonBlock className="h-3 w-56" />
        <div className="divide-y divide-[#E2E8F0] pt-2">
          {Array.from({ length: 4 }).map((_, idx) => (
            <div key={idx} className="flex items-center justify-between gap-3 py-3.5">
              <div className="space-y-1.5">
                <SkeletonBlock className="h-4 w-44" />
                <SkeletonBlock className="h-3 w-64" />
              </div>
              <SkeletonBlock className="h-8 w-20" />
            </div>
          ))}
        </div>
      </div>
      <span className="sr-only">Memuat data konfigurasi...</span>
    </div>
  )
}

export function ModalListSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div
      role="status"
      aria-busy="true"
      aria-label="Memuat rincian data"
      className="divide-y divide-[#E2E8F0] rounded-[10px] border border-[#E2E8F0] bg-white"
    >
      {Array.from({ length: rows }).map((_, idx) => (
        <div key={idx} className="flex items-center justify-between gap-3 px-4 py-3.5">
          <div className="min-w-0 flex-1 space-y-1.5">
            <SkeletonBlock className="h-4 w-48" />
            <SkeletonBlock className="h-3 w-32" />
          </div>
          <div className="flex items-center gap-2">
            <SkeletonBlock className="h-5 w-16 rounded-[6px]" />
            <SkeletonBlock className="h-4 w-20" />
          </div>
        </div>
      ))}
      <span className="sr-only">Memuat rincian data...</span>
    </div>
  )
}
