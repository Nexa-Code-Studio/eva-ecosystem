import { useEffect, useMemo, useRef, useState } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router'
import { ShieldCheck } from 'lucide-react'
import { AdminContentConfigModule } from '@/components/portal/admin/AdminContentConfigModule'
import { AdminCertificatesModule } from '@/components/portal/admin/certificates/AdminCertificatesModule'
import { AdminDashboardOverview } from '@/components/portal/admin/AdminDashboardOverview'
import { AdminPlatformSettingsModule } from '@/components/portal/admin/AdminPlatformSettingsModule'
import { AdminPsychologistsModule } from '@/components/portal/admin/AdminPsychologistsModule'
import { AdminSessionMonitoringModule } from '@/components/portal/admin/AdminSessionMonitoringModule'
import {
  AdminSidebar,
  type AdminModule,
  type AdminSummaryCounts,
} from '@/components/portal/admin/AdminSidebarAndKpi'
import { AdminUsersCoinsModule } from '@/components/portal/admin/AdminUsersCoinsModule'
import { AdminFinanceModule } from '@/components/portal/admin/finance/AdminFinanceModule'
import {
  useAdminOutletContext,
  type AdminOutletContext,
} from '@/components/portal/admin/adminPortalContext'
import {
  PortalFeedbackBanner,
  PortalTopbar,
} from '@/components/portal/PortalTopbar'
import {
  buildLoginRedirectTarget,
  clearSessionExpiredNotice,
  fetchAdminPsychologists,
  fetchAdminUsers,
  fetchConsultationSessions,
  fetchCrisisConfig,
  fetchDashboardTrends,
  fetchIssuedCertificates,
  getJwtExpirationMs,
  getPortalSession,
  hasSessionExpiredNotice,
  hasValidAdminSession,
  markSessionExpiredNotice,
  setPortalSession,
  usePortalDb,
} from '@/lib/portalStore'

export type { AdminOutletContext }

