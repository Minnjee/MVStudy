<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Actor } from '../platform'
import { assistantFailure, classSummary } from './api'

const props = defineProps<{ actor: Actor }>()
const classes = computed(() => props.actor.classes.filter(c => c.relation === 'teacher'))
const admin = props.actor.role_id === 'admin'
const requestedId = ref('')
const id = ref(admin ? '' : classes.value[0]?.class_id || '')
const days = ref(7)
const busy = ref(false)
const error = ref('')
const snapshot = ref<Awaited<ReturnType<typeof classSummary>>>()
const percent = (rate: number | null) => rate == null ? '暂无数据' : (rate * 100).toLocaleString('zh-CN', { maximumFractionDigits: 1 }) + '%'
const period = ref('')
const revision = ref(0)

function reload() {
  if (admin && requestedId.value !== id.value) id.value = requestedId.value
  else revision.value++
}

watch([id, days, revision], async ([selected, span], _, cleanup) => {
  const controller = new AbortController()
  cleanup(() => controller.abort())
  const { signal } = controller
  snapshot.value = undefined
  error.value = ''
  busy.value = false
  if (!selected) return
  const to = new Date()
  const from = new Date(to.getTime() - span * 86400000)
  period.value = from.toLocaleString() + ' 至 ' + to.toLocaleString()
  busy.value = true
  try {
    const data = await classSummary(selected, from, to, signal)
    if (data.class_id !== selected) throw new Error('返回的班级与选择不一致。')
    if (!signal.aborted) snapshot.value = data
  } catch (e) {
    if (!signal.aborted) error.value = assistantFailure(e, '学情读取失败。')
  } finally {
    if (!signal.aborted) busy.value = false
  }
}, { immediate: true })
</script>

<template>
  <section class="study-card">
    <h2>班级学习情况</h2>
    <p v-if="!admin && !classes.length">暂无任教班级。</p>
    <template v-else>
      <form class="study-controls" @submit.prevent="reload">
        <label>班级
          <input v-if="admin" id="stats-class" v-model.trim="requestedId" placeholder="输入班级编号" @input="id = ''" required/>
          <select v-else id="stats-class" v-model="id">
            <option v-for="c in classes" :key="c.class_id" :value="c.class_id">{{ c.class_id }}</option>
          </select>
        </label>
        <label>统计区间
          <select v-model="days"><option :value="7">近 7 天</option><option :value="30">近 30 天</option></select>
        </label>
        <button class="study-action" :disabled="busy || !(admin ? requestedId : id)">刷新数据</button>
      </form>
      <p v-if="busy" role="status">正在读取班级学情…</p>
      <p v-else-if="error" role="alert">{{ error }}</p>
      <template v-else-if="snapshot">
        <p>{{ snapshot.class_id }} · {{ period }}</p>
        <div class="study-columns">
          <div class="study-metric">实验任务完成率 <strong>{{ percent(snapshot.completion_rate) }}</strong>
            已交 {{ snapshot.submitted_pairs }} / 应交 {{ snapshot.assigned_pairs }}
          </div>
          <div class="study-metric">运行成功率 <strong>{{ percent(snapshot.run_success_rate) }}</strong>仅统计已结束的运行</div>
        </div>
        <h3>高频问题</h3>
        <ul v-if="snapshot.top_topics.length">
          <li v-for="row in snapshot.top_topics" :key="row.topic">{{ row.topic }} · {{ row.count }} 次</li>
        </ul>
        <p v-else>暂无数据</p>
        <p>数据截止至 {{ new Date(snapshot.as_of).toLocaleString() }}</p>
      </template>
      <p v-else>请输入要查询的班级编号。</p>
    </template>
  </section>
</template>
