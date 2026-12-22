<script setup lang="ts">
import { computed, inject, reactive, ref, watch } from 'vue'
import { RouterLink, routeLocationKey } from 'vue-router'
import { currentActor } from '../platform'
import SubmissionDiff from './SubmissionDiff.vue'
import ReviewSubmissionPicker from './ReviewSubmissionPicker.vue'
import { fetchReview, reviewSource, reviewSubmission, type Review, type ReviewLanguage } from './api'

const props = defineProps<{ authenticated?: boolean; embedded?: boolean }>()
const route = inject(routeLocationKey, null)
const hasSelection = computed(() => props.authenticated && route &&
  ('submission_id' in route.query || 'file_id' in route.query))
const mayReview = computed(() => currentActor.value?.role_id === 'teacher' &&
  currentActor.value.permissions.includes('grade.write'))
const target = computed(() => {
  if (!hasSelection.value || !route || !mayReview.value) return null
  const { submission_id, file_id } = route.query
  if (typeof submission_id !== 'string' || typeof file_id !== 'string') return null
  if (![submission_id, file_id].every(id => /^[A-Za-z0-9_-]+$/.test(id))) return null
  return { submission_id, file_id }
})
const lookupId = ref('')
const editor = ref<HTMLTextAreaElement | null>(null)
const language = ref<ReviewLanguage>('python')
const languageDetails = {
  python: { filename: 'submission.py', checks: '括号 · 语法 · 未定义名称 · 裸 except' },
  c: { filename: 'submission.c', checks: '语法 · 括号或分号缺失 · 超长行' },
  java: { filename: 'Submission.java', checks: '语法 · 括号或分号缺失 · 超长行' },
}
const drafts = reactive<Record<ReviewLanguage, string>>({
  python: 'def binarize(pixel):\n    return 255 if pixel >= threshold else 0\n',
  c: 'int main(void) {\n    return 0\n}\n',
  java: 'class Submission {\n    int threshold = 128\n}\n',
})
const details = computed(() => languageDetails[language.value])
const source = computed({
  get: () => drafts[language.value],
  set: (value: string) => { drafts[language.value] = value },
})
const loading = ref(false)
const error = ref('')
type ReviewedCode = { source: string; language: ReviewLanguage }
const displayedReview = ref<{ report: Review; code: ReviewedCode | null } | null>(null)
const result = computed(() => displayedReview.value?.report ?? null)
const reviewedCode = computed(() => displayedReview.value?.code ?? null)
const isStale = computed(() => {
  const code = reviewedCode.value
  return code !== null && (code.source !== source.value || code.language !== language.value)
})
const editorLines = computed(() => source.value.split('\n'))
const count = computed(() => result.value?.findings.length ?? 0)
const copyFeedback = ref('')
const copying = ref(false)

async function copyReviewId() {
  const report = result.value
  if (!report || isStale.value || copying.value) return
  copying.value = true
  copyFeedback.value = ''
  try {
    await navigator.clipboard.writeText(report.review_id)
    if (result.value === report) copyFeedback.value = '已复制评审编号'
  } catch {
    if (result.value === report) copyFeedback.value = '无法自动复制，请选中编号后手动复制。'
  } finally {
    if (result.value === report) copying.value = false
  }
}

watch(target, () => {
  displayedReview.value = null
  error.value = ''
  loading.value = false
})

async function loadResult(action: () => Promise<Review>, code: ReviewedCode | null = null) {
  if (loading.value) return
  const selected = target.value
  loading.value = true
  error.value = ''
  displayedReview.value = null
  copying.value = false
  copyFeedback.value = ''
  try {
    const report = await action()
    if (selected === target.value) displayedReview.value = { report, code }
  } catch (e) {
    if (selected === target.value) error.value = e instanceof Error ? e.message : '无法连接评审服务'
  } finally {
    if (selected === target.value) loading.value = false
  }
}

function review() {
  const selected = target.value
  if (selected) return void loadResult(() => reviewSubmission(selected))
  const code = { source: source.value, language: language.value }
  void loadResult(() => reviewSource(code.source, props.authenticated, code.language), code)
}

function clearError() {
  error.value = ''
}

function canLocateLine(line: number) {
  return reviewedCode.value !== null && !isStale.value
    && Number.isInteger(line) && line >= 1 && line <= editorLines.value.length
}

function lineLabel(start: number, end = start) {
  return end > start ? '第 ' + start + '–' + end + ' 行' : '第 ' + start + ' 行'
}

