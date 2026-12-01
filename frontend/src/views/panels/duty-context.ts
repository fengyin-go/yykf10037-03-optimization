import { ref } from 'vue'

/** 当前值班班组与值班员：刷新后保留，签收与交割单据此留痕。 */
const STORAGE_KEY = 'emergency-duty-context'

function load(): { crew: string; operator: string } {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) return JSON.parse(raw) as { crew: string; operator: string }
  } catch {
    /* 本地存储不可用时退回默认值 */
  }
  return { crew: '', operator: '' }
}

const saved = load()
export const currentCrew = ref(saved.crew)
export const currentOperator = ref(saved.operator)

export function persistDutyContext(): void {
  localStorage.setItem(
    STORAGE_KEY,
    JSON.stringify({ crew: currentCrew.value, operator: currentOperator.value }),
  )
}
