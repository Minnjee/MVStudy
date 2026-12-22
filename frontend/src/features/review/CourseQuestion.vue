<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink } from 'vue-router'
import type { CaseListItem } from '../cases'
import { askCourse, assistantFailure } from './api'

const props = defineProps<{ course: CaseListItem }>()
const question = ref('')
const busy = ref(false)
const error = ref('')
const answer = ref<Awaited<ReturnType<typeof askCourse>>>()

async function ask() {
  if (!question.value.trim() || busy.value) return
  busy.value = true
  error.value = ''
  answer.value = undefined
  try {
    answer.value = await askCourse(props.course, question.value.trim())
  } catch (e) {
    error.value = assistantFailure(e, '问答服务暂不可用。')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="study-columns">
    <form class="study-card" @submit.prevent="ask">
      <h2><label for="course-question">你想了解什么？</label></h2>
      <p>从所选版本的课程资料中查找依据。</p>
      <textarea id="course-question" v-model="question" rows="6" required :readonly="busy"
                placeholder="例如，双阈值检测中的高阈值有什么作用？" @input="answer = undefined; error = ''"/>
      <button class="study-action" :disabled="!question.trim() || busy">{{ busy ? '查找中…' : '提交问题' }}</button>
    </form>
    <section class="study-card" aria-live="polite">
      <h2>回答与出处</h2>
      <p v-if="busy">正在查找课程资料…</p>
      <p v-else-if="error" role="alert">{{ error }}</p>
      <div v-else-if="answer">
        <p v-if="answer.status === 'insufficient_evidence'">依据不足，试试讲义里的关键词。</p>
        <p class="study-answer">{{ answer.answer }}</p>
        <ol v-if="answer.citations.length" aria-label="引用来源">
          <li v-for="(citation, index) in answer.citations" :key="index">
            {{ citation.material_id }} · {{ citation.locator }}
          </li>
        </ol>
        <RouterLink :to="'/cases/' + encodeURIComponent(course.case_id) + '/versions/' + course.version"
                    target="_blank" rel="noopener">查看第 {{ course.version }} 版课程材料 ↗</RouterLink>
      </div>
      <div v-else class="study-empty">
        <svg width="60" height="55" viewBox="0 0 60 55" fill="none" aria-hidden="true">
          <path d="M6 13q12-6 24 0 12-6 24 0v32q-12-6-24 0-12-6-24 0z" fill="#efedff" stroke="#8377de" stroke-width="2"/>
          <path d="M30 13v32M13 21h10m-10 6h7m17-6h10m-10 6h7" stroke="#8377de" stroke-width="2" stroke-linecap="round"/>
        </svg>
        提问后，这里会显示回答和对应的材料位置。
      </div>
    </section>
  </div>
</template>