function locateLine(line: number) {
  const input = editor.value
  if (!input || !canLocateLine(line)) return
  const lines = editorLines.value
  let start = 0
  for (let i = 0; i < line - 1; i++) start += lines[i].length + 1

  input.focus({ preventScroll: true })
  input.setSelectionRange(start, start + lines[line - 1].length)
  // The editor does not wrap code, so each source line occupies one visual row.
  const style = getComputedStyle(input)
  const rowTop = parseFloat(style.paddingTop) + (line - 1) * parseFloat(style.lineHeight)
  input.scrollTop = Math.max(0, rowTop - input.clientHeight / 3)
  input.scrollLeft = 0
  input.scrollIntoView({ block: 'nearest', inline: 'nearest' })
}

function restoreReview() {
  const id = lookupId.value.trim()
  if (id) void loadResult(() => fetchReview(id))
}
</script>

<template>
  <div :class="embedded ? 'embedded-review' : 'shell'">
    <aside v-if="!embedded" class="rail"><div class="brand">知</div><div class="rail-icon active">⌘</div><div class="rail-icon">▤</div><div class="rail-icon">⚙</div><div class="avatar">助</div></aside>
    <component :is="embedded ? 'section' : 'main'">
      <header v-if="!embedded"><div><div class="eyebrow">TEACHING ASSISTANT / TASK 07</div><h1>代码智能评审</h1><p>静态建议与代码变化检查 · 学生代码不会在此运行</p></div><RouterLink v-if="authenticated" class="badge" to="/">返回首页</RouterLink><span v-else class="badge">本地演示</span></header>
      <ReviewSubmissionPicker v-if="authenticated && mayReview" :key="currentActor?.user_id" />
      <div v-if="hasSelection && !target" class="notice error" role="alert">
        {{ mayReview ? '作业链接不完整，请从批改页重新选择版本和文件。' : '当前账号无权评审作业。' }}
        <RouterLink :to="{ query: {} }">返回粘贴评审</RouterLink>
      </div>
      <section v-if="!hasSelection && !embedded" class="stats"><article><span>评审模式</span><b>静态分析</b><small>不执行学生提交</small></article><article><span>检查维度</span><b>{{ details.checks }}</b><small>按所选语言检查</small></article><article><span>评审范围</span><b>本地检查</b><small>源码不发送给外部模型</small></article></section>
      <form v-if="authenticated && !hasSelection" class="review-lookup" @submit.prevent="restoreReview">
        <label for="review-id">按编号找回评审</label>
        <div class="review-lookup-controls">
          <input id="review-id" v-model="lookupId" type="text" required placeholder="粘贴评审编号" />
          <button type="submit" :disabled="loading || !lookupId.trim()">查询</button>
        </div>
      </form>
      <section v-if="!hasSelection || target" class="workspace">
        <SubmissionDiff v-if="target" :key="target.submission_id + '/' + target.file_id" class="panel" :target="target">
          <button type="button" :disabled="loading" @click="review">{{ loading ? '分析中…' : '静态评审' }}</button>
        </SubmissionDiff>
        <div v-else class="panel editor">
          <div class="panel-head">
            <div><strong>提交代码</strong><small>{{ details.filename }}</small></div>
            <label class="review-language">
              代码语言
              <select v-model="language" :disabled="loading" @change="clearError">
                <option value="python">Python</option>
                <option value="c">C</option>
                <option value="java">Java</option>
              </select>
            </label>
          </div>
          <textarea ref="editor" v-model="source" :readonly="loading" wrap="off" spellcheck="false" aria-label="待评审代码" @input="clearError"></textarea>
          <div class="editor-foot">
            <span>静态检查不会运行代码</span>
            <button type="button" :disabled="loading" @click="review">{{ loading ? '分析中…' : '开始评审' }}</button>
          </div>
        </div>
        <div class="panel result"><div class="panel-head"><div><strong>评审结果</strong><small>仅供教学参考，由教师确认</small></div><span v-if="result && !isStale" class="count">{{ count }} 条</span></div>
          <div v-if="loading" class="notice" role="status">正在读取评审结果…</div>
          <div v-else-if="error" class="notice error" role="alert">{{ error }}</div>
          <div v-else-if="isStale" class="notice review-stale" role="status">
            <strong>代码或语言已修改。</strong> 请重新开始评审，查看当前版本的建议。
          </div>
          <div v-else-if="!result" class="empty"><div class="spark">✦</div><b>等待开始评审</b><span>{{ target ? '点击“静态评审”检查选中的文件。' : '提交代码后，建议会显示在这里。' }}</span></div>
          <div v-else class="findings">
            <div class="summary" role="status">{{ result.summary }} · 规则版本 {{ result.rule_version }}</div>
            <div v-if="authenticated" class="review-record-id">
              <span>评审编号</span>
              <code>{{ result.review_id }}</code>
              <button type="button" class="review-copy" :disabled="copying" @click="copyReviewId">
                {{ copying ? '复制中…' : '复制编号' }}
              </button>
              <span role="status">{{ copyFeedback }}</span>
            </div>
            <p v-if="result.submission_id && result.file_id" class="review-location-note">
              作业提交 <code>{{ result.submission_id }}</code> · 文件 <code>{{ result.file_id }}</code><br>
              行号对应这次提交的原文件。
              <RouterLink
                v-if="!target && mayReview"
                :to="{ query: { submission_id: result.submission_id, file_id: result.file_id } }"
              >打开作业对比</RouterLink>
            </p>
            <p v-else-if="!reviewedCode" class="review-location-note">历史评审未保存源码，行号仅供参考。</p>
            <p v-else-if="count" class="review-location-note">点击行号可跳到编辑框中的对应代码。</p>
            <article v-for="finding in result.findings" :key="finding.id" class="finding">
              <div class="finding-top">
                <span :class="['severity', finding.severity]">
                  {{ finding.category === 'style' ? '代码风格' : '潜在正确性问题' }}
                </span>
                <span class="finding-location">
                  <span>{{ finding.file }}</span>
                  <button
                    v-if="canLocateLine(finding.line_start)"
                    type="button"
                    class="review-line-link"
                    :aria-label="lineLabel(finding.line_start, finding.line_end) + '，跳到起始行'"
                    @click="locateLine(finding.line_start)"
                  >
                    {{ lineLabel(finding.line_start, finding.line_end) }}
                  </button>
                  <span v-else>{{ lineLabel(finding.line_start, finding.line_end) }}</span>
                </span>
              </div>
              <b>{{ finding.title }}</b>
              <p>{{ finding.description }}</p>
              <small>{{ finding.suggestion }}</small>
            </article>
            <div v-if="!count" class="notice">当前规则未发现建议。静态检查不能判断算法的运行结果。</div>
          </div>
        </div>
      </section>
      <footer>助教工作台 <span>·</span> 代码仅用于静态文本检查，不会发送给外部模型或执行</footer>
    </component>
  </div>
