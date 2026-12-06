import { request } from "../platform/api";
import { getToken } from "../platform/token";

type FileDescription = {
  name: string;
  kind: "code" | "archive" | "image" | "other";
  byte_size: number;
  language: string | null;
  reviewable: boolean;
  reason: "unsupported_type" | "source_too_large" | "unsupported_encoding" | null;
};

export type AttachmentReport = FileDescription & { members: FileDescription[] };

export function inspectFile(file: File, signal: AbortSignal): Promise<AttachmentReport> {
  const body = new FormData();
  body.append("file", file);
  return request<AttachmentReport>("/submissions/inspect-files", { method: "POST", body, signal });
}

export type Assignment = {
  assignment_id: string;
  title: string;
  instructions: string;
  due_at: string;
  class_id: string;
  kind: "experiment" | "homework";
};

export type Submission = {
  submission_id: string;
  assignment_id: string;
  revision: number;
  submitted_at: string;
  note: string;
  files: (Pick<FileDescription, "name" | "kind" | "language" | "byte_size"> & {
    file_id: string;
    parent_file_id: string | null;
    encoding: string | null;
  })[];
};

export type Grade = {
  status: "pending" | "graded";
  score: number | null;
  comment: string | null;
};

type Attachment = { file_id: string; kind: "code" | "archive" | "image" };
const assignmentPath = (id: string) => `/assignments/${encodeURIComponent(id)}`;

export const listAssignments = (signal: AbortSignal) =>
  request<{ items: Assignment[] }>("/assignments", { signal });
export const getAssignment = (id: string, signal: AbortSignal) =>
  request<Assignment>(assignmentPath(id), { signal });
export const listSubmissions = (id: string, signal: AbortSignal) =>
  request<{ items: Submission[] }>(`${assignmentPath(id)}/submissions`, { signal });
export const getGrade = (id: string, signal: AbortSignal) =>
  request<Grade>(`/submissions/${encodeURIComponent(id)}/grade`, { signal });

export function uploadFile(file: File, signal: AbortSignal) {
  const body = new FormData();
  body.append("file", file);
  return request<{ file_id: string }>("/files", { method: "POST", body, signal });
}

export function submitAssignment(id: string, files: Attachment[], note: string, signal: AbortSignal) {
  return request<Pick<Submission, "submission_id" | "revision">>(`${assignmentPath(id)}/submissions`, {
    method: "POST", body: JSON.stringify({ files, note }), signal,
  });
}

export async function downloadAttachment(submissionId: string, fileId: string, name: string, signal: AbortSignal) {
  const token = getToken();
  const path = `/api/submissions/${encodeURIComponent(submissionId)}/files/${encodeURIComponent(fileId)}`;
  const response = await fetch(path, { signal, headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!response.ok) throw new Error("附件不可下载，或当前账号无读取权限。");
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = name.slice(name.lastIndexOf("/") + 1);
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function gradeLabel(grade?: Grade) {
  if (!grade) return "成绩暂不可用";
  if (grade.status === "pending") return "待批";
  return `已批 · ${grade.score} 分`;
}

export function readableTime(value: string) {
  return new Intl.DateTimeFormat("zh-CN", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}
