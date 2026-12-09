<script setup lang="ts">
import { computed, onUnmounted, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { currentActor } from '../platform'
import {
  fetchOutput, getRun, listAlgorithms, registerLocalImage, submitRun,
  type Algorithm, type Run,
} from './api'

/**
 * 14 号票：案例与版本从 URL 取，不再写死 edge-case/1。
 * `/cases/:caseId/versions/:version/experiments` 是唯一入口，
 * 直接输错地址时下面会提示回案例详情，而不是静默地在别的案例上跑。
 */
const route = useRoute()
const caseId = computed(() => String(route.params.caseId ?? ''))
const version = computed(() => {
  const parsed = Number(route.params.version)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : 0
})
const detailPath = computed(() => `/cases/${caseId.value}/versions/${version.value}`)

const canRun = computed(() => currentActor.value?.permissions.includes('run.create') ?? false)
const algorithms = ref<Algorithm[]>([])
const catalogLoading = ref(true)
const selectedId = ref('')
const selected = computed(() => algorithms.value.find(a => `${a.algorithm_id}:${a.algorithm_version}` === selectedId.value) ?? null)
const paramKeys = computed(() => selected.value ? Object.keys(selected.value.input_schema.properties.params.properties) : [])
const rules = computed(() => selected.value?.input_schema.properties.params.properties ?? {})

const image = ref<File | null>(null)
const preview = ref('')
const params = reactive<Record<string, number | string>>({})
const run = ref<Run | null>(null)
const loading = ref(false)
const error = ref('')
const resultBlob = ref('')
let timer: number | null = null
let context = 0

watch([caseId, version], async (_value, _old, onCleanup) => {
  context++
  run.value = null
  let active = true
  onCleanup(() => { active = false })
  stopPoll()
  loading.value = false
  algorithms.value = []
  selectedId.value = ''
  error.value = ''
  catalogLoading.value = true
  if (!caseId.value || !version.value) {
    error.value = '缺少案例或版本，请从案例详情页的「启动实验」进入。'
    catalogLoading.value = false
    return
  }
  try {
    const data = await listAlgorithms(caseId.value, version.value)
    if (!active) return
    algorithms.value = data.items
    if (data.items.length) selectedId.value = `${data.items[0].algorithm_id}:${data.items[0].algorithm_version}`
  } catch (e) {
    if (active) error.value = e instanceof Error ? e.message : '无法加载算法目录'
  } finally {
    if (active) catalogLoading.value = false
  }
}, { immediate: true })
onUnmounted(() => {
  context++
  run.value = null
  stopPoll()
  if (preview.value) URL.revokeObjectURL(preview.value)
  if (resultBlob.value) URL.revokeObjectURL(resultBlob.value)
})

watch(selected, (algo) => {
  Object.keys(params).forEach(k => delete params[k])
  if (algo) {
    for (const [name, rule] of Object.entries(rules.value)) {
      params[name] = rule.default ?? (rule.type === 'string' ? '' : 0)
    }
  }
  run.value = null
  if (resultBlob.value) URL.revokeObjectURL(resultBlob.value)
  resultBlob.value = ''
}, { immediate: true })

function onFile(e: Event) {
  const input = e.target as HTMLInputElement
  image.value = input.files?.[0] ?? null
  if (preview.value) URL.revokeObjectURL(preview.value)
  preview.value = image.value ? URL.createObjectURL(image.value) : ''
}

async function start() {
  error.value = ''
  if (!canRun.value) {
    error.value = '当前账号没有运行实验的权限，请联系教师。'
    return
  }
  if (!image.value || !selected.value) {
    error.value = '请先选择图片和算法'
    return
  }
  const launchContext = context
  const launchCaseId = caseId.value
  const launchVersion = version.value
  const algorithm = selected.value
  const launchParams = { ...params }
  loading.value = true
  run.value = null
  if (resultBlob.value) URL.revokeObjectURL(resultBlob.value)
  resultBlob.value = ''
  try {
    const { file_id } = await registerLocalImage(image.value)
    if (context !== launchContext) return
    const res = await submitRun({
      case_id: launchCaseId, version: launchVersion,
      algorithm_id: algorithm.algorithm_id,
      algorithm_version: algorithm.algorithm_version,
      input_file_id: file_id,
      params: launchParams,
    })
    if (context !== launchContext) return
    run.value = { run_id: res.run_id, status: 'queued', outputs: [], elapsed_ms: null, error: null }
    poll(res.run_id)
  } catch (e) {
    if (context !== launchContext) return
    error.value = e instanceof Error ? e.message : '提交失败'
    loading.value = false
  }
}

function poll(runId: string) {
  stopPoll()
  timer = window.setInterval(async () => {
    try {
      const r = await getRun(runId)
      if (run.value?.run_id !== runId) return
      run.value = r
      if (r.status === 'succeeded' || r.status === 'failed') {
        stopPoll()
        loading.value = false
        if (r.status === 'succeeded' && r.outputs[0]) {
          const blob = await fetchOutput(runId, r.outputs[0].file_id)
          if (run.value?.run_id === runId) resultBlob.value = URL.createObjectURL(blob)
        }
      }
    } catch (e) {
      if (run.value?.run_id !== runId) return
      stopPoll(); loading.value = false
      error.value = e instanceof Error ? e.message : '查询状态失败'
    }
  }, 500)
}

function stopPoll() {
  if (timer !== null) { window.clearInterval(timer); timer = null }
}

const statusText = computed(() => {
  const labels: Record<string, string> = {
    queued: '排队中', running: '运行中', succeeded: '已完成', failed: '失败',
  }
  return run.value ? (labels[run.value.status] ?? run.value.status) : '未开始'
})
</script>

<template>
  <section class="lab">
    <header>
      <div>
        <div class="eyebrow">EXPERIMENT / 03</div>
        <h1>在线实验</h1>
        <p>
          案例 <code>{{ caseId || '—' }}</code> 第 {{ version || '—' }} 版 ·
          上传图片，选择该版绑定的算法与参数，运行并查看结果（本地样例算子）
        </p>
        <RouterLink class="back" :to="detailPath">返回案例详情</RouterLink>
      </div>
      <span :class="['status', run?.status ?? 'idle']">{{ statusText }}</span>
    </header>

    <div v-if="error" class="notice error">{{ error }}</div>
    <!-- 阅读版（没有绑定算法）不该出现一个选不了算法的表单。 -->
    <div v-else-if="!catalogLoading && !algorithms.length" class="notice warn">
      这个版本没有绑定可运行的算法。
      <RouterLink :to="detailPath">回案例详情</RouterLink> 阅读材料。
    </div>

    <p v-if="algorithms.length && !canRun" class="notice warn">当前账号没有运行实验的权限，请联系教师。仍可返回案例详情阅读材料。</p>
    <div v-if="algorithms.length && canRun" class="grid">
      <div class="panel">
        <h2>输入</h2>
        <label class="drop">
          <input type="file" accept="image/png,image/jpeg" @change="onFile" />
          <img v-if="preview" :src="preview" alt="输入预览" />
          <span v-else>点击选择 png / jpg 图片</span>
        </label>

        <h2>算法与参数</h2>
        <label class="field">
          <span>算法</span>
          <select v-model="selectedId" :disabled="loading">
            <option v-for="a in algorithms" :key="`${a.algorithm_id}:${a.algorithm_version}`"
                    :value="`${a.algorithm_id}:${a.algorithm_version}`">
              {{ a.name }} · v{{ a.algorithm_version }}
            </option>
          </select>
        </label>
        <label v-for="name in paramKeys" :key="name" class="field">
          <span>{{ name }}</span>
          <input v-model.number="params[name]" :type="rules[name]?.type === 'string' ? 'text' : 'number'"
                 :min="rules[name]?.minimum" :max="rules[name]?.maximum" />
          <small v-if="rules[name]?.minimum !== undefined">
            {{ rules[name]?.minimum }} ~ {{ rules[name]?.maximum }}
          </small>
        </label>
        <button :disabled="loading || !image || !selected" @click="start">
          {{ loading ? '运行中…' : '运行算法' }}
        </button>
      </div>

      <div class="panel">
        <h2>结果</h2>
        <div v-if="resultBlob" class="result">
          <div><small>原始图像</small><img :src="preview" alt="原图" /></div>
          <div class="arrow">→</div>
          <div><small>处理结果</small><img :src="resultBlob" alt="结果" /></div>
        </div>
        <div v-else class="empty">
          <strong>{{ loading ? '算法执行中…' : '等待运行' }}</strong>
          <span>{{ loading ? '排队或执行中，完成后显示产物' : '选择图片并运行后，结果在这里显示' }}</span>
        </div>
        <div v-if="run?.error" class="notice error">{{ run.error.message }}</div>
        <div v-if="run?.elapsed_ms != null" class="meta">耗时 {{ (run.elapsed_ms / 1000).toFixed(2) }}s · 运行编号 {{ run.run_id }}</div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.lab { max-width: 1100px; margin: 0 auto; padding: 28px; color: #1e2a3a; font-family: system-ui, sans-serif; }
header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 18px; }
.eyebrow { font-size: 11px; letter-spacing: 1.4px; color: #8492a6; }
h1 { font-size: 26px; margin: 6px 0 4px; }
header p { color: #8492a6; font-size: 13px; margin: 0; }
.status { padding: 6px 12px; border-radius: 16px; font-size: 12px; background: #eef2f7; color: #64748b; }
.status.queued, .status.running { background: #e8effe; color: #2563eb; }
.status.succeeded { background: #e8f6ee; color: #16a34a; }
.status.failed { background: #fdeaea; color: #dc2626; }
.grid { display: grid; grid-template-columns: 360px 1fr; gap: 18px; align-items: start; }
.panel { background: #fff; border: 1px solid #e4eaf2; border-radius: 14px; padding: 18px; }
h2 { font-size: 14px; margin: 4px 0 12px; }
.drop { display: block; border: 1.5px dashed #c3d0e2; border-radius: 10px; min-height: 150px; cursor: pointer; text-align: center; }
.drop input { display: none; }
.drop img { width: 100%; height: 150px; object-fit: cover; border-radius: 10px; }
.drop span { display: block; padding-top: 60px; color: #8492a6; font-size: 13px; }
.field { display: grid; gap: 4px; margin: 10px 0; font-size: 13px; }
.field small { color: #8492a6; }
.field input, .field select { padding: 8px 10px; border: 1px solid #e4eaf2; border-radius: 8px; font-size: 14px; }
button { width: 100%; margin-top: 8px; padding: 12px; border: 0; border-radius: 9px; background: #2563eb; color: #fff; font-size: 15px; cursor: pointer; }
button:disabled { background: #a9bce0; cursor: not-allowed; }
.result { display: grid; grid-template-columns: 1fr 32px 1fr; align-items: center; gap: 8px; }
.result small { display: block; color: #8492a6; text-align: center; margin-bottom: 4px; }
.result img { width: 100%; max-height: 260px; object-fit: contain; border: 1px solid #e4eaf2; border-radius: 8px; }
.arrow { text-align: center; color: #8492a6; font-size: 20px; }
.empty { display: grid; place-items: center; gap: 8px; min-height: 220px; color: #8492a6; }
.empty strong { color: #1e2a3a; }
.notice { padding: 10px 12px; border-radius: 8px; font-size: 13px; margin-top: 12px; }
.notice.error { background: #fdeaea; color: #dc2626; }
.notice.warn { background: #fff7e6; color: #b45309; }
.notice a { color: inherit; text-decoration: underline; }
.back { display: inline-block; margin-top: 6px; font-size: 12px; color: #2563eb; text-decoration: none; }
.back:hover { text-decoration: underline; }
header code { font-family: Consolas, "Courier New", monospace; color: #1e2a3a; }
.meta { margin-top: 12px; font-size: 12px; color: #8492a6; }
@media (max-width: 900px) { .grid { grid-template-columns: 1fr; } }
</style>
