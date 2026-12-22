import { createRouter, createWebHistory } from "vue-router";
import { CaseDetailPage, CaseListPage } from "./features/cases";
import { RunExperimentPage } from "./features/experiments";
import AdminRolesPage from "./features/platform/AdminRolesPage.vue";
import AdminUsersPage from "./features/platform/AdminUsersPage.vue";
import HomePage from "./features/platform/HomePage.vue";
import LoginPage from "./features/platform/LoginPage.vue";
import { AssistantPage, ReviewWorkbench } from "./features/review";
import { currentActor, restoreSession } from "./features/platform/session";
import AssignmentListPage from "./features/submissions/AssignmentListPage.vue";
import AssignmentDetailPage from "./features/submissions/AssignmentDetailPage.vue";
import InspectFilesPage from "./features/submissions/InspectFilesPage.vue";

const defaultTitle = document.title;

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/login", name: "login", component: LoginPage, meta: { public: true } },
    { path: "/", name: "home", component: HomePage },
    { path: "/cases", name: "cases", component: CaseListPage, meta: { permission: "case.read" } },
    { path: "/cases/:caseId/versions/:version", name: "case-detail", component: CaseDetailPage, meta: { permission: "case.read" } },
    // 14 号票：从指定案例版本启动实验；caseId/version 由 URL 携带，实验页不再写死 edge-case。
    { path: "/cases/:caseId/versions/:version/experiments", name: "case-experiments", component: RunExperimentPage, meta: { permission: "case.read", title: "在线实验" } },
    { path: "/student/assignments", name: "student-assignments", component: AssignmentListPage, meta: { permission: "submission.write", title: "我的任务" } },
    { path: "/student/assignments/:assignmentId", name: "student-assignment", component: AssignmentDetailPage, meta: { permission: "submission.write", title: "任务详情" } },
    { path: "/submissions/inspect-files", component: InspectFilesPage, meta: { permission: "submission.write", title: "作业附件预检" } },
    { path: "/assistant", name: "assistant", component: AssistantPage, meta: { title: "智能助教" } },
    { path: "/teacher/assistant", name: "teacher-assistant", component: AssistantPage, props: { teacherMode: true }, meta: { title: "教师助教" } },
    { path: "/reviews", name: "reviews", component: ReviewWorkbench, props: { authenticated: true } },
    { path: "/admin/users", name: "admin-users", component: AdminUsersPage, meta: { permission: "admin.users" } },
    { path: "/admin/roles", name: "admin-roles", component: AdminRolesPage, meta: { permission: "admin.roles" } },
    { path: "/:pathMatch(.*)*", redirect: "/" },
  ],
});

router.beforeEach(async (to) => {
  if (to.meta.public === true) {
    return currentActor.value ? { path: "/" } : true;
  }
  if (!currentActor.value) {
    const restored = await restoreSession();
    if (!restored) return { path: "/login", query: { redirect: to.fullPath } };
  }
  // 前端守卫只负责体验；真正的权限判断在后端接口，直接请求同样返回 403。
  const required = to.meta.permission as string | undefined;
  if (required && !currentActor.value?.permissions.includes(required)) {
    return { path: "/" };
  }
  return true;
});

router.afterEach((to, _from, failure) => {
  if (!failure) document.title = typeof to.meta.title === "string" ? to.meta.title : defaultTitle;
});

export default router;
