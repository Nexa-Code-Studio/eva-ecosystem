import assert from 'node:assert/strict'
import test from 'node:test'
import { mapBackendAdminUserToDomain } from '../../src/services/contracts/portalMappers.ts'

test('mapBackendAdminUserToDomain maps full backend activity, DASS, and crisis telemetry', () => {
  const mapped = mapBackendAdminUserToDomain({
    id: 'user-1',
    user_code: 'EVA-USR-1001',
    display_name: 'Nadia Putri',
    email: 'nadia@eva.id',
    coin_balance: 45,
    is_active: true,
    created_at: '2026-11-20T05:00:00Z',
    last_active_at: '2026-12-04T06:30:00Z',
    voice_sessions_count: 4,
    quest_streak_days: 5,
    total_voice_minutes_used: 18,
    last_dass_severity: 'Extremely Severe',
    crisis_protocol_triggered: true,
    account_status: 'flagged_crisis',
  })

  assert.equal(mapped.voiceSessionsCount, 4)
  assert.equal(mapped.questStreakDays, 5)
  assert.equal(mapped.totalVoiceMinutesUsed, 18)
  assert.equal(mapped.lastDassSeverity, 'Extreme')
  assert.equal(mapped.crisisProtocolTriggered, true)
  assert.equal(mapped.accountStatus, 'flagged_crisis')
  assert.match(mapped.lastActiveAt, /WIB$/)
})

test('mapBackendAdminUserToDomain falls back safely and respects suspended status', () => {
  const mapped = mapBackendAdminUserToDomain({
    id: 'user-2',
    user_code: 'EVA-USR-1002',
    display_name: 'Bagas',
    email: 'bagas@eva.id',
    coin_balance: 10,
    is_active: false,
    created_at: '2026-12-01T08:00:00Z',
  })

  assert.equal(mapped.voiceSessionsCount, 0)
  assert.equal(mapped.questStreakDays, 0)
  assert.equal(mapped.totalVoiceMinutesUsed, 0)
  assert.equal(mapped.lastDassSeverity, 'Normal')
  assert.equal(mapped.crisisProtocolTriggered, false)
  assert.equal(mapped.accountStatus, 'suspended')
  assert.match(mapped.lastActiveAt, /WIB$/)
})
