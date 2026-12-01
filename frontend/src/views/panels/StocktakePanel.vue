<template>
  <section class="panel" data-testid="stocktake-panel">
    <header class="panel-head">
      <div>
        <h3>盘点交割单</h3>
        <p class="page-desc">
          盘点数量与同储备站的调配签收对齐，区分「开盘时已办结」与「结盘期间办成」，
          结盘后形成可核对的确认可用量。
        </p>
      </div>
      <div class="filter-bar duty-bar">
        <label class="filter-item"><span>当前班组</span>
          <input v-model="dutyCrew" data-testid="duty-crew" placeholder="如：甲班" @change="persist" />
        </label>
        <label class="filter-item"><span>值班员</span>
          <input v-model="dutyOperator" data-testid="duty-operator" placeholder="如：小孙" @change="persist" />
        </label>
      </div>
    </header>

    <form class="panel-form" @submit.prevent="openSheet">
      <label class="filter-item"><span>储备站</span>
        <select v-model.number="form.stationId" data-testid="open-station" required>
          <option :value="0" disabled>选择储备站</option>
          <option v-for="s in stations" :key="s.id" :value="Number(s.id)">
            {{ s.站点名称 }}（账面 {{ s.现存数量 }}）
          </option>
        </select>
      </label>
      <label class="filter-item"><span>盘点物资</span>
        <input v-model="form.material" data-testid="open-material" placeholder="如：帐篷" required />
      </label>
      <label class="filter-item"><span>现场盘点数量</span>
        <input v-model.number="form.counted" data-testid="open-counted" type="number" min="0" required />
      </label>
      <button class="btn primary" data-testid="submit-open" type="submit">登记盘点并开盘</button>
    </form>
    <p v-if="formMessage" class="basis-line basis-text" :class="{ 'error-text': !formOk }">{{ formMessage }}</p>

    <h4 class="receipt-title">仓储页留存的可用量依据（结盘后回写）</h4>
    <table class="data-table">
      <thead>
        <tr><th>储备站</th><th>现存数量</th><th>依据交割单</th><th>所用依据</th></tr>
      </thead>
      <tbody>
        <tr v-for="s in basisStations" :key="String(s.id)" :data-testid="`station-basis-${s.id}`">
          <td>{{ s.站点名称 }}</td>
          <td>{{ s.现存数量 }}</td>
          <td>
            <button
              v-if="(s as Record<string, unknown>).last_stocktake_id"
              class="link"
              type="button"
              @click="openStocktakeSheet(Number((s as Record<string, unknown>).last_stocktake_id))"
            >
              #{{ (s as Record<string, unknown>).last_stocktake_id }}
            </button>
            <span v-else class="muted-text">尚未盘点</span>
          </td>
          <td class="muted-text">{{ (s as Record<string, unknown>).last_stocktake_basis ?? '按账面现存数量办理' }}</td>
        </tr>
      </tbody>
    </table>

    <h4 class="receipt-title">盘点交割单台账</h4>
    <table class="data-table">
      <thead>
        <tr>
          <th>交割单</th><th>储备站</th><th>物资</th><th>盘点数量</th>
          <th>结盘期签收</th><th>确认可用量</th><th>状态</th><th>开盘/结盘</th><th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="sheet in sheets" :key="sheet.id" :data-testid="`sheet-row-${sheet.id}`">
          <td>#{{ sheet.id }}</td>
          <td>{{ sheet.station_name }}</td>
          <td>{{ sheet.material }}</td>
          <td>{{ sheet.counted_quantity }}</td>
          <td>{{ sheet.during_signed_quantity }}</td>
          <td>{{ sheet.confirmed_available_quantity === null ? '—' : sheet.confirmed_available_quantity }}</td>
          <td>
            <span class="badge" :class="sheet.status === '已确认' ? 'badge-ok' : 'badge-pending'">
              {{ sheet.status }}
            </span>
          </td>
          <td class="muted-text">{{ sheet.opened_at }}<br />{{ sheet.closed_at || '未结盘' }}</td>
          <td class="row-actions">
            <button class="link" type="button" :data-testid="`view-sheet-${sheet.id}`" @click="openStocktakeSheet(sheet.id)">
              查看交割单
            </button>
            <button
              v-if="sheet.status === '盘点中'"
              class="link"
              type="button"
              :data-testid="`quick-receipt-${sheet.id}`"
              @click="quickReceipt(sheet)"
            >
              登记本单签收
            </button>
          </td>
        </tr>
        <tr v-if="!sheets.length">
          <td colspan="9" class="empty-state">暂无盘点交割单，先在上方登记盘点数量开盘</td>
        </tr>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'

