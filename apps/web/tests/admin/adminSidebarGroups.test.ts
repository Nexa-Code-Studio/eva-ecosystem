import assert from 'node:assert/strict'
import test from 'node:test'
import { buildAdminNavGroups } from '../../src/components/portal/admin/adminNavGroups.ts'

test('buildAdminNavGroups organizes all 8 admin modules into 4 logical sections with badges', () => {
  const groups = buildAdminNavGroups({
    pendingPsychologists: 2,
    verifiedPsychologists: 5,
    needRevisionPsychologists: 1,
    activeSessions: 4,
    extendedSessions: 1,
    crisisUsers: 3,
    totalGeneralUsers: 40,
    hotlineNumber: '119 EXT 8',
    activeCertificatesCount: 6,
  })

  assert.deepEqual(
    groups.map((g) => g.label),
    ['Ringkasan', 'Operasional Klinis', 'Pengguna & Finansial', 'Konfigurasi'],
  )

  assert.deepEqual(
    groups.flatMap((g) => g.items.map((i) => i.id)),
    [
      'dashboard',
      'psychologists',
      'certificates',
      'monitoring',
      'users_coins',
      'finance',
      'settings',
      'content_config',
    ],
  )

  const dashboardItem = groups[0].items[0]
  assert.equal(dashboardItem.badge, 6) // pending(2) + revision(1) + crisis(3)
  assert.equal(groups[1].items[0].badge, 3) // Verifikasi Psikolog
  assert.equal(groups[1].items[1].badge, 6) // Sertifikat Psikolog
  assert.equal(groups[1].items[2].badge, 4) // Monitoring Sesi
  assert.equal(groups[2].items[0].badge, 3) // Pengguna & Koin
})
