<template>
  <div v-if="allocId !== null" class="modal-backdrop" data-testid="receipt-drawer" @click.self="close">
    <section class="modal">
      <header class="sheet-head">
        <div>
          <h3>调配单 #{{ allocId }} 签收回执</h3>
          <p class="page-desc">同一调配单重复提交只记一次，原归属不会被另一班覆盖。</p>
        </div>
        <button class="btn ghost" type="button" @click="close">关闭</button>
      </header>

      <div v-if="loading" class="muted-text">读取签收台账…</div>
      <template v-else-if="receipts.length">
        <article v-for="r in receipts" :key="r.id" class="receipt-card">
          <dl class="basis-line">
            <dt>物资 / 数量</dt><dd>{{ r.material }} · {{ r.quantity }}</dd>
            <dt>来源储备站</dt><dd>{{ r.station_name }}</dd>
            <dt>首次签收时间</dt><dd>{{ r.received_at }}</dd>
            <dt>首次登记时间</dt><dd>{{ r.recorded_at }}</dd>
            <dt>登记班组</dt><dd>{{ r.crew || '—' }}</dd>
            <dt>提交次数</dt><dd>{{ r.submit_count }}（重复提交不累加、不覆盖）</dd>
            <dt>归属交割单</dt>
            <dd>
              <button v-if="r.stocktake_id !== null" class="link" type="button" @click="openStocktakeSheet(r.stocktake_id as number)">
                #{{ r.stocktake_id }}
              </button>
              <span v-else>尚未开盘，下一次盘点归入「开盘时已办结」</span>
            </dd>
            <dt>归属阶段</dt><dd>{{ r.phase }}</dd>
          </dl>
        </article>
      </template>
      <p v-else class="muted-text">该调配单还没有签收回执。</p>

      <form class="re-receipt-form" @submit.prevent="resubmit">
        <h4>车组补传回执（幂等）</h4>
        <div class="filter-bar">
          <label class="filter-item"><span>当前班组</span>
            <input v-model="crew" data-testid="receipt-crew" placeholder="如：乙班" />
          </label>
          <label class="filter-item"><span>值班员</span>
            <input v-model="operator" placeholder="可选" />
          </label>
          <button class="btn primary" data-testid="resubmit-receipt" type="button" @click="resubmit">
            重新提交签收
          </button>
        </div>
        <p v-if="message" class="basis-line basis-text">{{ message }}</p>
      </form>
    </section>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'

import {
  listReceipts,
  registerReceipt,
  type StockReceipt,
} from '@/api/stocktake-service'
import { activeReceiptAllocId, bumpStocktakeRefresh, openStocktakeSheet } from './drawer-state'

const allocId = activeReceiptAllocId
const receipts = ref<StockReceipt[]>([])
const loading = ref(false)
const crew = ref('')
const operator = ref('')
const message = ref('')

async function load() {
  if (allocId.value === null) return
  loading.value = true
  message.value = ''
  try {
    const data = await listReceipts({ material_alloc_id: allocId.value })
    receipts.value = data.items
  } catch (error) {
    message.value = error instanceof Error ? error.message : '签收台账读取失败'
  } finally {
    loading.value = false
  }
}

async function resubmit() {
  if (allocId.value === null) return
  message.value = ''
  try {
    const result = await registerReceipt({
      material_alloc_id: allocId.value,
      crew: crew.value,
      operator: operator.value,
    })
    message.value = result.message
    if (result.ok) {
      await load()
      bumpStocktakeRefresh()
    }
  } catch (error) {
    message.value = error instanceof Error ? error.message : '签收提交失败'
  }
}

function close() {
  allocId.value = null
}

watch(allocId, (value) => {
  if (value !== null) void load()
}, { immediate: true })
</script>
