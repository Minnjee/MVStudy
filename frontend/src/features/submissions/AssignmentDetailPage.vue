<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useRoute } from "vue-router";
import {
  downloadAttachment, getAssignment, getGrade, gradeLabel, inspectFile, listSubmissions, readableTime,
  submitAssignment, uploadFile, type Assignment, type AttachmentReport, type Grade, type Submission,
} from "./api";
import "./assignments.css";

type SelectedFile = { file: File; report?: AttachmentReport; fileId?: string; error?: string };
const route = useRoute();
const assignment = ref<Assignment>();
const versions = ref<Submission[]>([]);
const activeVersion = ref<Submission>();
const grade = ref<Grade>();
const gradeStatus = ref("");
const taskStatus = ref("");
const historyStatus = ref("");
const formMessage = ref("");
const formError = ref("");
const downloadError = ref("");
const note = ref("");
const selected = ref<SelectedFile[]>([]);
const submitting = ref(false);
const now = ref(Date.now());
const deadlineTimer = setInterval(() => { now.value = Date.now(); }, 1000);
let context = new AbortController();
let selection: AbortController | undefined;
let gradeRequest: AbortController | undefined;

const expired = computed(() => assignment.value !== undefined && now.value >= Date.parse(assignment.value.due_at));
const canSubmit = computed(() => !submitting.value && !expired.value && selected.value.length > 0
  && selected.value.every((item) => item.report && !item.error));

function errorMessage(reason: unknown) {
  return reason instanceof Error ? reason.message : "操作失败，请重试。";
}

async function selectVersion(version: Submission) {
  gradeRequest?.abort();
  const controller = new AbortController();
  gradeRequest = controller;
  activeVersion.value = version;
  grade.value = undefined;
  gradeStatus.value = "正在读取成绩…";
  downloadError.value = "";
  try {
    const result = await getGrade(version.submission_id, controller.signal);
    if (!controller.signal.aborted) {
      grade.value = result;
      gradeStatus.value = "";
    }
  } catch (reason) {
    if (!controller.signal.aborted) gradeStatus.value = errorMessage(reason);
  }
}

async function refreshHistory(id: string, signal: AbortSignal) {
  historyStatus.value = "正在读取提交记录…";
  try {
    const result = await listSubmissions(id, signal);
    if (signal.aborted) return;
    versions.value = result.items;
    historyStatus.value = result.items.length ? "" : "暂无提交记录。";
    if (result.items[0]) void selectVersion(result.items[0]);
  } catch (reason) {
    if (!signal.aborted) historyStatus.value = errorMessage(reason);
  }
}

watch(() => route.params.assignmentId, async (id) => {
  context.abort();
  selection?.abort();
  gradeRequest?.abort();
  context = new AbortController();
  const { signal } = context;
  assignment.value = undefined;
  versions.value = [];
  activeVersion.value = undefined;
  grade.value = undefined;
  submitting.value = false;
  note.value = "";
  selected.value = [];
  formMessage.value = "";
  formError.value = "";
  if (typeof id !== "string") return;
  taskStatus.value = "正在加载任务…";
  try {
    const task = await getAssignment(id, signal);
    if (signal.aborted) return;
    assignment.value = task;
    taskStatus.value = "";
    await refreshHistory(id, signal);
  } catch (reason) {
    if (!signal.aborted) taskStatus.value = errorMessage(reason);
  }
}, { immediate: true });

async function changeFiles(event: Event) {
  const input = event.target as HTMLInputElement;
  const files = Array.from(input.files ?? []);
  input.value = "";
  if (!files.length) return;
  selection?.abort();
  selected.value = [];
  formMessage.value = "";
  formError.value = "";
  if (files.length > 10 || files.reduce((total, file) => total + file.size, 0) > 20 * 1024 ** 2) {
    formError.value = "每次最多选择 10 个附件，总大小不超过 20 MiB。";
    return;
  }
  const controller = new AbortController();
  selection = controller;
  selected.value = files.map((file) => ({ file }));
  for (const item of selected.value) {
    try {
      const report = await inspectFile(item.file, controller.signal);
      if (controller.signal.aborted) return;
      item.report = report;
      if (report.kind === "other") item.error = "请选择源码、ZIP 或结果图。";
    } catch (reason) {
      if (controller.signal.aborted) return;
      item.error = errorMessage(reason);
    }
  }
}

