import assert from 'node:assert/strict'
import test from 'node:test'
import { mapBackendDashboardTrendsToDomain } from '../../src/services/contracts/portalMappers.ts'

test('mapBackendDashboardTrendsToDomain maps WIB daily activity series accurately', () => {
  const mapped = mapBackendDashboardTrendsToDomain({
    days: 7,
    timezone: 'Asia/Jakarta',
    start_date: '2026-11-28',
    end_date: '2026-12-04',
    total_users: 25,
    series: [
      {
        date: '2026-12-03',
        label: '03 Des',
        new_users: 4,
        voice_sessions: 7,
        consultations: 2,
        verified_psychologists: 1,
      },
      {
        date: '2026-12-04',
        label: '04 Des',
        new_users: 6,
        voice_sessions: 9,
        consultations: 3,
        verified_psychologists: 0,
      },
    ],
  })

  assert.equal(mapped.length, 2)
  assert.deepEqual(mapped[0], {
    date: '2026-12-03',
    label: '03 Des',
    newUsers: 4,
    voiceSessions: 7,
    consultations: 2,
    verifiedPsychologists: 1,
  })
  assert.deepEqual(mapped[1], {
    date: '2026-12-04',
    label: '04 Des',
    newUsers: 6,
    voiceSessions: 9,
    consultations: 3,
    verifiedPsychologists: 0,
  })
})
