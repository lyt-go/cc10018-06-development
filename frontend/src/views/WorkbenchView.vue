<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              :disabled="isReviewModule && row.status === '已复核' && (action === '提交评估' || action === '复核通过' || action === '重开复核')"
              @click="handleAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="showReview" class="modal-backdrop" data-testid="review-modal">
      <form class="modal review-modal" @submit.prevent="submitReview">
        <h3>并样确认单 · {{ reviewAction }} · 评估 #{{ reviewRow?.id }}</h3>
        <p class="review-hint">
          归属海域 {{ reviewOptions?.归属海域 }} ／ 采样时段 {{ reviewOptions?.采样时段 }}；
          先按归属过滤其他海域样方，同一采样点同一时段只采用一份覆盖面积，确属不同深度才各占一份。
        </p>
        <table class="data-table">
          <thead>
            <tr><th>选择</th><th>样方</th><th>站点</th><th>深度</th><th>底质范围</th><th>面积</th><th>物种数</th><th>标记</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in reviewOptions?.候选样方 ?? []" :key="item.样方记录" :data-testid="`review-quadrat-${item.样方记录}`">
              <td><input type="checkbox" :data-testid="`review-pick-${item.样方记录}`" :checked="reviewPicked.includes(item.样方记录)" @change="toggleReviewPick(item.样方记录)" /></td>
              <td>#{{ item.样方记录 }}</td>
              <td>{{ item.调查站点 }}</td>
              <td>{{ item.采样深度 }}</td>
              <td>{{ item.底质范围 }}</td>
              <td>{{ item.覆盖面积 }} ㎡</td>
              <td>{{ item.物种数 }}</td>
              <td>
                <span v-if="item.更正待确认" class="tag warn">更正待确认</span>
                <span v-if="item.完全重复?.length" class="tag danger">同段同深度</span>
              </td>
            </tr>
            <tr v-if="!(reviewOptions?.候选样方 ?? []).length">
              <td colspan="8" class="empty-state">没有归属一致的样方</td>
            </tr>
          </tbody>
        </table>
        <details v-if="reviewOptions?.已过滤样方.length" class="review-filtered">
          <summary>已过滤 {{ reviewOptions?.已过滤样方.length }} 份其他归属样方</summary>
          <p v-for="item in reviewOptions?.已过滤样方 ?? []" :key="item.样方记录">
            #{{ item.样方记录 }} {{ item.调查站点 }}：{{ item.不可并原因 }}
          </p>
        </details>
        <p class="review-hint">
          所选覆盖面积合计 {{ reviewSummary.area }} ㎡，可还原物种数 {{ reviewSummary.species }}，
          范围互不重复：{{ reviewSummary.restorable ? '是' : '否' }}
        </p>
        <p v-if="reviewError" class="error-text" data-testid="review-modal-error">{{ reviewError }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showReview = false">取消</button>
          <button class="btn primary" data-testid="review-submit" type="submit" :disabled="reviewBusy">
            {{ reviewBusy ? '提交中…' : (reviewAction === '提交评估' ? '形成并样确认单并提交' : `${reviewAction}并继续复核`) }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  loadQuadratOptions,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { QuadratOptions } from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const isReviewModule = computed(() => meta.key === 'biodiversity_index')
const showReview = ref(false)
const reviewBusy = ref(false)
const reviewError = ref('')
const reviewRow = ref<EntryRow | null>(null)
const reviewAction = ref('提交评估')
const reviewOptions = ref<QuadratOptions | null>(null)
const reviewPicked = ref<string[]>([])
const reviewSummary = computed(() => {
  const selected = (reviewOptions.value?.候选样方 ?? []).filter((item) => reviewPicked.value.includes(item.样方记录))
  const ranges = selected.map((item) => item.底质范围)
  const duplicates = [...new Set(ranges.filter((name) => ranges.filter((x) => x === name).length > 1))]
  return {
    area: Math.round(selected.reduce((sum, item) => sum + Number(item.覆盖面积 || 0), 0) * 10000) / 10000,
    species: selected.reduce((sum, item) => sum + Number(item.物种数 || 0), 0),
    restorable: !duplicates.length,
  }
})
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function handleAction(action: string, row: EntryRow) {
  if (
    isReviewModule.value
    && (action === '提交评估' || action === '重开复核' || action === '重选并复核')
  ) {
    await openReview(action, row)
    return
  }
  await runAction(action, row)
}

async function openReview(action: string, row: EntryRow) {
  errorMessage.value = ''
  reviewError.value = ''
  reviewRow.value = row
  reviewAction.value = action
  try {
    reviewOptions.value = await loadQuadratOptions(Number(row.id))
    reviewPicked.value = [...(reviewOptions.value?.已选样方 ?? [])]
    showReview.value = true
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '候选样方读取失败'
  }
}

function toggleReviewPick(id: string) {
  reviewPicked.value = reviewPicked.value.includes(id)
    ? reviewPicked.value.filter((item) => item !== id)
    : [...reviewPicked.value, id]
}

async function submitReview() {
  if (!reviewRow.value) return
  reviewBusy.value = true
  reviewError.value = ''
  try {
    const result = await applyAction(meta.key, Number(reviewRow.value.id), reviewAction.value, {
      归属海域: reviewOptions.value?.归属海域,
      采样时段: reviewOptions.value?.采样时段,
      样方记录: reviewPicked.value,
    })
    if (!result.ok) throw new Error(result.message)
    showReview.value = false
    await reload()
  } catch (error) {
    reviewError.value = error instanceof Error ? error.message : '并样提交失败'
  } finally {
    reviewBusy.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.review-modal { width: min(860px, 100%); }
.review-hint { font-size: 12px; color: var(--muted); margin: 6px 0; }
.review-filtered { font-size: 12px; color: var(--muted); margin: 6px 0; }
.tag { display: inline-block; padding: 1px 6px; border-radius: 4px; font-size: 11px; margin-right: 4px; }
.tag.warn { background: #fef3e2; color: #b26b00; }
.tag.danger { background: #fde8e8; color: #b42318; }
</style>
