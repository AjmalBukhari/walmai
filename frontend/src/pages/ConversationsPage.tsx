/**
 * ConversationsPage — conversation history management (master prompt §6):
 * search (title + content), rename, delete, pin, export (JSON/Markdown).
 * All actions are real store operations, persisted to localStorage.
 */

import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router';
import {
  Search,
  Pin,
  PinOff,
  Pencil,
  Trash2,
  Download,
  MessageSquare,
  Plus,
  Check,
  X,
} from 'lucide-react';
import { useAppStore } from '../lib/store';
import { toast } from 'sonner';
import type { Conversation } from '../types';

function formatRelative(timestamp: number): string {
  const diff = Date.now() - timestamp;
  const minutes = Math.floor(diff / 60000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days}d ago`;
  return new Date(timestamp).toLocaleDateString();
}

function downloadBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

function exportJSON(conv: Conversation): void {
  const payload = {
    exported_at: new Date().toISOString(),
    app: 'WalmAI',
    conversation: {
      id: conv.id,
      title: conv.title,
      model: conv.model,
      created: conv.createdAt,
      updated: conv.updatedAt,
      messages: conv.messages.map((m) => ({
        role: m.role,
        content: m.content,
        timestamp: m.timestamp,
      })),
    },
  };
  downloadBlob(
    new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }),
    `${conv.title.replace(/[^\w-]+/g, '_').slice(0, 60) || 'conversation'}.json`,
  );
}

function exportMarkdown(conv: Conversation): void {
  const lines: string[] = [`# ${conv.title}`, '', `*Model: ${conv.model} · Exported: ${new Date().toLocaleString()}*`, ''];
  for (const m of conv.messages) {
    lines.push(`## ${m.role === 'user' ? 'You' : 'Assistant'}`, '', m.content || '_(empty)_', '');
  }
  downloadBlob(
    new Blob([lines.join('\n')], { type: 'text/markdown' }),
    `${conv.title.replace(/[^\w-]+/g, '_').slice(0, 60) || 'conversation'}.md`,
  );
}

