<template>
  <section class="page" data-module="biodiversity_review">
    <header class="page-head">
      <div>
        <h2>并样复核工作台</h2>
        <p class="page-desc">
          评估员挑选底栖样方记录形成并样确认单：先核对归属海域与采样时段，同一采样点同一时段只采用一份覆盖面积，确属不同深度的样方各占一份。
        </p>
      </div>
      <div class="page-actions">
        <label class="filter-item">
          <span>评估记录</span>
          <select v-model.number="assessmentId" data-testid="review-assessment" @change="loadAll">
            <option v-for="item in assessments" :key="item.id" :value="item.id">
              #{{ item.id }} {{ item['评估区域'] }}（{{ item.status }}）
            </option>
          </select>
        </label>
        <button class="btn" data-testid="review-reload" type="button" @click="loadAll">刷新</button>
      </div>
    </header>

    <div v-if="errorMessage" class="error-banner" data-testid="review-error">{{ errorMessage }}</div>
    <div v-if="notice" class="notice" data-testid="review-notice">{{ notice }}</div>

    <div v-if="status" class="stat-row">
      <article class="stat-card">
        <span class="stat-label">评估状态</span>
        <strong class="stat-value" data-testid="review-status">{{ status.当前状态 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">原组合已受理</span>
        <strong class="stat-value" data-testid="review-accepted">{{ status.原组合已受理 ? '已受理' : '未受理' }}</strong>
        <small v-if="status.并样确认单号">{{ status.并样确认单号 }}</small>
      </article>
      <article class="stat-card">
        <span class="stat-label">{{ status.冻结 ? '冻结确认面积 / 种数' : '当前覆盖面积 / 种数' }}</span>
        <strong class="stat-value" data-testid="review-frozen">
          {{ status.冻结 ? `${status.冻结确认覆盖面积} ㎡ / ${status.冻结确认物种数} 种` : '未冻结' }}
        </strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待补样方</span>
        <strong class="stat-value" data-testid="review-missing">
          {{ status.待补样方.length ? status.待补样方.join('；') : '无' }}
        </strong>
      </article>
    </div>

    <div v-if="status?.更正影响" class="notice" data-testid="review-correction">
      <strong>底栖更正：</strong>
      <span>
        记录{{ status.更正影响.底栖记录 }} 底质范围 {{ status.更正影响.更正前范围 }} → {{ status.更正影响.更正后范围 }}，
        面积 {{ status.更正影响.更正前面积 }} ㎡ → {{ status.更正影响.更正后面积 }} ㎡。
      </span>
      <em>{{ status.更正影响.说明 }}</em>
      <button
        class="link"
        type="button"
        data-testid="review-confirm-correction"
        @click="confirmCorrection"
      >确认更正为同段范围</button>
    </div>

    <div class="review-grid">
      <div>
        <h3>候选样方（已按归属过滤）</h3>
        <table class="data-table">
          <thead>
            <tr>
              <th>选择</th><th>样方</th><th>站点</th><th>时段</th><th>深度</th>
              <th>底质范围</th><th>覆盖面积</th><th>物种数</th><th>标记</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in options?.候选样方 ?? []" :key="item.样方记录" :data-testid="`quadrat-${item.样方记录}`">
              <td>
                <input
                  type="checkbox"
                  :data-testid="`quadrat-pick-${item.样方记录}`"
                  :checked="picked.includes(item.样方记录)"
                  :disabled="status?.冻结"
                  @change="togglePick(item.样方记录)"
                />
              </td>
              <td>#{{ item.样方记录 }}</td>
              <td>{{ item.调查站点 }}</td>
              <td>{{ item.采样时段 }}</td>
              <td>{{ item.采样深度 }}</td>
              <td>{{ item.底质范围 }}</td>
              <td>{{ item.覆盖面积 }} ㎡</td>
              <td>{{ item.物种数 }}</td>
              <td>
                <span v-if="item.更正待确认" class="tag warn">更正待确认</span>
                <span v-if="item.完全重复?.length" class="tag danger">与#{{ item.完全重复.join('、#') }}同段同深度</span>
                <span v-else-if="item.重叠样方?.length" class="tag ok">不同深度可各占一份</span>
              </td>
            </tr>
            <tr v-if="!(options?.候选样方 ?? []).length">
              <td colspan="9" class="empty-state">该评估归属海域与时段下没有可用样方</td>
            </tr>
          </tbody>
        </table>

        <details class="filtered" v-if="options?.已过滤样方.length">
          <summary>已过滤其他归属样方 {{ options?.已过滤样方.length }} 份（工具型号/物种名相同也不并入）</summary>
          <table class="data-table">
            <thead><tr><th>样方</th><th>站点</th><th>归属</th><th>时段</th><th>工具</th><th>原因</th></tr></thead>
            <tbody>
              <tr v-for="item in options?.已过滤样方 ?? []" :key="item.样方记录">
                <td>#{{ item.样方记录 }}</td><td>{{ item.调查站点 }}</td>
                <td>{{ item.所属海域 }}</td><td>{{ item.采样时段 }}</td>
                <td>{{ item.采样工具 }}</td><td>{{ item.不可并原因 }}</td>
              </tr>
            </tbody>
          </table>
        </details>
      </div>

      <div>
        <h3>取样证据还原</h3>
        <div v-if="evidence" data-testid="review-evidence">
          <p>
            样方：{{ evidence.evidence.map((e) => `#${e.样方记录}(${e.底质范围}/${e.采样深度}m)`).join(' + ') }}
          </p>
          <p>覆盖面积合计：<strong>{{ evidence.total_area }} ㎡</strong></p>
          <p>可还原物种数：<strong>{{ evidence.distinct_species }}</strong></p>
          <p>
            范围互不重复：
            <strong :class="evidence.restorable ? 'text-ok' : 'text-danger'">
              {{ evidence.restorable ? '是' : '否' }}
            </strong>
          </p>
          <ul v-if="evidence.conflicts.length" class="conflicts">
            <li v-for="(conflict, index) in evidence.conflicts" :key="index">{{ conflict }}</li>
          </ul>
        </div>
        <p v-else class="empty-state">尚未挑选样方</p>

        <h3>并样确认单</h3>
        <div class="slip" data-testid="review-slip">
          <p>确认单号：{{ status?.并样确认单号 || '（未形成）' }}</p>
          <p>归属海域：{{ options?.归属海域 }} ／ 采样时段：{{ options?.采样时段 }}</p>
          <p>所选样方：{{ picked.length ? picked.map((id) => `#${id}`).join('、') : '（空）' }}</p>
          <div class="page-actions">
            <button class="btn" data-testid="review-form-slip" type="button" :disabled="busy || !picked.length || status?.冻结" @click="formSlip">
              形成并样确认单
            </button>
            <button class="btn primary" data-testid="review-submit" type="button" :disabled="busy || status?.冻结" @click="submit">
              提交评估（受理并样确认单）
            </button>
            <button class="btn" data-testid="review-approve" type="button" :disabled="busy || status?.冻结" @click="approve">
              复核通过
            </button>
            <button class="btn" data-testid="review-reopen" type="button" :disabled="busy || !status?.可重开复核" @click="reopen">
              重开复核
            </button>
            <button class="btn" data-testid="review-reselect" type="button" :disabled="busy || !status?.可继续重选并复核" @click="reselect">
              重选并复核
            </button>
          </div>
        </div>

        <h3>并样复核回执</h3>
        <div class="slip" data-testid="review-receipt-box">
          <label>
            <input v-model="holdReceipt" type="checkbox" data-testid="review-hold" />
            暂扣本笔回执（值班员挂起应答，等待更正核定）
          </label>
          <div class="page-actions">
            <button class="btn" data-testid="review-combine" type="button" :disabled="busy || !status?.原组合已受理" @click="combineReview">
              并样复核
            </button>
          </div>
          <ul class="acceptances" data-testid="review-receipts">
            <li v-for="item in status?.回执 ?? []" :key="String(item.回执号)">
              {{ item.回执号 }} · {{ item.状态 }} · {{ item.确认单号 }}
              <span v-if="item.阻塞原因?.length">｜{{ item.阻塞原因.join('；') }}</span>
              <span v-if="item.待补样方?.length">｜待补：{{ item.待补样方.join('；') }}</span>
            </li>
            <li v-if="!(status?.回执 ?? []).length" class="empty-state">尚无并样复核回执</li>
          </ul>
        </div>

        <h3>受理记录</h3>
        <ul class="acceptances" data-testid="review-acceptances">
          <li v-for="item in status?.受理记录 ?? []" :key="String(item.受理单号)">
            {{ item.受理单号 }} · {{ item.确认单号 }} · 面积 {{ item.合计覆盖面积 }} ㎡ · 种数 {{ item.合并物种数 }}
          </li>
          <li v-if="!(status?.受理记录 ?? []).length" class="empty-state">尚无受理记录</li>
        </ul>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  confirmCorrection as submitCorrection,
  formCombineSlip,
  listEntries,
  loadQuadratOptions,
  loadReviewStatus,
  runAction,
} from '@/api/backend-service'
import type { QuadratOption, QuadratOptions, ReviewStatus, SampleEvidence } from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const assessments = ref<EntryRow[]>([])
const assessmentId = ref(1)
const options = ref<QuadratOptions | null>(null)
const status = ref<ReviewStatus | null>(null)
const picked = ref<string[]>([])
const busy = ref(false)
const holdReceipt = ref(false)
const notice = ref('')
const errorMessage = ref('')

const evidence = computed<SampleEvidence | null>(() => {
  if (!picked.value.length) return null
  const selected = (options.value?.候选样方 ?? []).filter((item: QuadratOption) => picked.value.includes(item.样方记录))
  const ranges = selected.map((item) => item.底质范围)
  const totalArea = selected.reduce((sum, item) => sum + Number(item.覆盖面积 || 0), 0)
  const conflicts: string[] = []
  // 同一底质范围且同一深度才是一段范围被数了两遍；不同深度可各占一份。
  const repeated = selected.filter((item, index) =>
    selected.some((other, otherIndex) =>
      otherIndex < index
      && other.底质范围 === item.底质范围
      && String(other.采样深度) === String(item.采样深度)))
  if (repeated.length) {
    conflicts.push(`覆盖范围重复：${[...new Set(repeated.map((item) => item.底质范围))].join('、')}`)
  }
  const unsettled = selected.filter((item) => item.更正待确认).map((item) => item.样方记录)
  if (unsettled.length) conflicts.push(`样方${unsettled.join('、')}底质范围更正待确认，覆盖范围未核清`)
  return {
    evidence: selected.map((item) => ({
      样方记录: Number(item.样方记录),
      调查站点: item.调查站点,
      采样时段: item.采样时段,
      采样深度: item.采样深度,
      底质范围: item.底质范围,
      覆盖面积: Number(item.覆盖面积 || 0),
      物种数: Number(item.物种数 || 0),
      物种: String(item.物种组成 || '')
        .split(/[+、,，]/)
        .map((part) => part.trim())
        .filter(Boolean),
      更正待确认: item.更正待确认,
      更正后范围: '',
    })),
    ranges,
    total_area: Math.round(totalArea * 10000) / 10000,
    distinct_species: selected.reduce((sum, item) => sum + Number(item.物种数 || 0), 0),
    restorable: !conflicts.length,
    conflicts,
    unsettled,
  }
})

function togglePick(id: string) {
  picked.value = picked.value.includes(id)
    ? picked.value.filter((item) => item !== id)
    : [...picked.value, id]
  // 勾选样方后即时刷新确认单预览（证据在客户端按当前选择计算）。
  notice.value = ''
}

async function loadAll() {
  errorMessage.value = ''
  try {
    const payload = await listEntries('biodiversity_index', {})
    assessments.value = payload.items.sort((a, b) => Number(a.id) - Number(b.id))
    if (!assessments.value.some((item) => Number(item.id) === assessmentId.value)) {
      assessmentId.value = Number(assessments.value[0]?.id ?? 1)
    }
    options.value = await loadQuadratOptions(assessmentId.value)
    status.value = await loadReviewStatus(assessmentId.value)
    picked.value = [...(options.value?.已选样方 ?? [])]
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '并样复核数据读取失败'
  }
}

async function submit() {
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await runAction('biodiversity_index', assessmentId.value, '提交评估', {
      归属海域: options.value?.归属海域,
      采样时段: options.value?.采样时段,
      样方记录: picked.value,
    })
    notice.value = result.message
    if (!result.ok) throw new Error(result.message)
    await loadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '提交评估失败'
  } finally {
    busy.value = false
  }
}

