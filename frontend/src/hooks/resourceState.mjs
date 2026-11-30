export const initialResourceState = {
  data: undefined,
  loading: true,
  error: '',
  requestId: 0,
}

export function resourceReducer(state, action) {
  if (action.type === 'start') {
    return {
      ...state,
      data: action.keepData ? state.data : undefined,
      loading: true,
      error: '',
      requestId: action.requestId,
    }
  }
  if (action.type === 'idle') {
    return { ...state, loading: false, requestId: action.requestId }
  }
  if (action.requestId !== state.requestId) return state
  if (action.type === 'success') {
    return { data: action.data, loading: false, error: '', requestId: action.requestId }
  }
  if (action.type === 'failure') {
    return { ...state, loading: false, error: action.error, requestId: action.requestId }
  }
  return state
}

export async function runResourceRequest({ requestId, loader, dispatch, isCurrent, keepData = false }) {
  dispatch({ type: 'start', requestId, keepData })
  try {
    const data = await loader()
    if (isCurrent()) dispatch({ type: 'success', requestId, data })
  } catch (error) {
    if (isCurrent()) {
      dispatch({
        type: 'failure',
        requestId,
        error: error instanceof Error ? error.message : 'Unable to load this information.',
      })
    }
  }
}
