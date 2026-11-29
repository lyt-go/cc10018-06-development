import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  values: Record<string, unknown> = {},
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, values }),
  })
  return await response.json()
}

// ---------- 并样复核工作台 ----------
export async function loadQuadratOptions(id: number): Promise<QuadratOptions> {
  const response = await request(`/api/biodiversity_index/${id}/quadrat-options`)
  if (!response.ok) throw new Error('候选样方读取失败')
  return await response.json()
}

export async function formCombineSlip(
  id: number,
  values: Record<string, unknown>,
): Promise<{ ok: boolean; message: string; slip: Record<string, unknown> | null }> {
  const response = await request(`/api/biodiversity_index/${id}/combine-slip`, {
    method: 'POST',
    body: JSON.stringify(values),
  })
  if (!response.ok) throw new Error('并样确认单形成失败')
  return await response.json()
}

export async function loadReviewStatus(id: number): Promise<ReviewStatus> {
  const response = await request(`/api/biodiversity_index/${id}/review-status`)
  if (!response.ok) throw new Error('复核状态读取失败')
  return await response.json()
}

export async function confirmCorrection(
  id: number,
  correctionId: number,
): Promise<CorrectionResult> {
  const response = await request(
    `/api/biodiversity_index/${id}/corrections/${correctionId}/confirm`,
    { method: 'POST' },
  )
  if (!response.ok) throw new Error('更正确认失败')
  return await response.json()
}

export async function loadEntry(key: string, id: number): Promise<EntryRow> {
  const response = await request(`/api/${key}/${id}`)
  if (!response.ok) throw new Error('记录详情读取失败')
  return await response.json()
}

export type QuadratOption = {
  样方记录: string
  调查站点: string
  所属海域: string
  采样时段: string
  采样深度: string
  底质类型: string
  底质范围: string
  覆盖面积: number
  采样工具: string
  物种组成: string
  物种数: string
  状态: string
  已选: boolean
  更正待确认: boolean
  不可并原因?: string
  重叠样方?: string[]
  完全重复?: string[]
}

export type QuadratOptions = {
  评估记录: number
  归属海域: string
  采样时段: string
  候选样方: QuadratOption[]
  已过滤样方: QuadratOption[]
  已选样方: string[]
  证据: SampleEvidence | null
}

export type SampleEvidence = {
  evidence: {
    样方记录: number
    调查站点: string
    采样时段: string
    采样深度: string
    底质范围: string
    覆盖面积: number
    物种数: number
    物种: string[]
    更正待确认: boolean
    更正后范围: string
  }[]
  ranges: string[]
  total_area: number
  distinct_species: number
  restorable: boolean
  conflicts: string[]
  unsettled: string[]
}

export type ReviewStatus = {
  评估记录: number
  当前状态: string
  并样确认单号: string
  原组合已受理: boolean
  受理记录: Record<string, unknown>[]
  冻结: boolean
  冻结确认覆盖面积: string | number
  冻结确认物种数: string | number
  待补样方: string[]
  重算需补样方?: string[]
  更正影响: null | {
    底栖记录: string
    更正单号: number
    状态: string
    更正前范围: string
    更正后范围: string
    更正前面积: string
    更正后面积: string
    影响本次评估: boolean
    说明: string
    可重新挑选样方: boolean
  }
  取样证据: SampleEvidence | null
  可重开复核: boolean
  可继续重选并复核: boolean
  回执: {
    回执号: string
    状态: string
    确认单号: string
    阻塞原因: string[]
    待补样方: string[]
  }[]
  回执状态: string
}

export type CorrectionResult = {
  ok: boolean
  message: string
  更正: {
    底栖记录: string
    更正后底质范围: string
    overlap_records: string[]
  }
  评估影响: ReviewStatus['更正影响']
  待补样方: string[]
  评价状态: string
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