export function AdminDashboardPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const { db, session } = usePortalDb()
  const manualLogoutRef = useRef(false)
  const syncedTokenRef = useRef<string | null>(null)
  const [feedbackBanner, setFeedbackBanner] = useState<string | null>(null)
  const [isDashboardLoading, setIsDashboardLoading] = useState(
    () => db.psychologists.length === 0 && db.consultationSessions.length === 0,
  )

  useEffect(() => {
    document.title = 'Panel Admin EVA : Manajemen Portal'
    window.scrollTo({ top: 0, behavior: 'instant' as ScrollBehavior })
  }, [])

  const isSessionValid = hasValidAdminSession(session)
  const sessionToken = session?.accessToken

  useEffect(() => {
    if (!isSessionValid) {
      syncedTokenRef.current = null
      if (session) {
        markSessionExpiredNotice()
        setPortalSession(null)
      }
      const isExpired = !manualLogoutRef.current && hasSessionExpiredNotice()
      const target = manualLogoutRef.current
        ? '/login'
        : buildLoginRedirectTarget(
            location.pathname,
            location.search,
            isExpired ? 'session_expired' : undefined,
          )
      navigate(target, { replace: true })
    }
  }, [isSessionValid, location.pathname, location.search, navigate, session])

  useEffect(() => {
    if (!isSessionValid || !sessionToken) return
    if (syncedTokenRef.current === sessionToken) {
      setIsDashboardLoading(false)
      return
    }

    let active = true
    Promise.all([
      fetchAdminPsychologists(),
      fetchAdminUsers(),
      fetchConsultationSessions(),
      fetchDashboardTrends(60),
      fetchCrisisConfig(),
      fetchIssuedCertificates(),
    ])
      .then(() => {
        syncedTokenRef.current = sessionToken
      })
      .catch((err) => {
        if (active) {
          setFeedbackBanner(
            err instanceof Error
              ? err.message
              : 'Gagal menyinkronkan data awal dashboard dari server.',
          )
        }
      })
      .finally(() => {
        if (active) setIsDashboardLoading(false)
      })
    return () => {
      active = false
    }
  }, [isSessionValid, sessionToken])

  useEffect(() => {
    if (!isSessionValid || !sessionToken) return

    const expireSession = () => {
      if (!hasValidAdminSession(getPortalSession())) {
        markSessionExpiredNotice()
        setPortalSession(null)
      }
    }

    const expMs = getJwtExpirationMs(sessionToken)
    let timeoutId: number | undefined
    if (expMs !== null) {
      const delayMs = Math.max(0, expMs - Date.now() - 5000)
      if (delayMs <= 2_147_483_647) {
        timeoutId = window.setTimeout(expireSession, delayMs)
      }
    }

    const handleVisibilityOrFocus = () => {
      if (document.visibilityState === 'visible' || document.hasFocus()) {
        expireSession()
      }
    }

    window.addEventListener('focus', handleVisibilityOrFocus)
    document.addEventListener('visibilitychange', handleVisibilityOrFocus)
    return () => {
      if (timeoutId !== undefined) window.clearTimeout(timeoutId)
      window.removeEventListener('focus', handleVisibilityOrFocus)
      document.removeEventListener('visibilitychange', handleVisibilityOrFocus)
    }
  }, [isSessionValid, sessionToken])

  const counts = useMemo<AdminSummaryCounts>(() => {
    const pendingPsychologists = db.psychologists.filter(
      (p) => p.verificationStatus === 'pending',
    ).length
    const needRevisionPsychologists = 0
    const verifiedPsychologists = db.psychologists.filter(
      (p) => p.verificationStatus === 'verified',
    ).length
    const activeSessions = db.consultationSessions.filter(
      (s) => s.status === 'in_progress' || s.status === 'extended' || s.status === 'waiting',
    ).length
    const extendedSessions = db.consultationSessions.filter(
      (s) => s.isExtended || s.durationMinutes === 60,
    ).length
    const crisisUsers = db.generalUsers.filter(
      (u) => u.crisisProtocolTriggered || u.accountStatus === 'flagged_crisis',
    ).length

    return {
      pendingPsychologists,
      verifiedPsychologists,
      needRevisionPsychologists,
      activeSessions,
      extendedSessions,
      crisisUsers,
      totalGeneralUsers: db.generalUsers.length,
      hotlineNumber: db.crisisConfig.hotlineNumber,
      activeCertificatesCount: db.issuedCertificates.filter((c) => c.status === 'active').length,
    }
  }, [db])

  const handleLogout = () => {
    manualLogoutRef.current = true
    clearSessionExpiredNotice()
    setPortalSession(null)
    navigate('/login', { replace: true })
  }

  if (!isSessionValid) {
    return null
  }

  const handleSelectModule = (mod: AdminModule) => {
    const pathMap: Record<AdminModule, string> = {
      dashboard: '/admin/dashboard',
      psychologists: '/admin/psychologists',
      certificates: '/admin/certificates',
      monitoring: '/admin/monitoring',
      settings: '/admin/settings',
      users_coins: '/admin/users-coins',
      finance: '/admin/finance',
      content_config: '/admin/content-config',
    }
    navigate(pathMap[mod])
  }

  return (
    <div className="min-h-dvh bg-[#F8FAFC] text-ink">
      <PortalTopbar
        maxWidthClass="max-w-none"
        badgeLabel={
          <>
            <ShieldCheck className="size-3.5 text-primary" />
            <span className="hidden sm:inline">Panel Admin EVA</span>
          </>
        }
        title="Admin EVA"
        subtitle={session?.email ?? 'admin@eva.id'}
        onLogout={handleLogout}
      />

      <div className="flex w-full flex-col gap-6 px-4 py-6 sm:px-6 lg:flex-row lg:items-start lg:px-8">
        <AdminSidebar counts={counts} onSelectModule={handleSelectModule} />

        <main className="min-w-0 flex-1">
          {feedbackBanner && (
            <div className="mb-5 [&>div]:mt-0">
              <PortalFeedbackBanner
                message={feedbackBanner}
                onClose={() => setFeedbackBanner(null)}
              />
            </div>
          )}

          <Outlet
            context={{
              db,
              session,
              counts,
              isDashboardLoading,
              onFeedback: setFeedbackBanner,
              onSelectModule: handleSelectModule,
            } satisfies AdminOutletContext}
          />
        </main>
      </div>
    </div>
  )
}

export function AdminDashboardRoute() {
  const { db, isDashboardLoading, onSelectModule } = useAdminOutletContext()
  return (
    <AdminDashboardOverview
      db={db}
      isLoading={isDashboardLoading}
      onSelectModule={onSelectModule}
    />
  )
}

export function AdminPsychologistsRoute() {
  const { db, onFeedback } = useAdminOutletContext()
  return <AdminPsychologistsModule psychologists={db.psychologists} onFeedback={onFeedback} />
}

export function AdminCertificatesRoute() {
  const { db, onFeedback } = useAdminOutletContext()
  return <AdminCertificatesModule db={db} onFeedback={onFeedback} />
}

export function AdminMonitoringRoute() {
  const { db } = useAdminOutletContext()
  return <AdminSessionMonitoringModule sessions={db.consultationSessions} />
}

export function AdminSettingsRoute() {
  const { db, onFeedback } = useAdminOutletContext()
  return <AdminPlatformSettingsModule db={db} onFeedback={onFeedback} />
}

export function AdminUsersCoinsRoute() {
  const { db, onFeedback } = useAdminOutletContext()
  return <AdminUsersCoinsModule db={db} onFeedback={onFeedback} />
}

export function AdminFinanceRoute() {
  return <AdminFinanceModule />
}

export function AdminContentConfigRoute() {
  const { db, onFeedback } = useAdminOutletContext()
  return <AdminContentConfigModule db={db} onFeedback={onFeedback} />
}
