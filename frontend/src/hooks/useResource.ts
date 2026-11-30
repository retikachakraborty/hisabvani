import { useCallback, useLayoutEffect, useReducer, useRef } from 'react'
import { initialResourceState, resourceReducer, runResourceRequest } from './resourceState.mjs'

export function useResource<T>(loader: () => Promise<T>, options: { keepPreviousData?: boolean } = {}) {
  const [state, dispatch] = useReducer(resourceReducer<T>, initialResourceState as {
    data: T | undefined
    loading: boolean
    error: string
    requestId: number
  })
  const requestIdRef = useRef(0)

  const reload = useCallback(async () => {
    const requestId = ++requestIdRef.current
    await runResourceRequest({
      requestId,
      loader,
      dispatch,
      isCurrent: () => requestId === requestIdRef.current,
      keepData: options.keepPreviousData,
    })
  }, [loader, options.keepPreviousData])

  // Start after commit but before paint. This also clears query-specific data
  // immediately when filters change and invalidates the prior request.
  useLayoutEffect(() => {
    void reload()
    return () => {
      requestIdRef.current += 1
    }
  }, [reload])

  return { ...state, reload }
}
