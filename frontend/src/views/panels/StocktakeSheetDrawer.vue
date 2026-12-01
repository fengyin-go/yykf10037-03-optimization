<template>
  <div v-if="sheet" class="modal-backdrop" data-testid="sheet-drawer" @click.self="close">
    <section class="modal sheet-modal">
      <header class="sheet-head">
        <div>
          <h3>盘点交割单 #{{ sheet.id }}
            <span class="badge" :class="sheet.status === '已确认' ? 'badge-ok' : 'badge-pending'">
              {{ sheet.status }}
            </span>
          </h3>
          <p class="page-desc">{{ sheet.station_name }} · {{ sheet.material }} · 开盘班组 {{ sheet.crew || '—' }}</p>
        </div>
        <button class="btn ghost" type="button" @click="close">关闭</button>
      </header>

      <div class="stat-row">
        <article class="stat-card">
          <span class="stat-label">盘点数量（开盘冻结）</span>
          <strong class="stat-value">{{ sheet.counted_quantity }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">结盘期间办成签收</span>
          <strong class="stat-value">{{ sheet.during_signed_quantity }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">确认可用量</span>
          <strong class="stat-value">
            {{ sheet.confirmed_available_quantity === null ? '待结盘' : sheet.confirmed_available_quantity }}
          </strong>
        </article>
      </div>

      <dl class="basis-line">
        <dt>账面现存（开盘时）</dt><dd>{{ sheet.book_quantity_at_open }}</dd>
        <dt>开盘时间</dt><dd>{{ sheet.opened_at || '—' }}</dd>
        <dt>结盘时间</dt><dd>{{ sheet.closed_at || '未结盘' }}</dd>
        <dt>结盘人</dt><dd>{{ sheet.closed_by || '—' }}</dd>
      </dl>
      <p v-if="sheet.status === '已确认'" class="basis-line basis-text">
        可用量依据：盘点 {{ sheet.counted_quantity }} － 结盘期签收
        {{ sheet.during_signed_quantity }} ＝ {{ sheet.confirmed_available_quantity }}
      </p>

      <h4 class="receipt-title">① 开盘时已办结的签收（盘点已不含，仅核对不扣减）</h4>
      <table class="data-table receipt-table">
        <thead>
          <tr><th>调配单</th><th>数量</th><th>目标地点</th><th>签收时间</th><th>班组</th><th>回执次数</th><th>签收</th></tr>
        </thead>
        <tbody>
          <tr v-for="r in sheet.before_open_receipts" :key="`b-${r.material_alloc_id}`">
            <td>#{{ r.material_alloc_id }}</td>
            <td>{{ r.调配数量 }}</td>
            <td>{{ r.目标地点 }}</td>
            <td>{{ r.签收时间 }}</td>
            <td>{{ r.登记班组 || '—' }}</td>
            <td>{{ r.submit_count ?? 1 }}</td>
            <td><button class="link" type="button" @click="openReceiptDrawer(r.material_alloc_id)">查看签收</button></td>
          </tr>
          <tr v-if="!sheet.before_open_receipts.length">
            <td colspan="7" class="empty-state">无开盘前已办结签收</td>
          </tr>
        </tbody>
      </table>

      <h4 class="receipt-title">② 结盘期间办成的签收（盘点时仍在站，签收后扣减）</h4>
      <table class="data-table receipt-table">
        <thead>
          <tr><th>调配单</th><th>数量</th><th>目标地点</th><th>签收时间</th><th>班组</th><th>回执次数</th><th>签收</th></tr>
        </thead>
        <tbody>
          <tr v-for="r in sheet.during_receipts" :key="`d-${r.material_alloc_id}`">
            <td>#{{ r.material_alloc_id }}</td>
            <td>{{ r.调配数量 }}</td>
            <td>{{ r.目标地点 }}</td>
            <td>{{ r.签收时间 }}</td>
            <td>{{ r.登记班组 || '—' }}</td>
            <td>{{ r.submit_count ?? 1 }}</td>
            <td><button class="link" type="button" @click="openReceiptDrawer(r.material_alloc_id)">查看签收</button></td>
          </tr>
          <tr v-if="!sheet.during_receipts.length">
            <td colspan="7" class="empty-state">结盘期间暂无新签收</td>
          </tr>
        </tbody>
      </table>

      <footer class="sheet-foot" v-if="sheet.status === '盘点中'">
        <span class="muted-text">结盘后读数与签收归属永久冻结，确认可用量将回写仓储页。</span>
        <button class="btn primary" data-testid="close-sheet" type="button" @click="emitClose">
          结盘确认
        </button>
      </footer>
    </section>
  </div>
</template>

<script setup lang="ts">
import type { StocktakeSheet } from '@/api/stocktake-service'
import { openReceiptDrawer } from './drawer-state'

defineProps<{ sheet: StocktakeSheet }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'confirm'): void }>()

function close() {
  emit('close')
}
function emitClose() {
  emit('confirm')
}
</script>
