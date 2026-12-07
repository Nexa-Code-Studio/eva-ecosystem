import assert from 'node:assert/strict'
import test from 'node:test'
import { maskDisplayName, maskEmail } from '../../src/utils/privacyMask.ts'

test('maskDisplayName masks each word keeping only the first character followed by ****', () => {
  assert.equal(maskDisplayName('Nadia Putri'), 'N**** P****')
  assert.equal(maskDisplayName('Bagas'), 'B****')
  assert.equal(maskDisplayName('  Raka   Adi   Pratama  '), 'R**** A**** P****')
  assert.equal(maskDisplayName(''), '-')
  assert.equal(maskDisplayName(null), '-')
})

test('maskEmail masks the local-part to first char + **** while preserving the domain', () => {
  assert.equal(maskEmail('nadia.putri@gmail.com'), 'n****@gmail.com')
  assert.equal(maskEmail('a@eva.id'), 'a****@eva.id')
  assert.equal(maskEmail(''), '-')
  assert.equal(maskEmail('invalid-email'), 'i****')
})