async function approve() {
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await runAction('biodiversity_index', assessmentId.value, '复核通过')
    notice.value = result.message
    if (!result.ok) throw new Error(result.message)
    await loadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '复核通过失败'
  } finally {
    busy.value = false
  }
}

async function reopen() {
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await runAction('biodiversity_index', assessmentId.value, '重开复核')
    notice.value = result.message
    if (!result.ok) throw new Error(result.message)
    await loadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '重开复核失败'
  } finally {
    busy.value = false
  }
}

async function formSlip() {
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await formCombineSlip(assessmentId.value, {
      归属海域: options.value?.归属海域,
      采样时段: options.value?.采样时段,
      样方记录: picked.value,
    })
    notice.value = result.message
    if (!result.ok) throw new Error(result.message)
    await loadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '并样确认单形成失败'
  } finally {
    busy.value = false
  }
}

async function reselect() {
  busy.value = true
  errorMessage.value = ''
  notice.value = ''
  try {
    const result = await runAction('biodiversity_index', assessmentId.value, '重选并复核', {
      归属海域: options.value?.归属海域,
      采样时段: options.value?.采样时段,
      样方记录: picked.value,
    })
    notice.value = result.message
    if (!result.ok) throw new Error(result.message)
    await loadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '重选并复核失败'
  } finally {
    busy.value = false
  }
}

