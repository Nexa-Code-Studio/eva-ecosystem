import assert from 'node:assert/strict'
import test from 'node:test'
import { PortalApiError } from '../../src/services/contracts/financeUtils.ts'
import {
  classifyFetchAbortError,
  InFlightRequestDeduplicator,
  isAbortException,
} from '../../src/services/remote/remoteRequestUtils.ts'

test('InFlightRequestDeduplicator shares concurrent identical calls and cleans up after completion', async () => {
  const deduper = new InFlightRequestDeduplicator()
  let executions = 0

  let release!: (value: string) => void
  const firstRun = deduper.run('/admin/users', async () => {
    executions += 1
    return new Promise<string>((resolve) => {
      release = resolve
    })
  })
  const secondRun = deduper.run('/admin/users', async () => {
    executions += 1
    return 'should-not-run'
  })

  assert.equal(deduper.size, 1)
  assert.equal(executions, 1)

  release('ok-result')
  const [res1, res2] = await Promise.all([firstRun, secondRun])
  assert.equal(res1, 'ok-result')
  assert.equal(res2, 'ok-result')
  assert.equal(deduper.size, 0)

  const thirdRun = await deduper.run('/admin/users', async () => {
    executions += 1
    return 'fresh-after-cleanup'
  })
  assert.equal(thirdRun, 'fresh-after-cleanup')
  assert.equal(executions, 2)
})

test('InFlightRequestDeduplicator cleans up rejected promises so retries can succeed', async () => {
  const deduper = new InFlightRequestDeduplicator()
  await assert.rejects(
    deduper.run('/admin/fail', async () => {
      throw new Error('boom')
    }),
    /boom/,
  )
  assert.equal(deduper.size, 0)

  const recovered = await deduper.run('/admin/fail', async () => 'recovered')
  assert.equal(recovered, 'recovered')
})

test('classifyFetchAbortError converts timeout AbortError to friendly 408 PortalApiError while preserving caller aborts', () => {
  const domAbort = new DOMException('The operation was aborted.', 'AbortError')
  assert.equal(isAbortException(domAbort), true)

  const timeoutErr = classifyFetchAbortError(domAbort, {
    timedOut: true,
    externalAborted: false,
    timeoutMs: 15_000,
  })
  assert.ok(timeoutErr instanceof PortalApiError)
  assert.equal(timeoutErr.status, 408)
  assert.equal(timeoutErr.code, 'REQUEST_TIMEOUT')
  assert.match(timeoutErr.message, /15 detik/)

  const callerAbort = classifyFetchAbortError(domAbort, {
    timedOut: false,
    externalAborted: true,
    timeoutMs: 15_000,
  })
  assert.equal(callerAbort, domAbort)
})
