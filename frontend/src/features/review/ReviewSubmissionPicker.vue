<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { RouterLink } from 'vue-router'
import {
  reviewAssignments, reviewRoster, reviewVersions,
  type ReviewAssignment, type ReviewStudent, type ReviewVersion,
} from './api'

const expanded = ref(false)
const assignments = ref<ReviewAssignment[]>([])
const roster = ref<ReviewStudent[]>([])
const versions = ref<ReviewVersion[]>([])
const assignment = ref('')
const student = ref('')
const version = ref('')
const file = ref('')
const files = computed(() => versions.value.find(item => item.submission_id === version.value)?.files ?? [])
const busy = ref(false)
const error = ref('')
let pending: AbortController | undefined
onBeforeUnmount(() => pending?.abort())

const hint = computed(() => {
  if (busy.value) return '正在读取作业信息…'
  if (!assignments.value.length) return '暂无可选作业。'
  if (assignment.value && !roster.value.some(row => row.submission_id)) return '本次作业暂无提交。'
  if (student.value && !versions.value.length) return '该学生暂无可见提交。'
  if (version.value && !files.value.length) return '这个版本没有可评审的源码，请选择其他版本。'
  return ''
})

async function loadChoices() {
  pending?.abort()
  pending = new AbortController()
  const { signal } = pending
  error.value = ''
  busy.value = true
  version.value = file.value = ''
  versions.value = []
  if (!student.value) roster.value = []
  try {
    if (!assignment.value) {
      const items = await reviewAssignments(signal)
      if (!signal.aborted) assignments.value = items
    } else if (!student.value) {
      const items = await reviewRoster(assignment.value, signal)
      if (!signal.aborted) roster.value = items
    } else {
      const items = await reviewVersions(assignment.value, student.value, signal)
      if (signal.aborted) return
      versions.value = items
      const selected = roster.value.find(row => row.student_id === student.value)?.submission_id
      version.value = items.find(item => item.submission_id === selected)?.submission_id ?? ''
    }
  } catch (e) {
    if (!signal.aborted) error.value = e instanceof Error ? e.message : '无法加载作业信息。'
  } finally {
    if (!signal.aborted) busy.value = false
  }
}

function toggle() {
  expanded.value = !expanded.value
  if (!expanded.value) {
    pending?.abort()
    return
  }
  assignment.value = student.value = ''
  assignments.value = []
  void loadChoices()
}
</script>

<template>
  <section class="picker" aria-label="选择作业源码">
    <button type="button" class="choose-submission" :aria-expanded="expanded" @click="toggle">
      {{ expanded ? '收起作业选择' : '从批改名单选择作业' }}
      <span aria-hidden="true">{{ expanded ? '−' : '+' }}</span>
    </button>
    <div v-if="expanded" class="choices">
      <label>作业
        <select id="review-assignment" v-model="assignment" :disabled="!assignments.length"
                @change="student = ''; loadChoices()">
          <option disabled value="">选择作业</option>
          <option v-for="item in assignments" :key="item.assignment_id" :value="item.assignment_id">
            {{ item.title }} · {{ item.class_id }} · {{ item.assignment_id }}
          </option>
        </select>
      </label>
      <label>学生编号
        <select id="review-student" v-model="student" :disabled="!roster.length" @change="loadChoices">
          <option disabled value="">选择学生</option>
          <option v-for="row in roster" :key="row.student_id" :value="row.student_id" :disabled="!row.submission_id">
            {{ row.student_id }} · {{ row.submission_id ? '第 ' + row.revision + ' 版' : '未交' }}
          </option>
        </select>
      </label>
      <label>提交版本
        <select id="review-version" v-model="version" :disabled="!versions.length" @change="file = ''">
          <option disabled value="">选择版本</option>
          <option v-for="item in versions" :key="item.submission_id" :value="item.submission_id">
            第 {{ item.revision }} 版
          </option>
        </select>
      </label>
      <label>源码文件
        <select id="review-file" v-model="file" :disabled="!files.length">
          <option disabled value="">选择源码</option>
          <option v-for="item in files" :key="item.file_id" :value="item.file_id">
            {{ item.name }} · {{ item.file_id }}
          </option>
        </select>
      </label>
      <RouterLink v-if="file" class="open-submission"
                  :to="{ query: { submission_id: version, file_id: file } }"
                  @click="expanded = false">打开评审</RouterLink>
      <button v-else type="button" disabled>打开评审</button>
      <div v-if="error" role="alert">
        {{ error }} <button type="button" class="picker-retry" @click="loadChoices">重试</button>
      </div>
      <div v-else-if="hint" role="status">{{ hint }}</div>
    </div>
  </section>
</template>

<style scoped>
.picker { margin-bottom: 18px; background: white; border: 1px solid #dde3ed; border-radius: 12px; }
button, .open-submission { border: 0; border-radius: 8px; font: inherit; font-size: 14px; font-weight: 600; min-height: 44px; padding: 0 16px; cursor: pointer; }
.choose-submission { display: flex; align-items: center; justify-content: space-between; width: 100%; background: transparent; color: #413597; }
.choose-submission span { font-size: 20px; }
.choices { display: flex; flex-wrap: wrap; align-items: end; gap: 12px; padding: 6px 16px 16px; font-size: 14px; color: #34425a; }
label { display: grid; flex: 1 1 145px; gap: 6px; min-width: 0; }
label:first-child, label:last-of-type { flex-basis: 210px; }
select { min-width: 0; width: 100%; height: 44px; border: 1px solid #8994aa; border-radius: 8px; color: inherit; background: white; padding: 0 8px; }
.open-submission { display: inline-flex; align-items: center; background: #5144b8; color: white; text-decoration: none; }
:disabled { cursor: default; color: #58637a; background: #f2f4f8; }
[role] { flex-basis: 100%; }
[role="alert"] { color: #a83228; }
:focus-visible { outline: 2px solid #4b3cb0; outline-offset: 2px; }
</style>
