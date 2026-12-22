<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { compareSubmission, loadComparisonTarget, type DiffReport, type SubmissionTarget } from './api'

const props = defineProps<{ target: SubmissionTarget }>()
const details = ref<Awaited<ReturnType<typeof loadComparisonTarget>>>()
const report = ref<DiffReport>()
const busy = ref(false)
const error = ref('')
// The workbench mounts a new instance whenever the selected version or file changes.
const controller = new AbortController()
onBeforeUnmount(() => controller.abort())

async function load() {
  busy.value = true
  error.value = ''
  report.value = undefined
  try {
    if (!details.value) {
      details.value = await loadComparisonTarget(props.target, controller.signal)
    } else {
      report.value = await compareSubmission(props.target, details.value.referenceId, controller.signal)
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : '暂时无法加载，请重试。'
  } finally {
    busy.value = false
  }
}

function lineClass(line: string, index: number) {
  if (index < 2 || line.startsWith('@@')) return 'header'
  if (line.startsWith('+')) return 'added'
  if (line.startsWith('-')) return 'removed'
}
void load()
</script>

<template>
  <section class="comparison" aria-label="作业参考对比">
    <div class="heading">
      <strong>作业评审</strong>
      <RouterLink :to="{ query: {} }">返回粘贴评审</RouterLink>
    </div>
    <template v-if="details">
      <h2>{{ details.title }}</h2>
      <p>学生 <code>{{ details.studentId }}</code> · 第 {{ details.revision }} 版 · <code>{{ details.name }}</code></p>
      <div class="actions">
        <slot />
        <button type="button" class="compare-reference" :disabled="busy" @click="load">对比参考实现</button>
      </div>
      <p>以参考实现为起点，查看学生删掉和新增的代码行。差异不代表错误，也不会改变成绩。</p>
    </template>
    <p v-if="busy" role="status">{{ details ? '正在比较…' : '正在读取作业信息…' }}</p>
    <div v-else-if="error" role="alert">
      {{ error }}
      <button v-if="!details" type="button" @click="load">重新读取</button>
    </div>
    <div v-else-if="report">
      <p role="status">{{ report.summary }}</p>
      <template v-if="report.status === 'completed'">
        <p v-if="!report.diff.length">两份代码没有行差异。</p>
        <template v-else>
          <p class="legend">− 参考中删除的行　+ 学生新增的行</p>
          <p v-if="report.truncated">只展示前 1000 行差异详情，增删数按全文统计。</p>
          <pre tabindex="0" aria-label="参考实现与学生代码的差异"><span
            v-for="(line, index) in report.diff" :key="index" :class="lineClass(line, index)"
          >{{ line }}</span></pre>
        </template>
      </template>
    </div>
  </section>
</template>

<style scoped>
.comparison { min-width: 0; padding: 21px; font-size: 14px; overflow-wrap: anywhere; }
.heading, .actions { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; }
.heading { justify-content: space-between; }
h2 { font-size: 18px; margin: 24px 0 4px; }
p { line-height: 1.6; color: #49566b; }
a, .legend { color: #413597; }
button { padding: 10px 14px; min-height: 44px; border: 1px solid #6355bb; border-radius: 9px; color: #413597; background: #f0efff; cursor: pointer; }
button:disabled { cursor: wait; opacity: .6; }
[role="alert"] { color: #a83228; }
pre { max-height: 48vh; overflow: auto; border: 1px solid #dde3ed; border-radius: 8px; font: 13px/1.7 Consolas, monospace; }
pre span { display: block; min-width: 100%; width: max-content; padding-inline: 10px; box-sizing: border-box; }
.header { color: #48567c; background: #f3f5fa; }
.added { color: #145b3c; background: #e3f6eb; }
.removed { color: #8e292c; background: #ffeded; }
</style>
