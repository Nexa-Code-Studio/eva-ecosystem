import type { AdminModule, AdminSummaryCounts } from './adminPortalContext.ts'

export interface AdminNavItemSpec {
  id: AdminModule
  path: string
  label: string
  badge?: number
  badgeColor?: string
}

export interface AdminNavGroupSpec {
  id: 'overview' | 'clinical' | 'users_finance' | 'configuration'
  label: string
  items: AdminNavItemSpec[]
}

export function buildAdminNavGroups(counts: AdminSummaryCounts): AdminNavGroupSpec[] {
  const psyBadge = counts.pendingPsychologists + counts.needRevisionPsychologists
  const totalAttention = psyBadge + counts.crisisUsers

  return [
    {
      id: 'overview',
      label: 'Ringkasan',
      items: [
        {
          id: 'dashboard',
          path: '/admin/dashboard',
          label: 'Dashboard Utama',
          badge: totalAttention,
          badgeColor: 'bg-[#EEF0FF] text-primary',
        },
      ],
    },
    {
      id: 'clinical',
      label: 'Operasional Klinis',
      items: [
        {
          id: 'psychologists',
          path: '/admin/psychologists',
          label: 'Verifikasi Psikolog',
          badge: psyBadge,
          badgeColor: 'bg-[#FEF3C7] text-[#92400E]',
        },
        {
          id: 'certificates',
          path: '/admin/certificates',
          label: 'Sertifikat Psikolog',
          badge: counts.activeCertificatesCount,
          badgeColor: 'bg-[#EEF0FF] text-primary',
        },
        {
          id: 'monitoring',
          path: '/admin/monitoring',
          label: 'Monitoring Sesi',
          badge: counts.activeSessions,
          badgeColor: 'bg-[#DCFCE7] text-[#166534]',
        },
      ],
    },
    {
      id: 'users_finance',
      label: 'Pengguna & Finansial',
      items: [
        {
          id: 'users_coins',
          path: '/admin/users-coins',
          label: 'Pengguna & Koin',
          badge: counts.crisisUsers,
          badgeColor: 'bg-[#FEF3C7] text-[#92400E]',
        },
        {
          id: 'finance',
          path: '/admin/finance',
          label: 'Keuangan & Rekonsiliasi',
        },
      ],
    },
    {
      id: 'configuration',
      label: 'Konfigurasi',
      items: [
        {
          id: 'settings',
          path: '/admin/settings',
          label: 'Pengaturan Platform',
        },
        {
          id: 'content_config',
          path: '/admin/content-config',
          label: 'Konten & Platform',
        },
      ],
    },
  ]
}
