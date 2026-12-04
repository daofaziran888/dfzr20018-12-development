import { fetchJson, postJson } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult, CrossModuleResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const result: PageResult = await fetchJson(`/api/${key}?${query}`)
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  return await postJson(`/api/${key}`, { values })
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  return await postJson(`/api/${key}/${id}/actions`, { action })
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await fetch(`/api/${key}/export?${query}`)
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
  return await fetchJson('/api/overview')
}

/** 跨模块关联查询：查询 target 模块中引用 source 模块中 sourceId 的记录 */
export async function crossModuleQuery(
  sourceModule: string,
  sourceId: number,
  targetModule: string,
  linkField?: string,
): Promise<CrossModuleResult> {
  const params = new URLSearchParams()
  if (linkField) params.set('link_field', linkField)
  const query = params.toString()
  return await fetchJson(`/api/cross/${sourceModule}/${sourceId}/${targetModule}${query ? '?' + query : ''}`)
}

/** 查看模块的跨模块引用关系 */
export async function moduleReferences(module: string): Promise<{
  module: string
  entity: string
  references_out: Record<string, string>
  referenced_by: { module: string; via_field: string }[]
}> {
  return await fetchJson(`/api/refs/${module}`)
}

/** 全程链路追踪：从任意模块的记录出发，获取完整上下游链路 */
export async function traceEntryChain(
  module: string,
  entryId: number,
): Promise<{
  entry: { module: string; id: number; data: Record<string, unknown> }
  upstream: { module: string; field: string; value: string; data: Record<string, unknown> }[]
  downstream: { module: string; field: string; value: string; data: Record<string, unknown> }[]
  upstream_count: number
  downstream_count: number
}> {
  return await fetchJson(`/api/trace/${module}/${entryId}`)
}

/** 全链路完整性校验：检查所有三条业务链路的跨模块引用是否都有效 */
export async function checkChains(): Promise<{
  [variety: string]:
    | { entries: number; errors: string[]; status: string }
    | { total_chains: number; total_errors: number; all_valid: boolean }
}> {
  return await fetchJson('/api/chains/check')
}

/** 受控查阅查验单：按角色裁剪后的投影 */
export async function viewInspection(
  inspectionNo: string,
  params: { role?: string; actor?: string; order?: string; batch?: string; code?: string } = {},
): Promise<{ scope: string; data: Record<string, unknown> }> {
  const query = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value) query.set(key, value)
  })
  const suffix = query.toString()
  return await fetchJson(`/api/trace-inspection/${inspectionNo}/view${suffix ? '?' + suffix : ''}`)
}

/** 提货核验：仍可凭原查验办理，还是已进入重新签验 */
export async function checkPickup(
  inspectionNo: string,
  order?: string,
  batch?: string,
): Promise<{
  decision: string
  code: string
  reason: string
  reasons: string[]
  evidence?: Record<string, unknown>
}> {
  const query = new URLSearchParams()
  if (order) query.set('order', order)
  if (batch) query.set('batch', batch)
  const suffix = query.toString()
  return await fetchJson(`/api/trace-inspection/${inspectionNo}/pickup-check${suffix ? '?' + suffix : ''}`)
}

/** 匿名扫码：只返回对外产地与品种 */
export async function scanTraceCode(code: string): Promise<Record<string, unknown>> {
  return await fetchJson(`/api/trace-inspection/scan/${code}`)
}