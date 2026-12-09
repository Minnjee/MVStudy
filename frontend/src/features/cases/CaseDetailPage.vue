<script setup lang="ts">
/**
 * C1 详情页：讲义章节 / notebook 单元格 / 习题纯文本 / 教师答案。
 *
 * 三条铁律，写错任何一条都是安全事故或线上故障：
 *
 * 1. **绝不用 `v-html`。** 材料是用户上传的内容，任何一份讲义里写个
 *    `<script>` 或 `<img onerror>` 都能偷走 token。全部走 `{{ }}` 与 `<pre>`，
 *    Vue 会转义，尖括号只会显示成文字。
 * 2. **不自己判断"能不能看"。** 学生看不到 answer，是因为后端 `visible_materials`
 *    没把它放进响应，不是因为这页藏了个 iframe 或者 CSS 隐藏。
 * 3. **一份材料坏了不能拖垮整页。** 每份材料单独请求、单独降级，
 *    用 `Promise.allSettled` 那种思路：谁的字节没了就只在那一块显示原因。
 */

import { computed, onUnmounted, reactive, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import {
  ApiError,
  readCase,
  readMaterial,
  type CaseDetail,
  type CaseMaterial,
  type MaterialContent,
} from "./api";

const KIND_LABELS: Record<string, string> = {
  lecture: "讲义",
  code: "代码",
  dataset: "数据",
  exercise: "习题",
  answer: "答案",
  reference: "参考实现",
  image: "图像",
  annotation: "标注",
  curve: "曲线",
};

const route = useRoute();
const router = useRouter();

const caseId = computed(() => String(route.params.caseId ?? ""));
/** URL 上的版本是字符串，`/versions/abc` 不该发一次注定 404 的请求。 */
const version = computed(() => {
  const parsed = Number(route.params.version);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : 0;
});

const detail = ref<CaseDetail | null>(null);
const contents = reactive<Record<string, MaterialContent | undefined>>({});
const failures = reactive<Record<string, string>>({});
const loadingIds = ref<string[]>([]);

const loading = ref(true);
const error = ref("");
const expired = ref(false);
/** 404 单独一种状态：链接贴错了还是案例被删了，说清楚比一句"加载失败"有用。 */
const missing = ref(false);

/**
 * 14 号票：只有绑定了算法的版本才有实验入口。
 * 阅读版（algorithms 为空）不显示按钮——不是隐藏，而是这个版本确实没有可运行的东西。
 */
const experimentPath = computed(
  () => `/cases/${caseId.value}/versions/${version.value}/experiments`,
);
const algorithmLabels = computed(() =>
  (detail.value?.algorithms ?? [])
    .map((item) => `${item.algorithm_id} v${item.algorithm_version}`)
    .join("、"),
);

function messageOf(cause: unknown): string {
  return cause instanceof ApiError ? cause.message : "加载失败，请稍后重试。";
}

function contentOf(materialId: string): MaterialContent | undefined {
  return contents[materialId];
}

function failureOf(materialId: string): string {
  return failures[materialId] ?? "";
}

function isLoading(materialId: string): boolean {
  return loadingIds.value.includes(materialId);
}

function kindLabel(kind: string): string {
  return KIND_LABELS[kind] ?? kind;
}

/** 锚点用 material_id + 序号，稳定且不含中文，5 号做引用时可以直接用。 */
function anchorId(materialId: string, index: number): string {
  return `sec-${materialId}-${index + 1}`;
}

let context = 0;
onUnmounted(() => { context++; });

async function loadContents(materials: CaseMaterial[], id: string, ver: number, active: number): Promise<void> {
  loadingIds.value = materials.map((item) => item.material_id);
  await Promise.all(
    materials.map(async (item) => {
      try {
        const data = await readMaterial(id, ver, item.material_id);
        if (active === context) contents[item.material_id] = data;
      } catch (cause) {
        // 单份材料失败只影响它自己；403/404 都不该让整页变成错误页。
        if (active === context) failures[item.material_id] = messageOf(cause);
      } finally {
        if (active === context) loadingIds.value = loadingIds.value.filter((id) => id !== item.material_id);
      }
    }),
  );
}

async function load(): Promise<void> {
  const active = ++context;
  const id = caseId.value;
  const ver = version.value;
  Object.keys(contents).forEach((key) => delete contents[key]);
  Object.keys(failures).forEach((key) => delete failures[key]);
  loadingIds.value = [];
  loading.value = true;
  error.value = "";
  expired.value = false;
  missing.value = false;
  detail.value = null;

  if (!version.value) {
    missing.value = true;
    loading.value = false;
    return;
  }

  try {
    const data = await readCase(id, ver);
    if (active !== context) return;
    detail.value = data;
  } catch (cause) {
    if (active !== context) return;
    if (cause instanceof ApiError && cause.status === 404) missing.value = true;
    expired.value = cause instanceof ApiError && cause.status === 401;
    error.value = messageOf(cause);
    loading.value = false;
    return;
  }
  loading.value = false;
  void loadContents(detail.value.materials, id, ver, active);
}

/** 有浏览历史就回退，保住列表页的筛选条件（它们存在 URL 里）；否则直接去列表。 */
function goBack(): void {
  if (window.history.length > 1) router.back();
  else void router.push("/cases");
}

watch([caseId, version], load, { immediate: true });
</script>

<template>
  <main class="page">
    <p v-if="loading" class="state">加载中…</p>

    <template v-else-if="missing">
      <section class="card">
        <h1>找不到这个案例版本</h1>
        <p class="state">
          案例 <code>{{ caseId }}</code> 的第 {{ route.params.version }} 版不存在，或者从来没有发布过。
        </p>
        <button type="button" class="ghost" @click="goBack">返回列表</button>
      </section>
    </template>

    <template v-else-if="error">
      <section class="card">
        <h1>打不开这个案例</h1>
        <p class="state">{{ error }}</p>
        <RouterLink v-if="expired" class="ghost" to="/login">重新登录</RouterLink>
        <button v-else type="button" class="ghost" @click="goBack">返回列表</button>
      </section>
    </template>

    <template v-else-if="detail">
      <header>
        <div class="head-main">
          <h1>{{ detail.title }}</h1>
          <p class="tags">
            <span class="tag">{{ detail.category }}</span>
            <span class="tag level">{{ detail.level }}</span>
            <span class="tag version">v{{ detail.version }}</span>
          </p>
          <p class="cid">{{ detail.case_id }}</p>
        </div>
        <button type="button" class="ghost" @click="goBack">返回列表</button>
      </header>

      <section class="card">
        <h2>说明</h2>
        <p class="desc">{{ detail.description }}</p>
        <p class="meta">
          材料 {{ detail.materials.length }} 份<template v-if="detail.algorithms.length">
            · 算法 {{ detail.algorithms.length }} 个</template>
        </p>
        <div v-if="detail.algorithms.length" class="launch">
          <p class="bound">已绑定算法：{{ algorithmLabels }}</p>
          <RouterLink class="primary" :to="experimentPath">启动实验</RouterLink>
        </div>
        <p v-else class="meta">本版未绑定算法，只提供阅读材料。</p>
      </section>

      <section v-if="!detail.materials.length" class="card">
        <p class="state">这个版本没有你可以看到的材料。</p>
      </section>

      <article
        v-for="material in detail.materials"
        :key="material.material_id"
        class="card material"
      >
        <header class="material-head">
          <h2>{{ material.title }}</h2>
          <p class="material-tags">
            <span class="tag">{{ kindLabel(material.kind) }}</span>
            <span v-if="material.visibility === 'staff'" class="tag staff">仅教师可见</span>
            <span class="mid">{{ material.material_id }}</span>
          </p>
        </header>

        <p v-if="isLoading(material.material_id)" class="state">加载中…</p>

        <p v-else-if="failureOf(material.material_id)" class="state warn">
          无法加载：{{ failureOf(material.material_id) }}
        </p>

        <p v-else-if="!contentOf(material.material_id)" class="state">加载中…</p>

        <!-- 解析失败 / 缺件：只降级这一块，给的是人话原因。 -->
        <p
          v-else-if="!contentOf(material.material_id)?.available"
          class="state unavailable"
        >
          {{ contentOf(material.material_id)?.reason ?? "未提供" }}
        </p>

        <!-- 讲义：逐节 <pre>，节标题带锚点。 -->
        <template v-else-if="contentOf(material.material_id)?.format === 'markdown'">
          <p
            v-if="!contentOf(material.material_id)?.sections?.length"
            class="state unavailable"
          >
            这份讲义没有可展示的章节。
          </p>
          <div
            v-for="(section, index) in contentOf(material.material_id)?.sections || []"
            :key="index"
            class="section"
            :class="{ intro: section.level === 0 }"
          >
            <h3 :id="anchorId(material.material_id, index)" class="section-title">
              {{ section.locator }}
              <a
                class="anchor"
                :href="`#${anchorId(material.material_id, index)}`"
                :aria-label="`本节锚点：${section.locator}`"
                >#</a
              >
            </h3>
            <!-- 标题紧跟标题时，这一节的正文是空的：只出标题，不要一个空灰框。 -->
            <pre v-if="section.text" class="body">{{ section.text }}</pre>
          </div>
        </template>

        <!-- notebook：序号 + 源码，输出一律不展示（它属于活动内容）。 -->
        <template v-else-if="contentOf(material.material_id)?.format === 'notebook'">
          <p class="meta">
            共 {{ contentOf(material.material_id)?.cell_count ?? 0 }} 个单元格 · 语言
            {{ contentOf(material.material_id)?.language ?? "python" }}
          </p>
          <ol class="cells">
            <li
              v-for="cell in contentOf(material.material_id)?.cells || []"
              :key="cell.index"
              class="cell"
              :class="cell.kind"
            >
              <div class="cell-head">
                <span class="cell-index">[{{ cell.index }}]</span>
                <span class="cell-kind">{{ cell.kind === "code" ? "代码" : "说明" }}</span>
                <span v-if="cell.has_output" class="cell-flag" title="输出属于活动内容，本页不渲染">
                  含输出（未展示）
                </span>
              </div>
              <pre class="cell-source">{{ cell.source }}</pre>
            </li>
          </ol>
        </template>

        <!-- 纯文本（习题常见）。 -->
        <template v-else-if="contentOf(material.material_id)?.format === 'text'">
          <pre class="body">{{ contentOf(material.material_id)?.text }}</pre>
        </template>

        <!-- 二进制：只报文件编号，不给下载链接（见手册 9.2，接口状态待定）。 -->
        <template v-else>
          <p class="state">
            二进制材料，本页不内嵌展示。文件编号
            <code>{{ material.file_id }}</code>
          </p>
        </template>

        <p v-if="contentOf(material.material_id)?.truncated" class="meta warn">
          内容过长，只展示了前一部分。
        </p>
      </article>

      <p class="footnote">
        讲义与代码按纯文本渲染，不会执行任何内容；notebook 的输出与活动脚本一律不展示。
      </p>
    </template>
  </main>
</template>

<style scoped>
.page {
  max-width: 880px;
  margin: 0 auto;
  padding: 32px 24px 56px;
}
header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 18px;
}
.head-main {
  min-width: 0;
}
h1 {
  margin: 0;
  font-size: 22px;
  font-weight: 600;
  line-height: 1.35;
}
.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 8px 0 0;
}
.tag {
  padding: 1px 8px;
  border-radius: 999px;
  background: #eff4ff;
  color: #1d4ed8;
  font-size: 12px;
}
.tag.level {
  background: #f4f3ff;
  color: #5925dc;
}
.tag.version {
  background: #f2f4f7;
  color: #475467;
  font-family: Consolas, "Courier New", monospace;
}
.tag.staff {
  background: #fffaeb;
  color: #b54708;
}
.cid {
  margin: 6px 0 0;
  color: #98a2b3;
  font-family: Consolas, "Courier New", monospace;
  font-size: 12px;
}
.ghost {
  flex: none;
  padding: 7px 12px;
  background: #fff;
  border: 1px solid #d0d5dd;
  border-radius: 6px;
  color: #344054;
  font-size: 13px;
  text-decoration: none;
  cursor: pointer;
}
.card {
  background: #fff;
  border: 1px solid #e2e6ec;
  border-radius: 10px;
  padding: 18px 20px;
  margin-bottom: 14px;
}
h2 {
  margin: 0 0 10px;
  font-size: 14px;
  font-weight: 600;
  color: #344054;
}
.desc {
  margin: 0;
  font-size: 14px;
  line-height: 1.8;
  color: #1f2933;
  white-space: pre-wrap;
}
.meta {
  margin: 10px 0 0;
  color: #667085;
  font-size: 12px;
}
.meta.warn {
  color: #b54708;
}
/* 14 号票：绑定算法的版本才出现的启动入口。 */
.launch {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 14px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed #e2e6ec;
}
.bound {
  margin: 0;
  color: #475467;
  font-size: 12px;
  font-family: Consolas, "Courier New", monospace;
}
.primary {
  flex: none;
  padding: 7px 14px;
  background: #1d4ed8;
  border: 1px solid #1d4ed8;
  border-radius: 6px;
  color: #fff;
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
}
.primary:hover {
  background: #1e40af;
}
.material-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
}
.material-head h2 {
  margin: 0;
  font-size: 15px;
  color: #1f2933;
}
.material-tags {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin: 0;
}
.mid {
  color: #98a2b3;
  font-family: Consolas, "Courier New", monospace;
  font-size: 11px;
}
.section {
  margin-top: 16px;
}
.section:first-of-type {
  margin-top: 0;
}
.section.intro .section-title {
  color: #98a2b3;
  font-size: 12px;
  font-weight: 500;
}
.section-title {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin: 0 0 6px;
  font-size: 14px;
  font-weight: 600;
  color: #344054;
}
.anchor {
  color: #c3cad5;
  font-size: 12px;
  text-decoration: none;
}
.anchor:hover {
  color: #1d4ed8;
}
.body,
.cell-source {
  margin: 0;
  padding: 12px 14px;
  background: #f8fafc;
  border: 1px solid #eef1f5;
  border-radius: 8px;
  color: #1f2933;
  font-size: 13px;
  line-height: 1.75;
  /* 材料是纯文本：保留原始换行与缩进，长行自动折行而不是横向撑破页面。 */
  white-space: pre-wrap;
  word-break: break-word;
  overflow-x: auto;
}
.cells {
  margin: 0;
  padding: 0;
  list-style: none;
}
.cell {
  margin-bottom: 12px;
}
.cell:last-child {
  margin-bottom: 0;
}
.cell-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
  font-size: 12px;
  color: #667085;
}
.cell-index {
  font-family: Consolas, "Courier New", monospace;
  color: #98a2b3;
}
.cell.markdown .cell-source {
  background: #fbfbfc;
  color: #475467;
  font-family: inherit;
}
.cell.code .cell-source {
  font-family: Consolas, "Courier New", monospace;
}
.cell-flag {
  padding: 0 6px;
  border-radius: 999px;
  background: #f2f4f7;
  color: #667085;
  font-size: 11px;
}
.state {
  margin: 0;
  color: #667085;
  font-size: 13px;
  line-height: 1.7;
}
.state.warn {
  color: #b42318;
}
.state.unavailable {
  color: #98a2b3;
}
.footnote {
  margin: 18px 0 0;
  color: #98a2b3;
  font-size: 12px;
  line-height: 1.7;
}
</style>
