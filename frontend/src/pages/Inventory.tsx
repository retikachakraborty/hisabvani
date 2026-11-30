import React, { useCallback, useState } from 'react'
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Boxes,
  Edit2,
  History,
  Plus,
  Search,
  Trash2,
  X,
} from 'lucide-react'
import { api } from '../services/api'
import type { Product, Transaction } from '../types/api'
import { Card, ErrorBox, Loading, button, input, money } from '../components/ui'
import { useResource } from '../hooks/useResource'

export function Inventory() {
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [lowStockOnly, setLowStockOnly] = useState(false)

  // Add Product Modal
  const [openAdd, setOpenAdd] = useState(false)
  const [addForm, setAddForm] = useState({
    name: '',
    unit: 'piece',
    stock_quantity: '',
    selling_price: '',
    cost_price: '',
  })

  // Edit Product Modal
  const [editingProduct, setEditingProduct] = useState<Product | null>(null)
  const [editForm, setEditForm] = useState({
    name: '',
    unit: '',
    stock_quantity: '',
    selling_price: '',
    cost_price: '',
  })

  // Stock Adjustment Modal
  const [adjustingProduct, setAdjustingProduct] = useState<Product | null>(null)
  const [adjForm, setAdjForm] = useState({
    direction: 'decrease' as 'increase' | 'decrease',
    quantity: '',
    reason: 'damage' as 'damage' | 'spoilage' | 'theft' | 'audit' | 'return',
    note: '',
  })

  // Stock History Modal
  const [historyProduct, setHistoryProduct] = useState<Product | null>(null)
  const productsResource = useResource(useCallback(() => api.products(lowStockOnly), [lowStockOnly]))
  const historyResource = useResource(
    useCallback(() => historyProduct ? api.productStockHistory(historyProduct.id) : Promise.resolve([] as Transaction[]), [historyProduct?.id]),
  )
  const products = productsResource.data
  const historyTxns = historyResource.data ?? []
  const load = productsResource.reload

  // Open Edit Modal
  function handleStartEdit(p: Product) {
    setEditingProduct(p)
    setEditForm({
      name: p.name,
      unit: p.unit,
      stock_quantity: String(p.stock_quantity),
      selling_price: String(p.selling_price),
      cost_price: p.cost_price !== null ? String(p.cost_price) : '',
    })
  }

  // Submit Edit
  async function handleSaveEdit(e: React.FormEvent) {
    e.preventDefault()
    if (!editingProduct) return
    setError('')
    try {
      await api.updateProduct(editingProduct.id, {
        name: editForm.name,
        unit: editForm.unit,
        stock_quantity: Number(editForm.stock_quantity || 0),
        selling_price: Number(editForm.selling_price || 0),
        cost_price: editForm.cost_price ? Number(editForm.cost_price) : null,
      })
      setEditingProduct(null)
      load()
    } catch (err) {
      setError((err as Error).message)
    }
  }

  // Open Stock Adjustment Modal
  function handleStartAdjust(p: Product) {
    setAdjustingProduct(p)
    setAdjForm({
      direction: 'decrease',
      quantity: '1',
      reason: 'damage',
      note: '',
    })
  }

  // Submit Stock Adjustment
  async function handleSaveAdjust(e: React.FormEvent) {
    e.preventDefault()
    if (!adjustingProduct) return
    setError('')
    try {
      const qty = Number(adjForm.quantity)
      if (qty <= 0) throw new Error('Quantity must be greater than zero')

      // Create transaction for adjustment
      const txn = await api.createTransaction({
        type: 'stock_adjustment',
        category: adjForm.reason,
        transcript_excerpt: adjForm.note || `Manual adjustment: ${adjForm.reason}`,
        items: [
          {
            product_id: adjustingProduct.id,
            quantity: qty,
            unit_price: adjustingProduct.cost_price || 0,
            adjustment_direction: adjForm.direction,
          },
        ],
      })

      // Immediately confirm it
      await api.confirm(txn.id)
      setAdjustingProduct(null)
      load()
    } catch (err) {
      setError((err as Error).message)
    }
  }

  // View Stock History
  async function handleViewHistory(p: Product) {
    setHistoryProduct(p)
  }

  // Submit Add Product
  async function handleAdd(e: React.FormEvent) {
    e.preventDefault()
    setError('')
    try {
      await api.addProduct({
        name: addForm.name,
        unit: addForm.unit,
        stock_quantity: Number(addForm.stock_quantity || 0),
        selling_price: Number(addForm.selling_price || 0),
        cost_price: addForm.cost_price ? Number(addForm.cost_price) : null,
      })
      setOpenAdd(false)
      setAddForm({ name: '', unit: 'piece', stock_quantity: '', selling_price: '', cost_price: '' })
      load()
    } catch (err) {
      setError((err as Error).message)
    }
  }

  async function handleRemove(id: number) {
    if (!confirm('Are you sure you want to delete this product?')) return
    setError('')
    try {
      await api.deleteProduct(id)
      load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const filteredProducts = (products || []).filter(p =>
    p.name.toLowerCase().includes(search.toLowerCase())
  )

  const lowStockCount = (products || []).filter(p => p.stock_quantity <= 5).length
  const totalValuation = (products || []).reduce(
    (acc, p) => acc + p.stock_quantity * (p.cost_price || p.selling_price || 0),
    0
  )

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-emerald-700">Live Inventory & Stock Register</p>
          <h1 className="text-2xl font-bold tracking-tight">Stock Management</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Total Inventory Valuation: <strong className="text-slate-900">{productsResource.loading ? 'Loading…' : productsResource.error ? 'Unavailable' : money(totalValuation)}</strong>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button
            onClick={() => setLowStockOnly(!lowStockOnly)}
            className={`flex items-center gap-2 rounded-xl border px-3.5 py-2 text-xs font-semibold transition ${
              lowStockOnly
                ? 'border-red-300 bg-red-50 text-red-700'
                : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
            }`}
          >
            <AlertTriangle size={15} />
            <span>Low Stock ({productsResource.loading ? '…' : productsResource.error ? '—' : lowStockCount})</span>
          </button>

          <button onClick={() => setOpenAdd(!openAdd)} className={button}>
            <Plus className="mr-1 inline" size={16} /> Add Product
          </button>
        </div>
      </div>

      {error && <ErrorBox message={error} retry={() => { void load() }} />}
      {productsResource.error && <ErrorBox message={productsResource.error} retry={() => { void load() }} />}

      {/* Add Product Drawer/Card */}
      {openAdd && (
        <Card className="border-emerald-200 bg-emerald-50/20">
          <h2 className="mb-3 text-sm font-bold text-slate-800">Add New Product to Register</h2>
          <form onSubmit={handleAdd} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <input
              required
              className={input}
              placeholder="Product name (e.g. Basmati Rice)"
              value={addForm.name}
              onChange={e => setAddForm({ ...addForm, name: e.target.value })}
            />
            <input
              className={input}
              placeholder="Unit (piece, kg, litre, packet)"
              value={addForm.unit}
              onChange={e => setAddForm({ ...addForm, unit: e.target.value })}
            />
            <input
              className={input}
              type="number"
              step="any"
              min="0"
              placeholder="Opening Quantity"
              value={addForm.stock_quantity}
              onChange={e => setAddForm({ ...addForm, stock_quantity: e.target.value })}
            />
            <input
              className={input}
              type="number"
              step="any"
              min="0"
              placeholder="Selling Price (₹)"
              value={addForm.selling_price}
              onChange={e => setAddForm({ ...addForm, selling_price: e.target.value })}
            />
            <input
              className={input}
              type="number"
              step="any"
              min="0"
              placeholder="Cost Price (₹, optional)"
              value={addForm.cost_price}
              onChange={e => setAddForm({ ...addForm, cost_price: e.target.value })}
            />
            <div className="flex gap-2 sm:col-span-2 lg:col-span-5">
              <button className={button}>Save Product</button>
              <button
                type="button"
                onClick={() => setOpenAdd(false)}
                className="rounded-xl border border-slate-200 px-4 py-2 text-sm text-slate-600 hover:bg-slate-50"
              >
                Cancel
              </button>
            </div>
          </form>
        </Card>
      )}

      {/* Edit Product Modal */}
      {editingProduct && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <Card className="w-full max-w-lg shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h2 className="text-lg font-bold text-slate-900">Edit Product: {editingProduct.name}</h2>
              <button onClick={() => setEditingProduct(null)} className="text-slate-400 hover:text-slate-600">
                <X size={20} />
              </button>
            </div>
            <form onSubmit={handleSaveEdit} className="mt-4 space-y-3">
              <div>
                <label className="text-xs font-semibold text-slate-600">Product Name</label>
                <input
                  required
                  className={`${input} mt-1`}
                  value={editForm.name}
                  onChange={e => setEditForm({ ...editForm, name: e.target.value })}
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-semibold text-slate-600">Unit</label>
                  <input
                    required
                    className={`${input} mt-1`}
                    value={editForm.unit}
                    onChange={e => setEditForm({ ...editForm, unit: e.target.value })}
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-slate-600">Stock Quantity</label>
                  <input
                    type="number"
                    step="any"
                    min="0"
                    className={`${input} mt-1`}
                    value={editForm.stock_quantity}
                    onChange={e => setEditForm({ ...editForm, stock_quantity: e.target.value })}
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-semibold text-slate-600">Selling Price (₹)</label>
                  <input
                    type="number"
                    step="any"
                    min="0"
                    className={`${input} mt-1`}
                    value={editForm.selling_price}
                    onChange={e => setEditForm({ ...editForm, selling_price: e.target.value })}
                  />
                </div>
                <div>
                  <label className="text-xs font-semibold text-slate-600">Cost Price (₹)</label>
                  <input
                    type="number"
                    step="any"
                    min="0"
                    className={`${input} mt-1`}
                    placeholder="Cost price"
                    value={editForm.cost_price}
                    onChange={e => setEditForm({ ...editForm, cost_price: e.target.value })}
                  />
                </div>
              </div>
              <div className="mt-5 flex justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setEditingProduct(null)}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-sm text-slate-600 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button type="submit" className={button}>
                  Save Changes
                </button>
              </div>
            </form>
          </Card>
        </div>
      )}

      {/* Stock Adjustment Modal */}
      {adjustingProduct && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <Card className="w-full max-w-md shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <div>
                <h2 className="text-lg font-bold text-slate-900">Adjust Stock</h2>
                <p className="text-xs text-slate-500">
                  {adjustingProduct.name} · Current: {adjustingProduct.stock_quantity} {adjustingProduct.unit}
                </p>
              </div>
              <button onClick={() => setAdjustingProduct(null)} className="text-slate-400 hover:text-slate-600">
                <X size={20} />
              </button>
            </div>
            <form onSubmit={handleSaveAdjust} className="mt-4 space-y-3">
              <div>
                <label className="text-xs font-semibold text-slate-600">Adjustment Direction</label>
                <div className="mt-1 grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => setAdjForm({ ...adjForm, direction: 'decrease' })}
                    className={`flex items-center justify-center gap-1.5 rounded-xl border p-2 text-xs font-bold transition ${
                      adjForm.direction === 'decrease'
                        ? 'border-red-300 bg-red-50 text-red-700'
                        : 'border-slate-200 text-slate-600 hover:bg-slate-50'
                    }`}
                  >
                    <ArrowDown size={14} /> Decrease Stock
                  </button>
                  <button
                    type="button"
                    onClick={() => setAdjForm({ ...adjForm, direction: 'increase' })}
                    className={`flex items-center justify-center gap-1.5 rounded-xl border p-2 text-xs font-bold transition ${
                      adjForm.direction === 'increase'
                        ? 'border-emerald-300 bg-emerald-50 text-emerald-700'
                        : 'border-slate-200 text-slate-600 hover:bg-slate-50'
                    }`}
                  >
                    <ArrowUp size={14} /> Increase Stock
                  </button>
                </div>
              </div>

              <div>
                <label className="text-xs font-semibold text-slate-600">Quantity to Adjust ({adjustingProduct.unit})</label>
                <input
                  required
                  type="number"
                  step="any"
                  min="0.01"
                  className={`${input} mt-1`}
                  value={adjForm.quantity}
                  onChange={e => setAdjForm({ ...adjForm, quantity: e.target.value })}
                />
              </div>

              <div>
                <label className="text-xs font-semibold text-slate-600">Reason Category</label>
                <select
                  className={`${input} mt-1`}
                  value={adjForm.reason}
                  onChange={e => setAdjForm({ ...adjForm, reason: e.target.value as any })}
                >
                  <option value="damage">Damage / Rats / Bag Tear</option>
                  <option value="spoilage">Expired / Rotten / Spoilage</option>
                  <option value="theft">Theft / Shrinkage</option>
                  <option value="audit">Stock Take Audit Correction</option>
                  <option value="return">Customer Return</option>
                </select>
              </div>

              <div>
                <label className="text-xs font-semibold text-slate-600">Auditor Notes</label>
                <input
                  className={`${input} mt-1`}
                  placeholder="e.g. 2 packets expired or torn during delivery"
                  value={adjForm.note}
                  onChange={e => setAdjForm({ ...adjForm, note: e.target.value })}
                />
              </div>

              <div className="mt-5 flex justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setAdjustingProduct(null)}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-sm text-slate-600 hover:bg-slate-50"
                >
                  Cancel
                </button>
                <button type="submit" className={button}>
                  Record Adjustment
                </button>
              </div>
            </form>
          </Card>
        </div>
      )}

      {/* Stock History Modal */}
      {historyProduct && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <Card className="w-full max-w-xl max-h-[80vh] flex flex-col shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <div>
                <h2 className="text-lg font-bold text-slate-900">Stock History: {historyProduct.name}</h2>
                <p className="text-xs text-slate-500">
                  Current Stock: <strong>{historyProduct.stock_quantity} {historyProduct.unit}</strong>
                </p>
              </div>
              <button onClick={() => setHistoryProduct(null)} className="text-slate-400 hover:text-slate-600">
                <X size={20} />
              </button>
            </div>

            <div className="mt-3 flex-1 overflow-y-auto divide-y divide-slate-100">
              {historyResource.loading ? (
                <Loading />
              ) : historyResource.error ? (
                <ErrorBox message={historyResource.error} retry={() => { void historyResource.reload() }} />
              ) : historyTxns.length ? (
                historyTxns.map(t => {
                  const item = t.items.find(i => i.product_id === historyProduct.id)
                  const isDecr = t.type === 'sale' || (t.type === 'stock_adjustment' && item?.adjustment_direction === 'decrease')
                  return (
                    <div key={t.id} className="flex items-center justify-between py-2.5 text-xs">
                      <div>
                        <p className="font-semibold capitalize text-slate-800">
                          {t.type.replace('_', ' ')}
                          {t.customer_name ? ` · ${t.customer_name}` : ''}
                          {t.supplier_name ? ` · ${t.supplier_name}` : ''}
                        </p>
                        <p className="text-slate-400 mt-0.5">
                          {new Date(t.created_at).toLocaleString('en-IN', {
                            day: 'numeric',
                            month: 'short',
                            hour: '2-digit',
                            minute: '2-digit',
                          })}{' '}
                          · {t.transcript_excerpt || t.category || 'Direct record'}
                        </p>
                      </div>
                      <div className="text-right">
                        <b className={isDecr ? 'text-red-600' : 'text-emerald-700'}>
                          {isDecr ? '−' : '+'}{item?.quantity || '0'} {historyProduct.unit}
                        </b>
                      </div>
                    </div>
                  )
                })
              ) : (
                <p className="py-8 text-center text-xs text-slate-400">No stock history recorded yet.</p>
              )}
            </div>
          </Card>
        </div>
      )}

      {/* Product Table */}
      {productsResource.loading ? (
        <Loading />
      ) : products ? (
        <Card className="overflow-x-auto p-0">
          <div className="p-3 border-b border-slate-100 flex items-center justify-between">
            <div className="relative w-72">
              <Search className="absolute left-3 top-2.5 text-slate-400" size={15} />
              <input
                className={`${input} pl-9 py-1.5 text-xs`}
                placeholder="Search products..."
                value={search}
                onChange={e => setSearch(e.target.value)}
              />
            </div>
            <span className="text-xs text-slate-400">
              Showing {filteredProducts.length} of {products.length} items
            </span>
          </div>

          <table className="w-full min-w-[700px] text-left text-sm">
            <thead className="bg-emerald-50 text-slate-600">
              <tr>
                <th className="p-4">Product Name</th>
                <th>In Stock</th>
                <th>Selling Price</th>
                <th>Cost Price</th>
                <th>Valuation</th>
                <th className="text-right pr-4">Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredProducts.map(p => {
                const isLow = p.stock_quantity <= 5
                const valuation = p.stock_quantity * (p.cost_price || p.selling_price || 0)
                return (
                  <tr key={p.id} className="border-t border-slate-100 hover:bg-slate-50/50 transition">
                    <td className="p-4 font-semibold text-slate-900">
                      {p.name}
                      {p.is_demo && (
                        <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-normal text-slate-500">
                          Demo
                        </span>
                      )}
                    </td>
                    <td>
                      <span
                        className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-bold ${
                          isLow ? 'bg-red-50 text-red-700' : 'bg-emerald-50 text-emerald-800'
                        }`}
                      >
                        {isLow && <AlertTriangle size={12} />}
                        {p.stock_quantity} {p.unit}
                        {isLow && ' · Low'}
                      </span>
                    </td>
                    <td className="font-medium text-slate-800">{money(p.selling_price)}</td>
                    <td className="text-slate-600">
                      {p.cost_price === null ? <span className="text-slate-400 italic">Not set</span> : money(p.cost_price)}
                    </td>
                    <td className="text-slate-800 font-semibold">{money(valuation)}</td>
                    <td className="text-right pr-4">
                      <div className="flex items-center justify-end gap-2">
                        <button
                          onClick={() => handleStartAdjust(p)}
                          title="Damage / Stock Adjust"
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
                        >
                          <Boxes size={16} />
                        </button>
                        <button
                          onClick={() => handleViewHistory(p)}
                          title="Stock History"
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
                        >
                          <History size={16} />
                        </button>
                        <button
                          onClick={() => handleStartEdit(p)}
                          title="Edit Product"
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
                        >
                          <Edit2 size={16} />
                        </button>
                        <button
                          onClick={() => handleRemove(p.id)}
                          title="Delete Product"
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-red-50 hover:text-red-600"
                        >
                          <Trash2 size={16} />
                        </button>
                      </div>
                    </td>
                  </tr>
                )
              })}
              {!filteredProducts.length && (
                <tr>
                  <td colSpan={6} className="p-10 text-center text-slate-500">
                    No matching products in inventory.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </Card>
      ) : <ErrorBox message={productsResource.error || 'Inventory could not be loaded.'} retry={() => { void load() }} />}
    </div>
  )
}

