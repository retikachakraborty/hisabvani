import assert from 'node:assert/strict'
import { test } from 'node:test'
import { initialResourceState, resourceReducer, runResourceRequest } from './resourceState.mjs'

test('resource starts loading without treating missing data as empty', () => {
  assert.equal(initialResourceState.loading, true)
  assert.equal(initialResourceState.data, undefined)
  assert.equal(initialResourceState.error, '')
})

test('disabled resources stay idle until enabled', () => {
  const idle = resourceReducer(initialResourceState, { type: 'idle', requestId: 1 })
  assert.equal(idle.loading, false)
  assert.equal(idle.data, undefined)
})

test('successful resource data is stored and loading ends', async () => {
  let state = initialResourceState
  await runResourceRequest({
    requestId: 1,
    loader: async () => [{ id: 1 }],
    dispatch: action => { state = resourceReducer(state, action) },
    isCurrent: () => true,
  })
  assert.deepEqual(state.data, [{ id: 1 }])
  assert.equal(state.loading, false)
  assert.equal(state.error, '')
})

test('a successful empty API response is distinct from data not loaded yet', async () => {
  let state = initialResourceState
  await runResourceRequest({
    requestId: 1,
    loader: async () => [],
    dispatch: action => { state = resourceReducer(state, action) },
    isCurrent: () => true,
  })
  assert.deepEqual(state.data, [])
  assert.equal(state.loading, false)
})

test('API errors are visible and a retry can succeed', async () => {
  let state = initialResourceState
  const dispatch = action => { state = resourceReducer(state, action) }
  await runResourceRequest({ requestId: 1, loader: async () => { throw new Error('API unavailable') }, dispatch, isCurrent: () => true })
  assert.equal(state.error, 'API unavailable')
  assert.equal(state.loading, false)

  const retryStarted = []
  await runResourceRequest({
    requestId: 2,
    loader: async () => [{ id: 2 }],
    dispatch: action => { retryStarted.push(action); dispatch(action) },
    isCurrent: () => true,
  })
  assert.equal(retryStarted[0].type, 'start')
  assert.equal(state.loading, false)
  assert.deepEqual(state.data, [{ id: 2 }])
  assert.equal(state.error, '')
})

test('stale responses cannot overwrite a newer request', async () => {
  let state = initialResourceState
  let currentRequest = 1
  let resolveOld
  const oldRequest = runResourceRequest({
    requestId: 1,
    loader: () => new Promise(resolve => { resolveOld = resolve }),
    dispatch: action => { state = resourceReducer(state, action) },
    isCurrent: () => currentRequest === 1,
  })
  currentRequest = 2
  await runResourceRequest({
    requestId: 2,
    loader: async () => ['new'],
    dispatch: action => { state = resourceReducer(state, action) },
    isCurrent: () => currentRequest === 2,
  })
  resolveOld(['old'])
  await oldRequest
  assert.deepEqual(state.data, ['new'])
})

test('refreshes can retain confirmed data while showing a loading state', () => {
  const loaded = resourceReducer(initialResourceState, { type: 'start', requestId: 1 })
  const withData = resourceReducer(loaded, { type: 'success', requestId: 1, data: ['current'] })
  const refreshing = resourceReducer(withData, { type: 'start', requestId: 2, keepData: true })
  assert.equal(refreshing.loading, true)
  assert.deepEqual(refreshing.data, ['current'])
})
