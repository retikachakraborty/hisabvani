export interface ResourceState<T> {
  data: T | undefined
  loading: boolean
  error: string
  requestId: number
}

export type ResourceAction<T> =
  | { type: 'start'; requestId: number; keepData?: boolean }
  | { type: 'idle'; requestId: number }
  | { type: 'success'; requestId: number; data: T }
  | { type: 'failure'; requestId: number; error: string }

export const initialResourceState: ResourceState<never>
export function resourceReducer<T>(state: ResourceState<T>, action: ResourceAction<T>): ResourceState<T>
export function runResourceRequest<T>(args: {
  requestId: number
  loader: () => Promise<T>
  dispatch: (action: ResourceAction<T>) => void
  isCurrent: () => boolean
  keepData?: boolean
}): Promise<void>
