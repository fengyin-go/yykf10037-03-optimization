import { request } from './client'
import type { ActionResult } from '@/data/types'

/** 盘点交割单：开盘读数、两类签收归属、确认可用量。 */
export type StocktakeSheet = {
  id: number
  supply_station_id: number
  station_name: string
  material: string
  counted_quantity: number
  crew: string
  operator: string
  status: string
  opened_at: string
  closed_at: string
  closed_by: string
  remark: string
  before_open_receipts: SheetReceipt[]
  during_receipts: SheetReceipt[]
  during_signed_quantity: number
  confirmed_available_quantity: number | null
  book_quantity_at_open: number
}

export type SheetReceipt = {
  material_alloc_id: number
  调配数量: number
  来源站点: string
  目标地点: string
  签收时间: string
  登记时间: string
  登记班组: string
  归属阶段: string
  submit_count?: number
}

export type StockReceipt = {
  id: number
  material_alloc_id: number
  supply_station_id: number | null
  station_name: string
  material: string
  quantity: number
  received_at: string
  recorded_at: string
  crew: string
  operator: string
  submit_count: number
  stocktake_id: number | null
  phase: string
}

export type Availability = {
  available_quantity: number
  basis: string
  basis_stocktake_id: number | null
  open_stocktake_id: number | null
  pending_counted_quantity: number | null
  book_quantity: number
  has_complete_basis: boolean
  requested_quantity?: number
  approved_quantity_cap?: number
  shortage_quantity?: number
  sufficient?: boolean
}

async function asResult(response: Response): Promise<ActionResult> {
  return await response.json()
}

export async function listStocktakes(filters: {
  supply_station_id?: number
  material?: string
  status?: string
} = {}): Promise<{ items: StocktakeSheet[]; total: number }> {
  const query = new URLSearchParams()
  if (filters.supply_station_id) query.set('supply_station_id', String(filters.supply_station_id))
  if (filters.material) query.set('material', filters.material)
  if (filters.status) query.set('status', filters.status)
  const response = await request(`/api/stocktake/sheets?${query.toString()}`)
  if (!response.ok) throw new Error('盘点交割单读取失败')
  return await response.json()
}

export async function getStocktake(sheetId: number): Promise<StocktakeSheet> {
  const response = await request(`/api/stocktake/sheets/${sheetId}`)
  if (!response.ok) throw new Error('盘点交割单详情读取失败')
  return await response.json()
}

export async function openStocktake(payload: {
  supply_station_id: number
  material: string
  counted_quantity: number
  crew?: string
  operator?: string
  remark?: string
}): Promise<ActionResult> {
  const response = await request('/api/stocktake/sheets/open', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return asResult(response)
}

export async function closeStocktake(
  sheetId: number,
  payload: { operator?: string; crew?: string } = {},
): Promise<ActionResult> {
  const response = await request(`/api/stocktake/sheets/${sheetId}/close`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return asResult(response)
}

export async function registerReceipt(payload: {
  material_alloc_id: number
  crew?: string
  operator?: string
  received_at?: string
  remark?: string
}): Promise<ActionResult> {
  const response = await request('/api/stocktake/receipts', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return asResult(response)
}

export async function listReceipts(filters: {
  supply_station_id?: number
  material_alloc_id?: number
} = {}): Promise<{ items: StockReceipt[]; total: number }> {
  const query = new URLSearchParams()
  if (filters.supply_station_id) query.set('supply_station_id', String(filters.supply_station_id))
  if (filters.material_alloc_id) query.set('material_alloc_id', String(filters.material_alloc_id))
  const response = await request(`/api/stocktake/receipts?${query.toString()}`)
  if (!response.ok) throw new Error('签收台账读取失败')
  return await response.json()
}

export async function getAvailability(input: {
  supplyStationId?: number | null
  stationName?: string
  material: string
}): Promise<Availability> {
  const query = new URLSearchParams({ material: input.material })
  if (input.supplyStationId !== undefined && input.supplyStationId !== null) {
    query.set('supply_station_id', String(input.supplyStationId))
  }
  if (input.stationName) query.set('station_name', input.stationName)
  const response = await request(`/api/stocktake/availability?${query.toString()}`)
  if (!response.ok) throw new Error('可用量依据读取失败')
  return await response.json()
}