</template>

<style scoped src="./review.css"></style>
<style scoped>
.review-lookup { display: grid; gap: 6px; margin-bottom: 16px; }
.review-lookup label { font-size: 14px; font-weight: 600; }
.review-lookup-controls { display: flex; flex-wrap: wrap; gap: 8px; }
.review-lookup input { font: inherit; width: min(340px, 100%); border: 1px solid #767d8b; border-radius: 8px; padding: 8px; }
.review-lookup input:focus-visible { outline: 2px solid #4b3cb0; outline-offset: 2px; }
.review-record-id { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 13px; }
.review-record-id code { user-select: all; overflow-wrap: anywhere; }
.review-record-id [role="status"] { color: #49566b; }
.review-language { color: #34425a; font-size: .75rem; }
.review-language select { min-height: 44px; margin-inline-start: 4px; border: 1px solid #767d8b; border-radius: 8px; background: #fff; color: inherit; font: inherit; padding-inline: 6px; }
.review-language select:focus-visible, .editor textarea:focus-visible { outline: 2px solid #4b3cb0; outline-offset: -2px; }
.editor textarea { white-space: pre; }
.review-location-note { overflow-wrap: anywhere; color: #49566b; font-size: .8125rem; }
.review-stale { margin: 16px; }
.finding-top { align-items: center; flex-wrap: wrap; gap: 8px; }
.finding-location { display: inline-flex; align-items: center; flex-wrap: wrap; gap: 6px; color: #49566b; }
.review-copy, .review-line-link {
  min-height: 44px;
  padding: 6px 8px;
  background: #f0efff;
  color: #3d329b;
  font-size: .8125rem;
}
.review-line-link { text-decoration: underline; text-underline-offset: 3px; }
.review-copy:hover, .review-line-link:hover { background: #e4e0ff; }
.review-copy:focus-visible, .review-line-link:focus-visible { outline: 2px solid #4b3cb0; outline-offset: 2px; }
</style>
