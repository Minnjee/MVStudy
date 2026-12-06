<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { gradeLabel, getGrade, listAssignments, listSubmissions, readableTime, type Assignment } from "./api";
import "./assignments.css";

const tasks = ref<Assignment[]>([]);
const status = ref<Record<string, string>>({});
const loading = ref(true);
const error = ref("");
const controller = new AbortController();

onMounted(async () => {
  try {
    tasks.value = (await listAssignments(controller.signal)).items;
  } catch (reason) {
    if (!controller.signal.aborted) error.value = reason instanceof Error ? reason.message : "任务加载失败。";
  } finally {
    loading.value = false;
  }
  await Promise.all(tasks.value.map(async (task) => {
    const id = task.assignment_id;
    try {
      const latest = (await listSubmissions(id, controller.signal)).items[0];
      if (!latest) {
        status.value[id] = "未交";
        return;
      }
      status.value[id] = `第 ${latest.revision} 版 · 成绩读取中`;
      const grade = await getGrade(latest.submission_id, controller.signal);
      status.value[id] = `第 ${latest.revision} 版 · ${gradeLabel(grade)}`;
    } catch {
      if (!controller.signal.aborted) status.value[id] = status.value[id]?.replace("成绩读取中", "成绩暂不可用") ?? "进度暂不可用";
    }
  }));
});
onBeforeUnmount(() => controller.abort());
</script>

<template>
  <main class="assignments">
    <RouterLink to="/">返回首页</RouterLink>
    <h1>我的任务</h1>
    <p v-if="loading" role="status">正在加载任务…</p>
    <p v-else-if="error" class="assignment-error" role="alert">{{ error }}</p>
    <p v-else-if="!tasks.length">暂无分配给你的任务。</p>
    <ul v-else class="assignment-list">
      <li v-for="task in tasks" :key="task.assignment_id" class="assignment-card">
        <h2><RouterLink :to="{ name: 'student-assignment', params: { assignmentId: task.assignment_id } }">{{ task.title }}</RouterLink></h2>
        <p>截止 <time :datetime="task.due_at">{{ readableTime(task.due_at) }}</time></p>
        <p>{{ status[task.assignment_id] ?? "正在读取提交进度…" }}</p>
      </li>
    </ul>
  </main>
</template>