import {
  listStocktakes,
  openStocktake,
  registerReceipt,
  type StocktakeSheet,
} from '@/api/stocktake-service'
import { listEntries } from '@/api/backend-service'
import type { EntryRow } from '@/data/types'
import {
  openStocktakeSheet,
  openReceiptDrawer,
  stocktakeRefreshTick,
} from './drawer-state'
import { currentCrew, currentOperator, persistDutyContext } from './duty-context'

const stations = ref<EntryRow[]>([])
const sheets = ref<StocktakeSheet[]>([])
const formMessage = ref('')
const formOk = ref(true)
const form = reactive({ stationId: 0, material: '', counted: 100 })
const dutyCrew = currentCrew
const dutyOperator = currentOperator

// 仓储页留存依据：已结盘回写过交割单的站点排在前面，其余按账面办理。
const basisStations = computed(() =>
  [...stations.value].sort((a, b) => {
    const aHas = (a as Record<string, unknown>).last_stocktake_id ? 0 : 1
    const bHas = (b as Record<string, unknown>).last_stocktake_id ? 0 : 1
    return aHas - bHas
  }),
)

function persist() {
  persistDutyContext()
}

async function reload() {
  formMessage.value = ''
  try {
    const [stationPage, sheetPage] = await Promise.all([
      listEntries('supply_station'),
      listStocktakes(),
    ])
    stations.value = stationPage.items
    sheets.value = sheetPage.items
  } catch (error) {
    formMessage.value = error instanceof Error ? error.message : '盘点数据读取失败'
    formOk.value = false
  }
}

async function openSheet() {
  formMessage.value = ''
  formOk.value = true
  try {
    const result = await openStocktake({
      supply_station_id: form.stationId,
      material: form.material.trim(),
      counted_quantity: Number(form.counted),
      crew: dutyCrew.value,
      operator: dutyOperator.value,
    })
    formMessage.value = result.message
    formOk.value = result.ok
    if (result.ok && result.entry) openStocktakeSheet(Number(result.entry.id))
    await reload()
  } catch (error) {
    formMessage.value = error instanceof Error ? error.message : '开盘失败'
    formOk.value = false
  }
}

async function quickReceipt(sheet: StocktakeSheet) {
  // 找出同站同物资、尚在运输中的调配单，让储备员直接登记回执。
  const allocPage = await listEntries('material_alloc', { 来源站点: sheet.station_name })
  const candidates = allocPage.items.filter(
    (row) => String(row.物资名称).includes(sheet.material) && row.status !== '已签收',
  )
  if (!candidates.length) {
    window.alert('该储备站此项物资没有运输中的调配单，可在物资调配页对已签收单补传回执。')
    return
  }
  const labels = candidates.map((row) => `#${row.id}（${row.调配数量}，${row.目标地点}）`).join('\n')
  const picked = window.prompt(`选择要登记签收的调配单编号：\n${labels}`, String(candidates[0].id))
  if (!picked) return
  const allocId = Number(picked)
  if (!candidates.some((row) => Number(row.id) === allocId)) {
    window.alert('所选调配单不在本交割单范围内')
    return
  }
  const result = await registerReceipt({
    material_alloc_id: allocId,
    crew: dutyCrew.value,
    operator: dutyOperator.value,
  })
  window.alert(result.message)
  if (result.ok) {
    await reload()
    openReceiptDrawer(allocId)
  }
}

onMounted(reload)
watch(stocktakeRefreshTick, () => void reload())
</script>
