/**
 * FilesPage — the real local file store (master prompt §6 "Files"):
 * upload (button or drag & drop), list, open, download, delete. Files live
 * in ~/.walmai/uploads on the user's machine — local-first, no cloud.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Upload,
  Trash2,
  Download,
  ExternalLink,
  FileText,
  Image as ImageIcon,
  Music,
  Film,
  File as FileIcon,
  Loader2,
  FolderOpen,
} from 'lucide-react';
import { toast } from 'sonner';
import {
  listFiles,
  uploadFile,
  deleteFile,
  fileUrl,
  formatBytes,
  type UploadedFile,
} from '../lib/files';

function iconFor(mime: string, name: string): React.ComponentType<{ size?: number; style?: React.CSSProperties }> {
  const n = name.toLowerCase();
  if (mime.startsWith('image/') || /\.(png|jpe?g|gif|webp|svg)$/.test(n)) return ImageIcon;
  if (mime.startsWith('audio/') || /\.(mp3|wav|ogg|m4a|flac)$/.test(n)) return Music;
  if (mime.startsWith('video/') || /\.(mp4|webm|mov|mkv)$/.test(n)) return Film;
  if (mime.startsWith('text/') || /\.(txt|md|json|csv|py|js|ts|tsx|css|html|xml|ya?ml)$/.test(n)) return FileText;
  return FileIcon;
}

function formatWhen(ts: number): string {
  if (!ts) return '—';
  return new Date(ts * 1000 > 1e12 ? ts : ts * 1000).toLocaleString();
}

export function FilesPage() {
  const [files, setFiles] = useState<UploadedFile[] | null>(null);
  const [error, setError] = useState('');
  const [uploading, setUploading] = useState(0);
  const [dragOver, setDragOver] = useState(false);
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const refresh = useCallback(() => {
    listFiles()
      .then((list) => {
        setFiles(list);
        setError('');
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : 'files load nahi ho paye');
        setFiles((prev) => prev ?? []);
      });
  }, []);

  useEffect(refresh, [refresh]);

  const doUpload = useCallback(
    async (list: FileList | File[]) => {
      const arr = [...list];
      if (arr.length === 0) return;
      setUploading((n) => n + arr.length);
      let ok = 0;
      for (const file of arr) {
        try {
          await uploadFile(file);
          ok += 1;
        } catch (err) {
          toast.error(`${file.name}: ${err instanceof Error ? err.message : 'upload fail'}`);
        } finally {
          setUploading((n) => n - 1);
        }
      }
      if (ok > 0) toast.success(`${ok} file${ok > 1 ? 's' : ''} saved`);
      refresh();
    },
    [refresh],
  );

  return (
    <div className="flex-1 overflow-y-auto wm-aurora">
      <div className="px-4 py-6" style={{ maxWidth: 760, margin: '0 auto' }}>
        <div className="flex items-center gap-3 mb-4">
          <div className="flex-1 min-w-0">
            <h1 className="hud-title" style={{ fontSize: '1.25rem', color: 'var(--color-text)' }}>
              Files
            </h1>
            <p className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
              local store · ~/.walmai/uploads · max 25 MB per file
            </p>
          </div>
          <button className="wm-btn wm-btn-primary" onClick={() => inputRef.current?.click()} disabled={uploading > 0}>
            {uploading > 0 ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} />} Upload
          </button>
          <input
            ref={inputRef}
            type="file"
            multiple
            hidden
            onChange={(e) => {
              if (e.target.files) void doUpload(e.target.files);
              e.target.value = '';
            }}
          />
        </div>

        {error && files === null && (
          <div role="alert" className="wm-card" style={{ padding: '0.875rem 1rem', color: 'var(--color-error)', fontSize: '0.8125rem', marginBottom: 12 }}>
            {error}
          </div>
        )}

        {/* Drop zone / list */}
        {files === null ? (
          <div className="flex flex-col items-center gap-3 py-16">
            <Loader2 size={22} className="animate-spin" style={{ color: 'var(--color-accent)' }} />
          </div>
        ) : files.length === 0 ? (
          <div
            className="wm-card flex flex-col items-center gap-3 py-14 text-center transition-colors"
            style={{
              borderStyle: 'dashed',
              borderColor: dragOver ? 'var(--color-accent)' : 'var(--color-border)',
              background: dragOver ? 'var(--color-accent-subtle)' : 'var(--color-surface)',
            }}
            onDragOver={(e) => {
              e.preventDefault();
              setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragOver(false);
              if (e.dataTransfer?.files) void doUpload(e.dataTransfer.files);
            }}
          >
            <FolderOpen size={28} style={{ color: 'var(--color-text-tertiary)' }} />
            <div style={{ color: 'var(--color-text-secondary)', fontSize: '0.875rem' }}>
              Koi file nahi. Upload karein ya yahan drag & drop karein.
            </div>
            <button className="wm-btn wm-btn-ghost" onClick={() => inputRef.current?.click()}>
              <Upload size={15} /> Files chunein
            </button>
          </div>
        ) : (
          <div
            className="flex flex-col gap-1.5"
            onDragOver={(e) => {
              e.preventDefault();
              setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragOver(false);
              if (e.dataTransfer?.files) void doUpload(e.dataTransfer.files);
            }}
          >
            {files.map((file) => {
              const Icon = iconFor(file.mime, file.name);
              const isConfirming = confirmId === file.id;
              return (
                <div
                  key={file.id}
                  className="wm-card flex items-center gap-3 transition-colors"
                  style={{
                    padding: '0.625rem 0.875rem',
                    borderColor: isConfirming ? 'var(--color-error)' : 'var(--color-border)',
                  }}
                >
                  <Icon size={17} style={{ color: 'var(--color-accent)' }} />
                  <div className="flex-1 min-w-0">
                    <div className="truncate" style={{ fontSize: '0.8125rem', color: 'var(--color-text)', fontWeight: 500 }} title={file.name}>
                      {file.name}
                    </div>
                    <div className="hud-mono truncate" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)', marginTop: 2 }}>
                      {formatBytes(file.size)} · {file.mime} · {formatWhen(file.created)}
                    </div>
                  </div>

                  {isConfirming ? (
                    <div className="flex items-center gap-1.5 shrink-0 wm-anim-fade-in">
                      <span style={{ fontSize: '0.75rem', color: 'var(--color-text-secondary)' }}>Delete?</span>
                      <button
                        className="wm-btn wm-btn-danger"
                        style={{ padding: '0.3125rem 0.625rem', fontSize: '0.75rem' }}
                        onClick={async () => {
                          try {
                            await deleteFile(file.id);
                            toast.success('File deleted');
                          } catch {
                            toast.error('Delete fail hua');
                          }
                          setConfirmId(null);
                          refresh();
                        }}
                      >
                        Yes
                      </button>
                      <button
                        className="wm-btn wm-btn-ghost"
                        style={{ padding: '0.3125rem 0.625rem', fontSize: '0.75rem' }}
                        onClick={() => setConfirmId(null)}
                      >
                        No
                      </button>
                    </div>
                  ) : (
                    <div className="flex items-center gap-0.5 shrink-0">
                      <a
                        className="p-1.5 rounded cursor-pointer transition-colors"
                        href={fileUrl(file.id)}
                        target="_blank"
                        rel="noreferrer"
                        title="Open"
                        style={{ color: 'var(--color-text-tertiary)', display: 'flex' }}
                        onMouseEnter={(e) => (e.currentTarget.style.color = 'var(--color-accent)')}
                        onMouseLeave={(e) => (e.currentTarget.style.color = 'var(--color-text-tertiary)')}
                      >
                        <ExternalLink size={14} />
                      </a>
                      <a
                        className="p-1.5 rounded cursor-pointer transition-colors"
                        href={fileUrl(file.id)}
                        download={file.name}
                        title="Download"
                        style={{ color: 'var(--color-text-tertiary)', display: 'flex' }}
                        onMouseEnter={(e) => (e.currentTarget.style.color = 'var(--color-accent)')}
                        onMouseLeave={(e) => (e.currentTarget.style.color = 'var(--color-text-tertiary)')}
                      >
                        <Download size={14} />
                      </a>
                      <button
                        className="p-1.5 rounded cursor-pointer transition-colors"
                        style={{ background: 'transparent', border: 'none', color: 'var(--color-text-tertiary)' }}
                        title="Delete"
                        onClick={() => setConfirmId(file.id)}
                        onMouseEnter={(e) => (e.currentTarget.style.color = 'var(--color-error)')}
                        onMouseLeave={(e) => (e.currentTarget.style.color = 'var(--color-text-tertiary)')}
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
            {dragOver && (
              <div className="hud-label" style={{ textAlign: 'center', color: 'var(--color-accent)', padding: 8 }}>
                files yahan drop karein…
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}