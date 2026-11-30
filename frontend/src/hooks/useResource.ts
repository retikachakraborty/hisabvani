import { useCallback, useLayoutEffect, useReducer, useRef } from 'react'
import { initialResourceState, resourceReducer, runResourceRequest } from './resourceState.mjs'

export function useResource<T>(
  loader: () => Promise<T>,
  options: { keepPreviousData?: boolean; enabled?: boolean } = {},
) {
  const [state, dispatch] = useReducer(resourceReducer<T>, initialResourceState as {
    data: T | undefined
    loading: boolean
    error: string
    requestId: number
  })
  const requestIdRef = useRef(0)

  const reload = useCallback(async () => {
    if (options.enabled === false) return
    const requestId = ++requestIdRef.current
    await runResourceRequest({
      requestId,
      loader,
      dispatch,
      isCurrent: () => requestId === requestIdRef.current,
      keepData: options.keepPreviousData,
    })
  }, [loader, options.enabled, options.keepPreviousData])

  // Start after commit but before paint. This also clears query-specific data
  // immediately when filters change and invalidates the prior request.
  useLayoutEffect(() => {
    if (options.enabled === false) {
      const requestId = ++requestIdRef.current
      dispatch({ type: 'idle', requestId })
      return () => { requestIdRef.current += 1 }
    }
    void reload()
    return () => {
      requestIdRef.current += 1
    }
  }, [reload, options.enabled])

  return { ...state, reload }
}
