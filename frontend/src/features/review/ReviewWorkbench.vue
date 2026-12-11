<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { fetchReview, reviewSource, type Review, type ReviewLanguage } from './api'

const props = defineProps<{ authenticated?: boolean }>()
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

async function loadResult(action: () => Promise<Review>, code: ReviewedCode | null = null) {
  if (loading.value) return
  loading.value = true
  error.value = ''
  displayedReview.value = null
  try {
    displayedReview.value = { report: await action(), code }
  } catch (e) {
    error.value = e instanceof Error ? e.message : '无法连接评审服务'
  } finally {
    loading.value = false
  }
}

function review() {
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
  <div class="shell">
    <aside class="rail"><div class="brand">知</div><div class="rail-icon active">⌘</div><div class="rail-icon">▤</div><div class="rail-icon">⚙</div><div class="avatar">助</div></aside>
    <main>
      <header><div><div class="eyebrow">TEACHING ASSISTANT / TASK 07</div><h1>代码智能评审</h1><p>静态建议与代码变化检查 · 学生代码不会在此运行</p></div><RouterLink v-if="authenticated" class="badge" to="/">返回首页</RouterLink><span v-else class="badge">本地演示</span></header>
      <section class="stats"><article><span>评审模式</span><b>静态分析</b><small>不执行学生提交</small></article><article><span>检查维度</span><b>{{ details.checks }}</b><small>按所选语言检查</small></article><article><span>算法工具</span><b>接口待接入</b><small>仅允许预封装教学算法</small></article></section>
      <form v-if="authenticated" class="review-lookup" @submit.prevent="restoreReview">
        <label for="review-id">按编号找回评审</label>
        <div class="review-lookup-controls">
          <input id="review-id" v-model="lookupId" type="text" required placeholder="粘贴评审编号" />
          <button type="submit" :disabled="loading || !lookupId.trim()">查询</button>
        </div>
      </form>
      <section class="workspace">
        <div class="panel editor">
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
          <div v-else-if="!result" class="empty"><div class="spark">✦</div><b>等待开始评审</b><span>提交代码后，建议会显示在这里。</span></div>
          <div v-else class="findings">
            <div class="summary" role="status">{{ result.summary }} · 规则版本 {{ result.rule_version }}</div>
            <p v-if="authenticated" class="review-record-id">评审编号：<code>{{ result.review_id }}</code></p>
            <p v-if="!reviewedCode" class="review-location-note">历史评审未保存源码，行号仅供参考。</p>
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
    </main>
  </div>
</template>

<style scoped src="./review.css"></style>
<style scoped>
.review-lookup { display: grid; gap: 6px; margin-bottom: 16px; }
.review-lookup label { font-size: 14px; font-weight: 600; }
.review-lookup-controls { display: flex; flex-wrap: wrap; gap: 8px; }
.review-lookup input { font: inherit; width: min(340px, 100%); border: 1px solid #767d8b; border-radius: 8px; padding: 8px; }
.review-lookup input:focus-visible { outline: 2px solid #4b3cb0; outline-offset: 2px; }
.review-record-id { font-size: 13px; overflow-wrap: anywhere; }
.review-language { color: #34425a; font-size: .75rem; }
.review-language select { min-height: 44px; margin-inline-start: 4px; border: 1px solid #767d8b; border-radius: 8px; background: #fff; color: inherit; font: inherit; padding-inline: 6px; }
.review-language select:focus-visible, .editor textarea:focus-visible { outline: 2px solid #4b3cb0; outline-offset: -2px; }
.editor textarea { white-space: pre; }
.review-location-note { color: #49566b; font-size: .8125rem; }
.review-stale { margin: 16px; }
.finding-top { align-items: center; flex-wrap: wrap; gap: 8px; }
.finding-location { display: inline-flex; align-items: center; flex-wrap: wrap; gap: 6px; color: #49566b; }
.review-line-link {
  min-height: 44px;
  padding: 6px 8px;
  background: #f0efff;
  color: #3d329b;
  font-size: .8125rem;
  text-decoration: underline;
  text-underline-offset: 3px;
}
.review-line-link:hover { background: #e4e0ff; }
.review-line-link:focus-visible { outline: 2px solid #4b3cb0; outline-offset: 2px; }
</style>
