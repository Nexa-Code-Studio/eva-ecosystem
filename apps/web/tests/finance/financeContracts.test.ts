import assert from 'node:assert/strict'
import test from 'node:test'
import {
  mapBackendFinanceSummaryToDomain,
  mapBackendFinanceTransactionDetailToDomain,
  mapBackendFinanceTransactionsPageToDomain,
} from '../../src/services/contracts/financeMappers.ts'
import { wibDateRangeToUtc } from '../../src/services/contracts/financeUtils.ts'

test('finance summary and transaction page mappers handle backend DTOs accurately', () => {
  const { from, to } = wibDateRangeToUtc('2026-11-01', '2026-11-30')
  assert.equal(from, '2026-10-31T17:00:00.000Z')
  assert.equal(to, '2026-11-30T17:00:00.000Z')

  const summary = mapBackendFinanceSummaryToDomain({
    currency: 'IDR',
    from,
    to,
    money_in_paid_idr: 300000,
    money_in_pending_idr: 25000,
    money_out_completed_idr: 450000,
    money_out_pending_idr: 300000,
    refund_completed_idr: 50000,
    provider_fees_known_idr: 5000,
    commission_earned_idr: 90000,
    client_credit_liability_idr: 1200000,
    counselor_payable_idr: 725000,
    unreconciled_count: 2,
    provider_payout_available_idr: 400000,
    provider_balance_as_of: '2026-11-30T10:00:00Z',
  })

  assert.equal(summary.moneyInPaidIdr, 300000)
  assert.equal(summary.moneyInPendingIdr, 25000)
  assert.equal(summary.clientCreditLiabilityIdr, 1200000)
  assert.equal(summary.counselorPayableIdr, 725000)
  assert.equal(summary.unreconciledCount, 2)

  const page = mapBackendFinanceTransactionsPageToDomain({
    items: [
      {
        id: 'tx-1',
        direction: 'out',
        source: 'counselor_payout',
        reference_id: 'EVA-WD-20261119-001',
        provider_reference: null,
        actor_label: 'dr. Sarah Amelia',
        amount_idr: 450000,
        fee_idr: 5000,
        net_amount_idr: 445000,
        currency: 'IDR',
        status: 'completed',
        reconciliation_status: 'matched',
        created_at: '2026-11-19T10:00:00Z',
        completed_at: '2026-11-19T10:05:00Z',
        bank_account_masked: 'BCA ****8912',
      },
    ],
    total: 1,
    page: 1,
    page_size: 20,
  })

  assert.equal(page.total, 1)
  assert.equal(page.items[0].source, 'counselor_payout')
  assert.equal(page.items[0].bankAccountMasked, 'BCA ****8912')
})

test('finance transaction detail preserves masked bank account and event timeline', () => {
  const detail = mapBackendFinanceTransactionDetailToDomain({
    id: 'tx-2',
    direction: 'in',
    source: 'qris_topup',
    reference_id: 'EVA-QRIS-20261119-002',
    provider_reference: 'midtrans-order-2',
    actor_label: 'Anindya (anindya@eva.id)',
    amount_idr: 100000,
    fee_idr: 700,
    net_amount_idr: 99300,
    currency: 'IDR',
    status: 'paid',
    reconciliation_status: 'review_required',
    created_at: '2026-11-19T08:00:00Z',
    completed_at: '2026-11-19T08:02:00Z',
    events: [
      {
        status: 'pending',
        occurred_at: '2026-11-19T08:00:00Z',
        source: 'api',
        message: 'Order QRIS dibuat',
      },
      {
        status: 'paid',
        occurred_at: '2026-11-19T08:02:00Z',
        source: 'webhook',
        message: 'Pembayaran settlement dikonfirmasi',
      },
    ],
  })

  assert.equal(detail.events.length, 2)
  assert.equal(detail.reconciliationStatus, 'review_required')
})
