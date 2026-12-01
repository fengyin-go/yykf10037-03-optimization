import { ref } from 'vue'

/** 全局抽屉状态：表格行、审批助手、交割单面板都能打开同一只抽屉。 */
export const activeSheetId = ref<number | null>(null)
export const activeReceiptAllocId = ref<number | null>(null)

/** 交割单结盘/签收变化后自增，各面板据此刷新，避免重复挂载抽屉。 */
export const stocktakeRefreshTick = ref(0)

export function openStocktakeSheet(sheetId: number): void {
  activeSheetId.value = sheetId
}

export function openReceiptDrawer(materialAllocId: number): void {
  activeReceiptAllocId.value = materialAllocId
}

export function bumpStocktakeRefresh(): void {
  stocktakeRefreshTick.value += 1
}
