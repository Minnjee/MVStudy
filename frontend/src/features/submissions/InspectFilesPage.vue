<script setup lang="ts">
import { onBeforeUnmount, ref } from "vue";
import { inspectFile, type AttachmentReport } from "./api";

type Selection = { name: string; report?: AttachmentReport; error?: string };
const selections = ref<Selection[]>([]);
const reasons = {
  unsupported_type: "仅作为附件",
  source_too_large: "源码超过 512 KiB",
  unsupported_encoding: "需要 UTF-8 纯文本",
};
let inspection: AbortController | undefined;

async function selectFiles(event: Event) {
  const input = event.target as HTMLInputElement;
  const files = Array.from(input.files ?? []);
  input.value = "";
  if (!files.length) return;

  inspection?.abort();
  const current = new AbortController();
  inspection = current;
  selections.value = files.map(({ name }) => ({ name }));
  for (const [index, file] of files.entries()) {
    try {
      const report = await inspectFile(file, current.signal);
      if (current.signal.aborted) return;
      selections.value[index] = { name: file.name, report };
    } catch (error) {
      if (current.signal.aborted) return;
      selections.value[index] = {
        name: file.name,
        error: error instanceof Error ? error.message : "检查失败，请重新选择。",
      };
    }
  }
}

onBeforeUnmount(() => inspection?.abort());
</script>

<template>
  <main class="inspection">
    <RouterLink to="/">返回首页</RouterLink>
    <h1>作业附件预检</h1>
    <p>支持检查 Python、C、Java 源码、ZIP 包和结果图。每个附件最多 10 MiB，ZIP 最多 200 项、展开最多 50 MiB。</p>
    <p>预检完成后，附件仍处于待提交状态。</p>
    <label for="attachments">选择待提交附件</label>
    <input id="attachments" type="file" multiple @change="selectFiles" />

    <ul v-if="selections.length" class="attachments" aria-live="polite">
      <li v-for="(item, index) in selections" :key="index">
        <strong>{{ item.name }}</strong>
        <p v-if="item.error" class="error">{{ item.error }}</p>
        <template v-else-if="item.report">
          <p v-if="item.report.kind === 'archive'">原始 ZIP · {{ item.report.byte_size }} 字节</p>
          <p v-else-if="item.report.reviewable">可评审 · {{ item.report.language }} · UTF-8</p>
          <p v-else>{{ item.report.reason ? reasons[item.report.reason] : "" }}</p>
          <ul v-if="item.report.members.length">
            <li v-for="member in item.report.members" :key="member.name">
              {{ member.name }} ·
              {{ member.reviewable ? "可评审 · " + member.language + " · UTF-8" : member.reason && reasons[member.reason] }}
            </li>
          </ul>
          <p v-else-if="item.report.kind === 'archive'">ZIP 中没有文件。</p>
        </template>
        <p v-else>正在检查…</p>
      </li>
    </ul>
  </main>
</template>

<style scoped>
.inspection {
  max-width: 760px;
  margin: 0 auto;
  padding: 32px 24px;
}
input {
  display: block;
  margin-top: 8px;
  max-width: 100%;
}
.attachments {
  padding-left: 0;
  list-style: none;
  overflow-wrap: anywhere;
}
.attachments > li {
  background: white;
  border: 1px solid #e2e6ec;
  border-radius: 8px;
  padding: 14px 18px;
  margin: 12px 0;
}
.attachments p {
  margin: 6px 0;
}
.error {
  color: #a52621;
}
</style>
