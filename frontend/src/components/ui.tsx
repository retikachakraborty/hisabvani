import type { ReactNode } from 'react'

export const money = (value: number | string | null | undefined) => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(parseFloat(String(value ?? 0)) || 0)
export function Card({ children, className = '' }: { children: ReactNode; className?: string }) { return <section className={`rounded-2xl border border-emerald-100 bg-white p-5 shadow-sm ${className}`}>{children}</section> }
export function Loading() { return <div className="grid min-h-40 place-items-center text-sm text-slate-500">Loading your hisaab…</div> }
export function ErrorBox({ message, retry }: { message: string; retry?: () => void }) { return <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">{message}{retry && <button onClick={retry} className="ml-3 underline">Try again</button>}</div> }
export const button = 'rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-50'
export const input = 'w-full rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100'
