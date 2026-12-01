<template>
  <section class="panel" data-testid="approval-panel">
    <header class="panel-head">
      <div>
        <h3>调配审批可用量依据</h3>
        <p class="page-desc">
          盘点未确认时只按一份完整依据办理，未确认盘点读数仅提示、不与上一轮总量拼接。
        </p>
      </div>
      <button class="btn" type="button" @click="reload">刷新依据</button>
    </header>

    <table class="data-table">
      <thead>
        <tr>
          <th>调配单</th><th>物资</th><th>申请数量</th><th>来源站点</th><th>状态</th>
          <th>完整可用量依据</th><th>判定</th><th>交割单</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in pendingRows" :key="String(row.id)" :data-testid="`approval-row-${row.id}`">
          <td>#{{ row.id }}</td>
          <td>{{ row.物资名称 }}</td>
          <td>{{ row.调配数量 }}</td>
          <td>{{ row.来源站点 }}</td>
          <td>{{ row.status }}</td>
          <td class="basis-cell">
            <button class="link" type="button" @click="inspect(row)">读取依据</button>
            <p v-if="basisMap[Number(row.id)]" class="basis-line basis-text">
              {{ basisMap[Number(row.id)].basis }}
              <span v-if="basisMap[Number(row.id)].open_stocktake_id" class="warn-text">
                （交割单 #{{ basisMap[Number(row.id)].open_stocktake_id }} 盘点未确认，读数不拼接）
              </span>
            </p>
          </td>
          <td>
            <template v-if="basisMap[Number(row.id)]">
              <span v-if="basisMap[Number(row.id)].sufficient" class="ok-text">
                可批 {{ basisMap[Number(row.id)].approved_quantity_cap }}
              </span>
              <span v-else class="error-text">
                短缺 {{ basisMap[Number(row.id)].shortage_quantity }}
              </span>
            </template>
            <span v-else class="muted-text">待读取</span>
          </td>
          <td>
            <button
              v-if="basisMap[Number(row.id)]?.basis_stocktake_id"
              class="link"
              type="button"
              @click="openStocktakeSheet(Number(basisMap[Number(row.id)].basis_stocktake_id))"
            >
              #{{ basisMap[Number(row.id)].basis_stocktake_id }}
            </button>
            <span v-else class="muted-text">账面依据</span>
          </td>
        </tr>
        <tr v-if="!pendingRows.length">
          <td colspan="8" class="empty-state">暂无待审批调配单</td>
        </tr>
      </tbody>
    </table>

    <h4 class="receipt-title">已审批调配单留存的依据</h4>
    <table class="data-table">
      <thead>
        <tr><th>调配单</th><th>物资</th><th>数量</th><th>审批时可用量</th><th>依据交割单</th><th>审批依据</th></tr>
      </thead>
      <tbody>
        <tr v-for="row in approvedRows" :key="`a-${String(row.id)}`">
          <td>#{{ row.id }}</td>
          <td>{{ row.物资名称 }}</td>
          <td>{{ row.调配数量 }}</td>
          <td>{{ row.审批时可用量 ?? '—' }}</td>
          <td>
            <button
              v-if="row.审批依据交割单"
              class="link"
              type="button"
              @click="openStocktakeSheet(Number(row.审批依据交割单))"
            >
              #{{ row.审批依据交割单 }}
            </button>
            <span v-else class="muted-text">—</span>
          </td>
          <td class="muted-text">{{ row.审批依据 ?? '—' }}</td>
        </tr>
        <tr v-if="!approvedRows.length">
          <td colspan="6" class="empty-state">暂无已留存依据的审批</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'

import { getAvailability, type Availability } from '@/api/stocktake-service'
import { listEntries } from '@/api/backend-service'
import type { EntryRow } from '@/data/types'
import { openStocktakeSheet, stocktakeRefreshTick } from './drawer-state'

const pendingRows = ref<EntryRow[]>([])
const approvedRows = ref<EntryRow[]>([])
const basisMap = ref<Record<number, Availability>>({})

function stationIdOf(row: EntryRow): number | null {
  const raw = (row as Record<string, unknown>).supply_station_id
  return raw === undefined || raw === null ? null : Number(raw)
}

async function inspect(row: EntryRow) {
  const stationId = stationIdOf(row)
  if (stationId === null && !row.来源站点) {
    window.alert('该调配单未关联储备站，无法读取可用量依据')
    return
  }
  try {
    const info = await getAvailability({
      supplyStationId: stationId,
      stationName: String(row.来源站点 ?? ''),
      material: String(row.物资名称),
    })
    const requested = Number(row.调配数量)
    info.requested_quantity = requested
    info.approved_quantity_cap = Math.min(requested, info.available_quantity)
    info.shortage_quantity = Math.max(0, requested - info.available_quantity)
    info.sufficient = info.available_quantity >= requested
    basisMap.value = { ...basisMap.value, [Number(row.id)]: info }
  } catch (error) {
    window.alert(error instanceof Error ? error.message : '依据读取失败')
  }
}

async function reload() {
  const page = await listEntries('material_alloc')
  const all = page.items
  pendingRows.value = all.filter((row) => row.status === '待审批')
  approvedRows.value = all.filter((row) => (row as Record<string, unknown>).审批依据 !== undefined)
}

onMounted(reload)
watch(stocktakeRefreshTick, () => void reload())
</script>
