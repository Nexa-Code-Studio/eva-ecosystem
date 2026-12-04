import {
  Award,
  ChevronDown,
  ClipboardList,
  Globe,
  Landmark,
  LayoutDashboard,
  Sliders,
  Smartphone,
  Stethoscope,
  type LucideIcon,
} from 'lucide-react'
import { useState } from 'react'
import { NavLink, useLocation } from 'react-router'
import { cn } from '@/lib/cn'
import { buildAdminNavGroups, type AdminNavGroupSpec } from './adminNavGroups'
import {
  getActiveAdminModule,
  type AdminModule,
  type AdminSummaryCounts,
} from './adminPortalContext'

export type { AdminModule, AdminSummaryCounts }

const ADMIN_NAV_ICONS: Record<AdminModule, LucideIcon> = {
  dashboard: LayoutDashboard,
  psychologists: Stethoscope,
  certificates: Award,
  monitoring: ClipboardList,
  settings: Sliders,
  users_coins: Smartphone,
  finance: Landmark,
  content_config: Globe,
}

interface GroupedNavSectionsProps {
  groups: AdminNavGroupSpec[]
  activeModule: AdminModule
  variant: 'mobile' | 'desktop'
  onSelect: (mod: AdminModule) => void
}

function GroupedNavSections({
  groups,
  activeModule,
  variant,
  onSelect,
}: GroupedNavSectionsProps) {
  const isMobile = variant === 'mobile'

  return (
    <div className={isMobile ? 'mt-1.5 space-y-2.5' : 'mt-3 space-y-3.5'}>
      {groups.map((group, groupIdx) => (
        <section
          key={group.id}
          aria-labelledby={`admin-nav-${variant}-${group.id}`}
          className={cn(groupIdx > 0 && 'border-t border-[#E2E8F0] pt-2.5')}
        >
          <p
            id={`admin-nav-${variant}-${group.id}`}
            className="px-2.5 pb-1 text-[10px] font-bold tracking-wider text-ink-muted uppercase"
          >
            {group.label}
          </p>
          <div className="space-y-1">
            {group.items.map((item) => {
              const Icon = ADMIN_NAV_ICONS[item.id]
              const isActive = item.id === activeModule
              return (
                <NavLink
                  key={item.id}
                  to={item.path}
                  onClick={() => onSelect(item.id)}
                  className={cn(
                    'flex w-full cursor-pointer items-center justify-between rounded-[8px] px-3 text-left text-xs font-semibold transition-colors',
                    isMobile ? 'py-2' : 'py-2.5',
                    isActive
                      ? isMobile
                        ? 'bg-primary text-white'
                        : 'bg-primary text-white shadow-2xs'
                      : 'text-ink-soft hover:bg-[#F8FAFC] hover:text-ink',
                  )}
                >
                  <span
                    className={cn(
                      'inline-flex items-center',
                      isMobile ? 'gap-2' : 'gap-2.5',
                    )}
                  >
                    <Icon className="size-4 shrink-0" aria-hidden="true" />
                    <span>{item.label}</span>
                  </span>
                  {item.badge !== undefined && item.badge > 0 && (
                    <span
                      className={cn(
                        'rounded-[5px] px-1.5 py-0.5 text-[10px] font-bold',
                        isActive ? 'bg-white text-primary' : item.badgeColor,
                      )}
                    >
                      {item.badge}
                    </span>
                  )}
                </NavLink>
              )
            })}
          </div>
        </section>
      ))}
    </div>
  )
}

export function AdminSidebar({
  activeModule: propActiveModule,
  counts,
  onSelectModule,
}: {
  activeModule?: AdminModule
  counts: AdminSummaryCounts
  onSelectModule?: (mod: AdminModule) => void
}) {
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false)
  const location = useLocation()
  const activeModule = propActiveModule ?? getActiveAdminModule(location.pathname)

  const navGroups = buildAdminNavGroups(counts)
  const flatItems = navGroups.flatMap((group) => group.items)
  const currentItem = flatItems.find((item) => item.id === activeModule) ?? flatItems[0]
  const CurrentIcon = ADMIN_NAV_ICONS[currentItem.id]

  return (
    <>
      <div className="relative w-full lg:hidden">
        <button
          type="button"
          aria-expanded={isMobileMenuOpen}
          aria-haspopup="true"
          onClick={() => setIsMobileMenuOpen((prev) => !prev)}
          className="flex h-11 w-full cursor-pointer items-center justify-between rounded-[12px] border border-[#CBD5E1] bg-white px-3.5 shadow-2xs transition-colors hover:border-primary/50"
        >
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="flex size-7 shrink-0 items-center justify-center rounded-[8px] bg-primary/10 text-primary">
              <CurrentIcon className="size-4" aria-hidden="true" />
            </span>
            <span className="truncate text-xs font-bold text-ink">{currentItem.label}</span>
            {currentItem.badge !== undefined && currentItem.badge > 0 && (
              <span
                className={cn(
                  'shrink-0 rounded-[5px] px-1.5 py-0.5 text-[10px] font-bold',
                  currentItem.badgeColor,
                )}
              >
                {currentItem.badge}
              </span>
            )}
          </div>
          <ChevronDown
            className={cn(
              'size-4 text-ink-muted transition-transform duration-200',
              isMobileMenuOpen && 'rotate-180',
            )}
            aria-hidden="true"
          />
        </button>

        {isMobileMenuOpen && (
          <div className="animate-in fade-in zoom-in-95 absolute top-12 left-0 z-40 max-h-[75vh] w-full overflow-y-auto rounded-[12px] border border-[#E2E8F0] bg-white p-2.5 shadow-xl duration-150">
            <p className="px-2.5 pt-0.5 text-[10px] font-bold tracking-wider text-ink-muted uppercase">
              Pilih Modul Admin
            </p>
            <GroupedNavSections
              groups={navGroups}
              activeModule={activeModule}
              variant="mobile"
              onSelect={(mod) => {
                onSelectModule?.(mod)
                setIsMobileMenuOpen(false)
              }}
            />
          </div>
        )}
      </div>

      <aside
        aria-label="Menu Ekosistem EVA"
        className="hidden w-64 shrink-0 rounded-[14px] border border-[#E2E8F0] bg-white p-3.5 lg:sticky lg:top-22 lg:block"
      >
        <p className="px-2.5 text-[11px] font-bold tracking-wider text-ink-muted uppercase">
          Menu Ekosistem EVA
        </p>
        <nav aria-label="Navigasi Admin">
          <GroupedNavSections
            groups={navGroups}
            activeModule={activeModule}
            variant="desktop"
            onSelect={(mod) => onSelectModule?.(mod)}
          />
        </nav>
      </aside>
    </>
  )
}
