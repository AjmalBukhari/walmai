/**
 * Files API — the real local upload store (~/.walmai/uploads) behind
 * /v1/walmai/upload + /v1/walmai/files.
 */

export interface UploadedFile {
  id: string;
  name: string;
  size: number;
  mime: string;
  created: number;
}

export function fileUrl(id: string): string {
  return `/v1/walmai/files/${id}`;
}

export async function listFiles(): Promise<UploadedFile[]> {
  const res = await fetch('/v1/walmai/files', { cache: 'no-store' });
  if (!res.ok) throw new Error(`files list failed: ${res.status}`);
  const body = (await res.json()) as { files?: UploadedFile[] };
  return body.files ?? [];
}

export async function uploadFile(file: File): Promise<UploadedFile> {
  const form = new FormData();
  form.append('file', file);
  const res = await fetch('/v1/walmai/upload', { method: 'POST', body: form });
  if (!res.ok) {
    const text = await res.text().catch(() => '');
    throw new Error(text || `upload failed: ${res.status}`);
  }
  return (await res.json()) as UploadedFile;
}

export async function deleteFile(id: string): Promise<void> {
  const res = await fetch(`/v1/walmai/files/${id}`, { method: 'DELETE' });
  if (!res.ok) throw new Error(`delete failed: ${res.status}`);
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}