<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { currentActor, roleLabel } from '../platform'
import { listCases, type CaseListItem } from '../cases'
import { assistantFailure, checkHealth } from './api'
import CourseQuestion from './CourseQuestion.vue'
import AssistantRun from './AssistantRun.vue'
import ClassAnalytics from './ClassAnalytics.vue'
import ReviewWorkbench from './ReviewWorkbench.vue'

const props = defineProps<{ teacherMode?: boolean }>()
const route = useRoute()
const actor = currentActor
const allowed = computed(() => actor.value && (!props.teacherMode || actor.value.role_id === 'teacher'))
const canRead = computed(() => actor.value?.permissions.includes('case.read'))
const canAnalyze = computed(() => !props.teacherMode && actor.value?.permissions.includes('analytics.read')
  && ['teacher', 'admin'].includes(actor.value.role_id))
const tools = [
  { key: 'ask', label: '课程问答', icon: 'M4 4h16v12H9l-5 4z M8 9h8 M8 12h4' },
  { key: 'run', label: '算法运行', icon: 'M6 4v16l13-8z' },
  { key: 'review', label: '代码评审', icon: 'M7 7l-5 5 5 5 M17 7l5 5-5 5 M14 4l-4 16' },
  { key: 'stats', label: '班级学情', icon: 'M4 4v16h16 M9 15v-4 M14 15V5 M19 15V8' },
] as const
type Tool = typeof tools[number]['key']
const active = ref<Tool>('ask')
const visited = ref(new Set<Tool>())
function open(key: Tool) {
  active.value = key
  visited.value.add(key)
}

const health = ref<'checking' | 'ok' | 'failed'>('checking')
async function probe() {
  health.value = 'checking'
  health.value = await checkHealth().catch(() => false) ? 'ok' : 'failed'
}

const courses = ref<CaseListItem[]>([])
const courseIndex = ref(0)
const course = computed(() => courses.value[courseIndex.value])
const loading = ref(false)
const error = ref('')
let generation = 0
async function loadCourses() {
  const token = ++generation
  loading.value = true
  error.value = ''
  try {
    const { items } = await listCases()
    if (token === generation) courses.value = items
  } catch (e) {
    if (token === generation) error.value = assistantFailure(e, '课程读取失败。')
  } finally {
    if (token === generation) loading.value = false
  }
}

watch([actor, () => props.teacherMode], () => {
  generation++
  courses.value = []
  courseIndex.value = 0
  visited.value.clear()
  open('submission_id' in route.query || 'file_id' in route.query ? 'review' : 'ask')
  if (!allowed.value) return
  void probe()
  if (canRead.value) void loadCourses()
}, { immediate: true })

watch(() => route.query, (next, prev) => {
  if ('submission_id' in next || 'file_id' in next || 'submission_id' in prev || 'file_id' in prev) open('review')
})
</script>

<template>
  <main class="study-assistant">
    <header class="study-top">
      <RouterLink to="/" aria-label="返回平台首页">
        <svg viewBox="0 0 32 32" width="32" height="32" aria-hidden="true">
          <rect width="32" height="32" rx="9" fill="#5546cc"/>
          <path d="M7 23V10l9 10 9-10v13" fill="none" stroke="white" stroke-width="3" stroke-linejoin="round"/>
        </svg> MVStudy
      </RouterLink>
      <div v-if="actor">{{ roleLabel(actor.role_id) }} · {{ actor.display_name }}</div>
      <RouterLink to="/">返回首页</RouterLink>
    </header>
    <div v-if="!allowed" class="study-card" role="alert">
      {{ actor ? '当前身份无权进入教师助教。' : '登录已失效，请重新登录。' }}
      <RouterLink :to="actor ? '/assistant' : '/login'">{{ actor ? '打开智能助教' : '去登录' }}</RouterLink>
    </div>
    <div v-else-if="actor" :key="actor.user_id + String(teacherMode)">
      <div class="study-title">
        <h1>{{ teacherMode ? '教师助教' : '智能助教' }}</h1>
        <button type="button" :class="['study-health', health]" :disabled="health === 'checking'"
                title="重新检查平台连接" aria-live="polite" @click="probe">
          {{ health === 'checking' ? '检查连接中…' : health === 'ok' ? '平台在线' : '连接失败 · 重试' }}
        </button>
      </div>
      <nav class="study-nav" aria-label="助教功能">
        <button v-for="tool in tools.filter(t => t.key !== 'stats' || canAnalyze)" :key="tool.key"
                type="button" :aria-pressed="active === tool.key" @click="open(tool.key)">
          <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor"
               stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">
            <path :d="tool.icon"/>
          </svg>{{ tool.label }}
        </button>
      </nav>
      <section v-show="active === 'ask' || active === 'run'" class="study-course">
        <p v-if="!canRead" role="alert">当前账号无权读取课程案例，请联系管理员。</p>
        <p v-else-if="loading" role="status">正在加载课程案例…</p>
        <p v-else-if="error || !course" role="status">{{ error || '暂无可用课程案例。' }}
          <button class="study-action" @click="loadCourses">重新加载</button>
        </p>
        <template v-else>
          <label class="study-picker">课程案例
            <select v-model="courseIndex">
              <option v-for="(item, index) in courses" :key="item.case_id + ':' + item.version" :value="index">
                {{ item.title }} · 第 {{ item.version }} 版
              </option>
            </select>
          </label>
          <CourseQuestion v-if="visited.has('ask')" v-show="active === 'ask'" :key="courseIndex" :course="course"/>
          <AssistantRun v-if="visited.has('run')" v-show="active === 'run'" :course="course"
                        :can-run="actor.permissions.includes('run.create')"/>
        </template>
      </section>
      <ReviewWorkbench v-if="visited.has('review')" v-show="active === 'review'" authenticated embedded/>
      <ClassAnalytics v-if="canAnalyze && active === 'stats'" :actor="actor"/>
    </div>
  </main>
</template>

<style src="./assistant.css"></style>