export function ConversationsPage() {
  const navigate = useNavigate();
  const conversations = useAppStore((s) => s.conversations);
  const activeId = useAppStore((s) => s.activeId);
  const streamingId = useAppStore((s) => (s.streamState.isStreaming ? s.streamState.conversationId : null));
  const selectConversation = useAppStore((s) => s.selectConversation);
  const deleteConversation = useAppStore((s) => s.deleteConversation);
  const renameConversation = useAppStore((s) => s.renameConversation);
  const togglePinConversation = useAppStore((s) => s.togglePinConversation);
  const createConversation = useAppStore((s) => s.createConversation);
  const selectedModel = useAppStore((s) => s.selectedModel);

  const [query, setQuery] = useState('');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editValue, setEditValue] = useState('');
  const [confirmId, setConfirmId] = useState<string | null>(null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return conversations;
    return conversations.filter(
      (c) =>
        c.title.toLowerCase().includes(q) ||
        c.messages.some((m) => m.content.toLowerCase().includes(q)),
    );
  }, [conversations, query]);

  const startRename = (conv: Conversation) => {
    setEditingId(conv.id);
    setEditValue(conv.title);
    setConfirmId(null);
  };

  const commitRename = (id: string) => {
    renameConversation(id, editValue);
    setEditingId(null);
  };

  const openConversation = (id: string) => {
    selectConversation(id);
    navigate('/chat');
  };

  const newChat = () => {
    if (useAppStore.getState().messages.length === 0) {
      navigate('/chat');
      return;
    }
    createConversation(selectedModel);
    navigate('/chat');
  };

  return (
    <div className="flex-1 overflow-y-auto wm-aurora">
      <div className="px-4 py-6" style={{ maxWidth: 760, margin: '0 auto' }}>
        {/* Header */}
        <div className="flex items-center gap-3 mb-4">
          <div className="flex-1 min-w-0">
            <h1 className="hud-title" style={{ fontSize: '1.25rem', color: 'var(--color-text)' }}>
              Conversations
            </h1>
            <p className="hud-mono" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)' }}>
              {conversations.length} saved · search title + content
            </p>
          </div>
          <button className="wm-btn wm-btn-primary" onClick={newChat}>
            <Plus size={15} /> New
          </button>
        </div>

        {/* Search */}
        <div
          className="flex items-center gap-2 px-3 py-2 mb-4"
          style={{ background: 'var(--color-bg-secondary)', border: '1px solid var(--color-border)', borderRadius: 'var(--radius-md)' }}
        >
          <Search size={15} style={{ color: 'var(--color-text-tertiary)' }} />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search conversations…"
            aria-label="Search conversations"
            style={{ flex: 1, background: 'transparent', border: 'none', outline: 'none', color: 'var(--color-text)', fontSize: '0.875rem' }}
          />
          {query && (
            <button onClick={() => setQuery('')} className="cursor-pointer" style={{ color: 'var(--color-text-tertiary)', background: 'none', border: 'none' }} aria-label="Clear search">
              <X size={14} />
            </button>
          )}
        </div>

        {/* List */}
        {filtered.length === 0 ? (
          <div className="wm-card flex flex-col items-center gap-3 py-14 text-center">
            <MessageSquare size={28} style={{ color: 'var(--color-text-tertiary)' }} />
            <div style={{ color: 'var(--color-text-secondary)', fontSize: '0.875rem' }}>
              {query ? 'No matching conversations' : 'Abhi koi conversation nahi hai.'}
            </div>
            {!query && (
              <button className="wm-btn wm-btn-primary" onClick={newChat}>
                <Plus size={15} /> Pehli baat-cheet shuru karein
              </button>
            )}
          </div>
        ) : (
          <div className="flex flex-col gap-1.5">
            {filtered.map((conv) => {
              const isActive = conv.id === activeId;
              const isStreaming = conv.id === streamingId;
              const isEditing = editingId === conv.id;
              const isConfirming = confirmId === conv.id;
              return (
                <div
                  key={conv.id}
                  className="wm-card group flex items-center gap-2 transition-colors"
                  style={{
                    padding: '0.625rem 0.875rem',
                    borderColor: isActive ? 'var(--color-accent)' : 'var(--color-border)',
                    background: isActive ? 'var(--color-accent-subtle)' : 'var(--color-surface)',
                  }}
                >
                  {/* Pin */}
                  <button
                    onClick={() => togglePinConversation(conv.id)}
                    className="p-1.5 rounded cursor-pointer shrink-0 transition-colors"
                    style={{
                      background: 'transparent',
                      border: 'none',
                      color: conv.pinned ? 'var(--color-warning)' : 'var(--color-text-tertiary)',
                    }}
                    title={conv.pinned ? 'Unpin' : 'Pin to top'}
                    aria-label={conv.pinned ? 'Unpin conversation' : 'Pin conversation'}
                  >
                    {conv.pinned ? <Pin size={15} /> : <PinOff size={15} />}
                  </button>

                  {/* Title / rename / meta */}
                  <button
                    onClick={() => openConversation(conv.id)}
                    className="flex-1 min-w-0 text-left cursor-pointer"
                    style={{ background: 'transparent', border: 'none' }}
                  >
                    {isEditing ? (
                      <input
                        autoFocus
                        value={editValue}
                        onChange={(e) => setEditValue(e.target.value)}
                        onClick={(e) => e.stopPropagation()}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') commitRename(conv.id);
                          if (e.key === 'Escape') setEditingId(null);
                        }}
                        onBlur={() => commitRename(conv.id)}
                        className="wm-input"
                        style={{ fontSize: '0.875rem', padding: '0.375rem 0.625rem' }}
                        aria-label="Conversation title"
                      />
                    ) : (
                      <>
                        <div className="flex items-center gap-2 min-w-0">
                          <span
                            className="truncate"
                            style={{
                              fontSize: '0.875rem',
                              fontWeight: isActive ? 600 : 500,
                              color: 'var(--color-text)',
                            }}
                          >
                            {conv.title}
                          </span>
                          {isStreaming && (
                            <span
                              className="w-1.5 h-1.5 rounded-full shrink-0"
                              style={{ background: 'var(--color-accent)', animation: 'wm-blink 1s ease-in-out infinite' }}
                              title="Generating…"
                            />
                          )}
                        </div>
                        <div className="hud-mono truncate" style={{ fontSize: '0.6875rem', color: 'var(--color-text-tertiary)', marginTop: 2 }}>
                          {conv.messages.length} msgs · {formatRelative(conv.updatedAt)} · {conv.model}
                        </div>
                      </>
                    )}
                  </button>

                  {/* Actions */}
                  {!isEditing && !isConfirming && (
                    <div className="flex items-center gap-0.5 shrink-0">
                      <button
                        onClick={() => startRename(conv)}
                        className="p-1.5 rounded cursor-pointer transition-colors"
                        style={{ background: 'transparent', border: 'none', color: 'var(--color-text-tertiary)' }}
                        title="Rename"
                        aria-label="Rename conversation"
                        onMouseEnter={(e) => (e.currentTarget.style.color = 'var(--color-accent)')}
                        onMouseLeave={(e) => (e.currentTarget.style.color = 'var(--color-text-tertiary)')}
                      >
                        <Pencil size={14} />
                      </button>
                      <button
                        onClick={() => exportJSON(conv)}
                        className="p-1.5 rounded cursor-pointer transition-colors"
                        style={{ background: 'transparent', border: 'none', color: 'var(--color-text-tertiary)' }}
                        title="Export JSON"
                        aria-label="Export conversation as JSON"
                        onMouseEnter={(e) => (e.currentTarget.style.color = 'var(--color-accent)')}
                        onMouseLeave={(e) => (e.currentTarget.style.color = 'var(--color-text-tertiary)')}
                      >
                        <Download size={14} />
                      </button>
                      <button
                        onClick={() => exportMarkdown(conv)}
                        className="p-1.5 rounded cursor-pointer transition-colors hidden sm:block"
                        style={{ background: 'transparent', border: 'none', color: 'var(--color-text-tertiary)' }}
                        title="Export Markdown"
                        aria-label="Export conversation as Markdown"
                        onMouseEnter={(e) => (e.currentTarget.style.color = 'var(--color-accent)')}
                        onMouseLeave={(e) => (e.currentTarget.style.color = 'var(--color-text-tertiary)')}
                      >
                        <Download size={14} />
                      </button>
                      <button
                        onClick={() => {
                          setConfirmId(conv.id);
                          setEditingId(null);
                        }}
                        disabled={isStreaming}
                        className="p-1.5 rounded cursor-pointer transition-colors disabled:cursor-not-allowed disabled:opacity-30"
                        style={{ background: 'transparent', border: 'none', color: 'var(--color-text-tertiary)' }}
                        title={isStreaming ? 'Stop generating before deleting' : 'Delete'}
                        aria-label="Delete conversation"
                        onMouseEnter={(e) => !isStreaming && (e.currentTarget.style.color = 'var(--color-error)')}
                        onMouseLeave={(e) => (e.currentTarget.style.color = 'var(--color-text-tertiary)')}
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  )}

                  {/* Inline delete confirm */}
                  {isConfirming && (
                    <div className="flex items-center gap-1.5 shrink-0 wm-anim-fade-in">
                      <span style={{ fontSize: '0.75rem', color: 'var(--color-text-secondary)' }}>Delete?</span>
                      <button
                        className="wm-btn wm-btn-danger"
                        style={{ padding: '0.3125rem 0.625rem', fontSize: '0.75rem' }}
                        onClick={() => {
                          deleteConversation(conv.id);
                          setConfirmId(null);
                          toast.success('Conversation deleted');
                        }}
                      >
                        <Check size={13} /> Yes
                      </button>
                      <button
                        className="wm-btn wm-btn-ghost"
                        style={{ padding: '0.3125rem 0.625rem', fontSize: '0.75rem' }}
                        onClick={() => setConfirmId(null)}
                      >
                        <X size={13} /> No
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}