async function combineReview() {
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await runAction('biodiversity_index', assessmentId.value, '并样复核', {
      暂扣回执: holdReceipt.value,
    })
    notice.value = result.message
    if (!result.ok) throw new Error(result.message)
    await loadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '并样复核失败'
  } finally {
    busy.value = false
  }
}

async function confirmCorrection() {
  const correctionId = status.value?.更正影响?.更正单号
  if (!correctionId) return
  busy.value = true
  errorMessage.value = ''
  try {
    const result = await submitCorrection(assessmentId.value, correctionId)
    if (!result.ok) throw new Error(result.message)
    await loadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '更正确认失败'
  } finally {
    busy.value = false
  }
}

onMounted(loadAll)
</script>

<style scoped>
.review-grid { display: grid; grid-template-columns: 1.4fr 1fr; gap: 16px; margin-top: 12px; }
.review-grid h3 { margin: 12px 0 8px; font-size: 14px; }
.notice { background: #fff7e6; border: 1px solid #f5c26b; border-radius: 8px; padding: 10px 12px; margin: 12px 0; font-size: 13px; display: flex; flex-direction: column; gap: 4px; }
.notice em { color: #8a5a00; font-style: normal; }
.tag { display: inline-block; padding: 1px 6px; border-radius: 4px; font-size: 11px; margin-right: 4px; }
.tag.warn { background: #fef3e2; color: #b26b00; }
.tag.danger { background: #fde8e8; color: #b42318; }
.tag.ok { background: #e8f5e9; color: #2e7d32; }
.slip { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; font-size: 13px; }
.slip p { margin: 4px 0; }
.acceptances { list-style: none; padding: 0; font-size: 13px; }
.acceptances li { padding: 4px 0; border-bottom: 1px solid #f0f2f5; }
.filtered { margin-top: 10px; font-size: 13px; }
.filtered summary { cursor: pointer; color: var(--muted); margin-bottom: 6px; }
.conflicts { color: #b42318; font-size: 12px; padding-left: 18px; }
.error-banner { background: #fde8e8; color: #b42318; padding: 8px 12px; border-radius: 6px; margin: 8px 0; font-size: 13px; }
.text-ok { color: #2e7d32; }
.text-danger { color: #b42318; }
</style>
