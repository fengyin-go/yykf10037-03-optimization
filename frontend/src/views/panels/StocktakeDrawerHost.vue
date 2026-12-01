<template>
  <StocktakeSheetDrawer
    v-if="sheet"
    :sheet="sheet"
    @close="activeSheetId = null"
    @confirm="confirmSheet"
  />
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'

import { closeStocktake, getStocktake, type StocktakeSheet } from '@/api/stocktake-service'
import StocktakeSheetDrawer from './StocktakeSheetDrawer.vue'
import { activeSheetId, bumpStocktakeRefresh } from './drawer-state'

const sheet = ref<StocktakeSheet | null>(null)

async function load() {
  if (activeSheetId.value === null) {
    sheet.value = null
    return
  }
  try {
    sheet.value = await getStocktake(activeSheetId.value)
  } catch (error) {
    window.alert(error instanceof Error ? error.message : '交割单读取失败')
  }
}

async function confirmSheet() {
  if (activeSheetId.value === null) return
  try {
    const result = await closeStocktake(activeSheetId.value)
    if (!result.ok) {
      window.alert(result.message)
      return
    }
    await load()
    // 通知各面板（盘点面板、审批助手、仓储表格）刷新读数。
    bumpStocktakeRefresh()
  } catch (error) {
    window.alert(error instanceof Error ? error.message : '结盘失败')
  }
}

watch(activeSheetId, () => void load(), { immediate: true })
</script>
