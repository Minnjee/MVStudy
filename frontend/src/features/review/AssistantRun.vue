<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import type { CaseListItem } from '../cases'
import { fetchOutput, listAlgorithms, registerLocalImage, type Algorithm } from '../experiments'
import { assistantFailure, runTurn } from './api'

const props = defineProps<{ course: CaseListItem; canRun: boolean }>()
const algorithms = ref<Algorithm[]>([])
const index = ref(0)
const file = ref<File>()
const catalogError = ref('')
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const run = ref<Awaited<ReturnType<typeof runTurn>>>()
const source = ref('')
const status = { queued: '排队中', running: '运行中', succeeded: '已完成', failed: '运行失败' }
let disposed = false
onBeforeUnmount(() => { disposed = true })

watch([() => props.course, () => props.canRun], async ([course, allowed], _, cleanup) => {
  let stale = false
  cleanup(() => { stale = true })
  algorithms.value = []
  index.value = 0
  file.value = undefined
  catalogError.value = ''
  if (!allowed) return
  loading.value = true
  try {
    const result = await listAlgorithms(course.case_id, course.version)
    if (!stale) algorithms.value = result.items
  } catch (e) {
    if (!stale) catalogError.value = e instanceof Error ? e.message : '算法读取失败。'
  } finally {
    if (!stale) loading.value = false
  }
}, { immediate: true })

function choose(event: Event) {
  const input = event.target as HTMLInputElement
  const selected = input.files?.[0]
  file.value = undefined
  error.value = ''
  if (selected && !['image/png', 'image/jpeg'].includes(selected.type)) {
    input.value = ''
    error.value = '请上传 PNG 或 JPEG 图片。'
  } else file.value = selected
}

async function submit() {
  const algorithm = algorithms.value[index.value]
  const image = file.value
  const course = props.course
  if (busy.value || !image || !algorithm || !props.canRun) return
  busy.value = true
  error.value = ''
  run.value = undefined
  source.value = course.title + ' · 第 ' + course.version + ' 版 · ' + algorithm.name + ' · ' + image.name
  try {
    const { file_id } = await registerLocalImage(image)
    if (disposed || !props.canRun) return
    run.value = await runTurn({
      intent: 'run', case_id: course.case_id, version: course.version,
      algorithm_id: algorithm.algorithm_id, algorithm_version: algorithm.algorithm_version, input_file_id: file_id,
    })
  } catch (e) {
    error.value = assistantFailure(e, '提交失败，请先确认运行记录。')
  } finally {
    busy.value = false
  }
}

async function refresh() {
  if (!run.value || busy.value) return
  busy.value = true
  error.value = ''
  try {
    run.value = await runTurn({ intent: 'run_status', run_id: run.value.run_id })
  } catch (e) {
    error.value = assistantFailure(e, '进度查询失败。')
  } finally {
    busy.value = false
  }
}

async function download(id: string, label: string) {
  if (!run.value || busy.value) return
  busy.value = true
  error.value = ''
  try {
    const blob = await fetchOutput(run.value.run_id, id)
    if (disposed) return
    const link = document.createElement('a')
    link.href = URL.createObjectURL(blob)
    link.download = label
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 1000)
  } catch {
    error.value = '无法下载运行结果，请检查权限或稍后再试。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <p v-if="!canRun" role="alert">当前账号无权运行算法，请联系管理员开通实验权限。</p>
  <div v-else class="study-columns">
    <form class="study-card" @submit.prevent="submit">
      <h2>运行教学算法</h2>
      <p v-if="loading" role="status">正在加载算法…</p>
      <p v-else-if="catalogError" role="alert">{{ catalogError }}</p>
      <p v-else-if="!algorithms.length">此版本暂无可用算法，请切换课程案例。</p>
      <template v-else>
        <p>使用课程登记的默认参数，仅上传实验图片。</p>
        <label>选择算法
          <select v-model="index" :disabled="busy">
            <option v-for="(item, i) in algorithms" :key="i" :value="i">{{ item.name }} · v{{ item.algorithm_version }}</option>
          </select>
        </label>
        <label>输入图片（PNG / JPEG）
          <input type="file" accept="image/png,image/jpeg" :disabled="busy" @change="choose"/>
        </label>
        <button class="study-action" :disabled="busy || !file">运行算法</button>
      </template>
    </form>
    <section class="study-card" aria-live="polite">
      <h2>最近一次运行</h2>
      <p v-if="source">{{ source }}</p>
      <p v-if="busy">正在处理请求…</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <template v-if="run">
        <p>运行编号 <code>{{ run.run_id }}</code></p>
        <strong>{{ status[run.status] }}</strong>
        <p v-if="run.error" role="alert">{{ run.error.message }}</p>
        <button v-if="run.status === 'queued' || run.status === 'running'" type="button"
                class="study-action" :disabled="busy" @click="refresh">刷新进度</button>
        <button v-for="output in run.outputs" :key="output.file_id" type="button" class="study-action"
                :disabled="busy" @click="download(output.file_id, output.label)">下载{{ output.label }}</button>
      </template>
      <p v-else-if="!busy && !error" class="study-empty">提交实验后，可在这里查看运行编号和进度。</p>
    </section>
  </div>
</template>