async function submit() {
  if (!assignment.value || !canSubmit.value) return;
  const id = assignment.value.assignment_id;
  const { signal } = context;
  submitting.value = true;
  formMessage.value = "正在上传并提交…";
  formError.value = "";
  try {
    const files = [];
    for (const item of selected.value) {
      const kind = item.report?.kind;
      if (!kind || kind === "other") throw new Error("附件预检尚未通过。");
      item.fileId ??= (await uploadFile(item.file, signal)).file_id;
      files.push({ file_id: item.fileId, kind });
    }
    const saved = await submitAssignment(id, files, note.value, signal);
    if (signal.aborted) return;
    selected.value = [];
    note.value = "";
    formMessage.value = `提交成功 · 第 ${saved.revision} 版`;
    await refreshHistory(id, signal);
  } catch (reason) {
    if (!signal.aborted) {
      formMessage.value = "";
      formError.value = errorMessage(reason);
    }
  } finally {
    if (!signal.aborted) submitting.value = false;
  }
}

async function download(file: Submission["files"][number]) {
  if (!activeVersion.value) return;
  downloadError.value = "";
  const { signal } = context;
  try {
    await downloadAttachment(activeVersion.value.submission_id, file.file_id, file.name, signal);
  } catch (reason) {
    if (!signal.aborted) downloadError.value = errorMessage(reason);
  }
}

onBeforeUnmount(() => {
  clearInterval(deadlineTimer);
  context.abort();
  selection?.abort();
  gradeRequest?.abort();
});
</script>

<template>
  <main class="assignments">
    <RouterLink :to="{ name: 'student-assignments' }">返回我的任务</RouterLink>
    <p v-if="taskStatus" role="status">{{ taskStatus }}</p>
    <template v-if="assignment">
      <h1>{{ assignment.title }}</h1>
      <p>截止 <time :datetime="assignment.due_at">{{ readableTime(assignment.due_at) }}</time></p>
      <p class="assignment-prewrap">{{ assignment.instructions }}</p>
      <section class="assignment-card">
        <h2>提交作业</h2>
        <p v-if="expired">截止时间已过。下方仍可查阅提交记录。</p>
        <form v-else @submit.prevent="submit">
          <label for="task-files">选择源码、ZIP 或结果图</label>
          <input id="task-files" type="file" multiple :disabled="submitting" @change="changeFiles" />
          <ul v-if="selected.length" class="assignment-list">
            <li v-for="(item, index) in selected" :key="index">
              <strong>{{ item.file.name }}</strong>
              <span v-if="item.error" class="assignment-error"> · {{ item.error }}</span>
              <span v-else-if="!item.report"> · 正在预检…</span>
              <template v-else>
                <span v-if="item.report.reviewable"> · 可评审</span>
                <span v-else> · 可提交为附件</span>
                <ul v-if="item.report.members.length">
                  <li v-for="member in item.report.members" :key="member.name">
                    {{ member.name }} · {{ member.reviewable ? "可评审" : "随原包保留" }}
                  </li>
                </ul>
              </template>
            </li>
          </ul>
          <button v-if="selected.length" type="button" :disabled="submitting" @click="selection?.abort(); selected = []">清空附件</button>
          <label for="task-note">提交说明</label>
          <textarea id="task-note" v-model="note" rows="3" maxlength="4000" :disabled="submitting" />
          <button type="submit" :disabled="!canSubmit">正式提交</button>
        </form>
        <p v-if="formMessage" role="status">{{ formMessage }}</p>
        <p v-if="formError" role="alert" class="assignment-error">{{ formError }}</p>
      </section>
      <section class="assignment-card">
        <h2>提交记录与成绩</h2>
        <p v-if="historyStatus" role="status">{{ historyStatus }}</p>
        <ul v-if="versions.length" class="assignment-list assignment-versions">
          <li v-for="version in versions" :key="version.submission_id">
            <button type="button" :aria-pressed="activeVersion?.submission_id === version.submission_id" @click="selectVersion(version)">
              第 {{ version.revision }} 版 · {{ readableTime(version.submitted_at) }}
            </button>
          </li>
        </ul>
        <div v-if="activeVersion">
          <h3>第 {{ activeVersion.revision }} 版 · {{ grade ? gradeLabel(grade) : gradeStatus }}</h3>
          <p v-if="grade?.status === 'graded'" class="assignment-prewrap">{{ grade.comment || "无评语" }}</p>
          <p v-if="activeVersion.note" class="assignment-prewrap">{{ activeVersion.note }}</p>
          <ul>
            <li v-for="file in activeVersion.files" :key="file.file_id">
              <button type="button" @click="download(file)">{{ file.name }}</button>
              {{ file.parent_file_id ? "包内源码" : "" }}
            </li>
          </ul>
          <p v-if="downloadError" role="alert" class="assignment-error">{{ downloadError }}</p>
        </div>
      </section>
    </template>
  </main>
</template>
