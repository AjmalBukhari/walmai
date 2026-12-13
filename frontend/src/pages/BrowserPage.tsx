/**
 * BrowserPage — WalmAI's own browser.
 *
 * Web search and page browsing run through the Obscura headless engine on
 * the WalmAI server: search results come from Bing *via the engine*
 * (real JS-rendered extraction), and pages render as the engine's own
 * markdown. Nothing ever opens in an external browser — desktop and the
 * Android app share this exact page. All state is honest: engine missing,
 * download progress, engine errors, truncation — surfaced verbatim.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  ArrowLeft,
  ArrowRight,
  Camera,
  Code,
  Download,
  Globe,
  Loader2,
  RefreshCw,
  Search,
  TriangleAlert,
} from 'lucide-react';
import { MarkdownLink } from '../components/MarkdownLink';
import {
  browserFetch,
  browserSearch,
  fetchBrowserStatus,
  isUrlLike,
  normalizeUrl,
  postEngineDownload,
  screenshotUrl,
  type BrowserSearchResult,
  type BrowserStatus,
} from '../lib/browser';

type PageView = {
  kind: 'page';
  url: string;
  title: string;
  content: string;
  format: string;
  truncated: boolean;
  ms: number;
  loading: boolean;
  error: string;
};

type SearchView = {
  kind: 'search';
  query: string;
  results: BrowserSearchResult[];
  ms: number;
  loading: boolean;
  error: string;
};

type View = { kind: 'idle' } | PageView | SearchView;

const errText = (e: unknown): string => (e instanceof Error ? e.message : String(e));

export function BrowserPage() {
  const [searchParams] = useSearchParams();
  const urlParam = searchParams.get('url');
  const qParam = searchParams.get('q');

  const [status, setStatus] = useState<BrowserStatus | null>(null);
  const [statusError, setStatusError] = useState('');
  const [address, setAddress] = useState('');
  const [view, setView] = useState<View>({ kind: 'idle' });
  const [hist, setHist] = useState<{ items: string[]; pos: number }>({ items: [], pos: -1 });
  const [showSource, setShowSource] = useState(false);
  const [shot, setShot] = useState<{ state: 'idle' | 'loading' | 'ok' | 'error'; src: string }>({
    state: 'idle',
    src: '',
  });
  const viewRef = useRef<View>({ kind: 'idle' });
  viewRef.current = view;
  const histRef = useRef(hist);
  histRef.current = hist;
  const statusRef = useRef<BrowserStatus | null>(null);

  // ---- engine status polling (fast while downloading, calm otherwise) ----
  useEffect(() => {
    let cancelled = false;
    let timer = 0;
    const tick = async () => {
      if (cancelled) return;
      try {
        const st = await fetchBrowserStatus();
        if (!cancelled) {
          setStatus(st);
          statusRef.current = st;
          setStatusError('');
        }
      } catch (e) {
        if (!cancelled) setStatusError(errText(e));
      }
      const downloading = statusRef.current?.download_active;
      timer = window.setTimeout(tick, downloading ? 800 : 4000);
    };
    void tick();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, []);

  // ---- react to ?url= / ?q= navigation (chat links, search handoff) ----
  const loadPage = useCallback(async (url: string) => {
    setView({
      kind: 'page',
      url,
      title: '',
      content: '',
      format: 'markdown',
      truncated: false,
      ms: 0,
      loading: true,
      error: '',
    });
    setShot({ state: 'idle', src: '' });
    setShowSource(false);
    try {
      const res = await browserFetch(url);
      setView((v) =>
        v.kind === 'page' && v.url === url
          ? {
              ...v,
              title: res.title,
              content: res.content,
              format: res.format,
              truncated: res.truncated,
              ms: res.ms,
              loading: false,
            }
          : v,
      );
    } catch (e) {
      setView((v) => (v.kind === 'page' && v.url === url ? { ...v, loading: false, error: errText(e) } : v));
    }
  }, []);

  const runSearch = useCallback(async (query: string) => {
    setView({ kind: 'search', query, results: [], ms: 0, loading: true, error: '' });
    try {
      const res = await browserSearch(query);
      setView((v) =>
        v.kind === 'search' && v.query === query
          ? { ...v, results: res.results, ms: res.ms, loading: false }
          : v,
      );
    } catch (e) {
      setView((v) => (v.kind === 'search' && v.query === query ? { ...v, loading: false, error: errText(e) } : v));
    }
  }, []);

  useEffect(() => {
    if (urlParam) {
      setAddress(urlParam);
      void loadPage(urlParam);
    } else if (qParam) {
      setAddress(qParam);
      void runSearch(qParam);
    }
  }, [urlParam, qParam, loadPage, runSearch]);

  // ---- address bar ----
  const pushHistory = useCallback((url: string) => {
    const { items, pos } = histRef.current;
    const next = items.slice(0, pos + 1);
    next.push(url);
    setHist({ items: next, pos: next.length - 1 });
  }, []);

  const submit = () => {
    const value = address.trim();
    if (!value) return;
    if (isUrlLike(value)) {
      const url = normalizeUrl(value);
      setAddress(url);
      pushHistory(url);
      void loadPage(url);
    } else {
      void runSearch(value);
    }
  };

  const goHistory = (delta: number) => {
    const { items, pos } = histRef.current;
    const next = pos + delta;
    if (next < 0 || next >= items.length) return;
    setHist({ items, pos: next });
    setAddress(items[next]);
    void loadPage(items[next]);
  };

  const reload = () => {
    const v = viewRef.current;
    if (v.kind === 'page') void loadPage(v.url);
    else if (v.kind === 'search') void runSearch(v.query);
  };

  const onDownloadEngine = async () => {
    try {
      await postEngineDownload();
      setStatus((s) => (s ? { ...s, download_active: true, download_error: '' } : s));
    } catch (e) {
      setStatusError(errText(e));
    }
  };

  const takeScreenshot = () => {
    const v = viewRef.current;
    if (v.kind !== 'page') return;
    setShot({ state: 'loading', src: screenshotUrl(v.url, Date.now()) });
  };

  const installed = !!status?.installed;
  const downloading = !!status?.download_active;
  const dlBytes = status?.download_bytes ?? 0;
  const dlTotal = status?.download_total ?? 0;

  return (
    <div className="p-4 md:p-6 max-w-5xl mx-auto flex flex-col gap-3" style={{ minHeight: '100%' }}>
      {/* Header */}
      <div className="flex items-center gap-3">
        <Globe size={22} style={{ color: 'var(--color-accent)' }} />
        <div className="flex-1">
          <h1 className="text-lg font-semibold" style={{ color: 'var(--color-text)' }}>
            Browser
          </h1>
          <p className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>
            WalmAI&apos;s own browser — search &amp; pages run through the Obscura engine, never an
            external browser
          </p>
        </div>
        {status && (
          <span
            className="text-xs px-2 py-1 rounded-full"
            style={{
              background: installed ? 'var(--color-accent-subtle)' : 'var(--color-bg-tertiary, #1c1c22)',
              color: installed ? 'var(--color-accent)' : 'var(--color-text-secondary)',
            }}
            title={status.path}
          >
            {installed ? `Obscura engine${status.version ? ` v${status.version}` : ''}` : 'engine not installed'}
            {installed && status.download_verified ? ' · sha256 verified' : ''}
          </span>
        )}
      </div>

      {/* Engine download card (honest progress) */}
      {status && !installed && (
        <div
          className="rounded-xl p-4 flex flex-col gap-2"
          style={{ background: 'var(--color-bg-secondary, #141418)', border: '1px solid var(--color-border)' }}
        >
          <div className="flex items-center gap-2 text-sm" style={{ color: 'var(--color-text)' }}>
            <TriangleAlert size={16} style={{ color: 'var(--color-error, #ff5368)' }} />
            The Obscura browser engine is not installed yet.
          </div>
          <p className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>
            Download the official engine (~73 MB, Apache-2.0) from GitHub releases into{' '}
            <code style={{ color: 'var(--color-text-tertiary)' }}>~/.walmai/tools/obscura/</code>. Search and
            browsing stay 100% local — the engine runs on your WalmAI server.
          </p>
          {downloading ? (
            <div className="flex items-center gap-2 text-xs" style={{ color: 'var(--color-text-secondary)' }}>
              <Loader2 size={14} className="animate-spin" />
              Downloading… {(dlBytes / 1e6).toFixed(1)} MB
              {dlTotal > 0 ? ` of ${(dlTotal / 1e6).toFixed(1)} MB` : ''} received
            </div>
          ) : (
            <button
              onClick={onDownloadEngine}
              className="self-start flex items-center gap-2 px-3 py-2 rounded-lg text-sm font-medium cursor-pointer"
              style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent, #000)', border: 'none' }}
            >
              <Download size={14} /> Download engine
            </button>
          )}
          {status.download_error && (
            <p className="text-xs" style={{ color: 'var(--color-error, #ff5368)' }}>
              {status.download_error}
            </p>
          )}
        </div>
      )}

      {/* Address bar */}
      <div
        className="rounded-xl p-2 flex items-center gap-1"
        style={{ background: 'var(--color-bg-secondary, #141418)', border: '1px solid var(--color-border)' }}
      >
        <IconButton title="Back" disabled={hist.pos <= 0} onClick={() => goHistory(-1)}>
          <ArrowLeft size={16} />
        </IconButton>
        <IconButton title="Forward" disabled={hist.pos >= hist.items.length - 1} onClick={() => goHistory(1)}>
          <ArrowRight size={16} />
        </IconButton>
        <IconButton title="Reload" disabled={view.kind === 'idle'} onClick={reload}>
          <RefreshCw size={16} />
        </IconButton>
        <input
          value={address}
          onChange={(e) => setAddress(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') submit();
          }}
          placeholder="Search the web or type an address — everything stays inside WalmAI"
          className="flex-1 bg-transparent outline-none px-2 text-sm"
          style={{ color: 'var(--color-text)', border: 'none', fontFamily: 'var(--font-body)' }}
          aria-label="Address or search"
        />
        <button
          onClick={submit}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm font-medium cursor-pointer"
          style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent, #000)', border: 'none' }}
        >
          <Search size={14} /> Go
        </button>
      </div>

      {/* Status error (server unreachable etc.) */}
      {statusError && (
        <div
          className="flex items-start gap-2 px-3 py-2 rounded-lg text-sm"
          style={{ background: 'var(--color-error-bg, rgba(255,83,104,0.12))', color: 'var(--color-error, #ff5368)' }}
          role="alert"
        >
          <TriangleAlert size={16} style={{ marginTop: 2, flexShrink: 0 }} />
          <span>{statusError}</span>
        </div>
      )}

      {/* View area */}
      <div
        className="rounded-xl flex-1 overflow-y-auto p-4"
        style={{
          background: 'var(--color-bg-secondary, #141418)',
          border: '1px solid var(--color-border)',
          minHeight: 360,
          maxHeight: 'calc(100vh - 300px)',
        }}
      >
        {view.kind === 'idle' && (
          <div className="h-full flex flex-col items-center justify-center gap-3 text-center px-6 py-10">
            <Globe size={40} style={{ color: 'var(--color-text-tertiary)' }} />
            <p className="text-sm" style={{ color: 'var(--color-text-secondary)' }}>
              Search the web or type an address above.
            </p>
            <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
              Search results and pages are rendered by the Obscura engine on your WalmAI server — no
              external browser, on desktop or mobile.
            </p>
          </div>
        )}

        {view.kind === 'search' && (
          <div className="flex flex-col gap-3">
            {view.loading && (
              <div className="flex items-center gap-2 text-sm" style={{ color: 'var(--color-text-secondary)' }}>
                <Loader2 size={16} className="animate-spin" />
                Searching for “{view.query}” through the engine…
              </div>
            )}
            {view.error && (
              <div
                className="flex items-start gap-2 px-3 py-2 rounded-lg text-sm"
                style={{ background: 'var(--color-error-bg, rgba(255,83,104,0.12))', color: 'var(--color-error, #ff5368)' }}
                role="alert"
              >
                <TriangleAlert size={16} style={{ marginTop: 2, flexShrink: 0 }} />
                <span>{view.error}</span>
              </div>
            )}
            {!view.loading && !view.error && view.results.length === 0 && (
              <p className="text-sm" style={{ color: 'var(--color-text-secondary)' }}>
                No results. The engine reached the search page but found nothing to extract — try
                different wording.
              </p>
            )}
            {view.results.map((r, i) => (
              <div
                key={`${r.url}-${i}`}
                className="flex flex-col gap-0.5 pb-3 mb-3"
                style={{ borderBottom: i < view.results.length - 1 ? '1px solid var(--color-border-subtle)' : 'none' }}
              >
                <button
                  onClick={() => {
                    setAddress(r.url);
                    pushHistory(r.url);
                    void loadPage(r.url);
                  }}
                  className="text-left text-sm font-medium cursor-pointer"
                  style={{ background: 'none', border: 'none', padding: 0, color: 'var(--color-accent)' }}
                >
                  {r.title || r.url}
                </button>
                <span className="text-xs truncate" style={{ color: 'var(--color-text-tertiary)' }}>
                  {r.url}
                </span>
                {r.snippet && (
                  <span className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>
                    {r.snippet}
                  </span>
                )}
              </div>
            ))}
            {!view.loading && view.results.length > 0 && (
              <p className="text-xs" style={{ color: 'var(--color-text-tertiary)' }}>
                {view.results.length} results in {view.ms} ms — via {status?.engine ?? 'bing'} on Obscura
              </p>
            )}
          </div>
        )}

        {view.kind === 'page' && (
          <div className="flex flex-col gap-3">
            <div className="flex items-start gap-2">
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium truncate" style={{ color: 'var(--color-text)' }}>
                  {view.loading ? 'Loading…' : view.title || view.url}
                </p>
                <p className="text-xs truncate" style={{ color: 'var(--color-text-tertiary)' }}>
                  {view.url}
                  {!view.loading && view.ms > 0 && ` · rendered in ${view.ms} ms`}
                  {view.truncated && ' · content truncated at 4 MB'}
                </p>
              </div>
              <IconButton title="Engine screenshot" disabled={view.loading || !!view.error} onClick={takeScreenshot}>
                <Camera size={16} />
              </IconButton>
              <IconButton
                title={showSource ? 'Reading view' : 'Raw source'}
                disabled={view.loading || !!view.error || !view.content}
                onClick={() => setShowSource((s) => !s)}
              >
                <Code size={16} />
              </IconButton>
            </div>

            {view.error && (
              <div
                className="flex items-start gap-2 px-3 py-2 rounded-lg text-sm"
                style={{ background: 'var(--color-error-bg, rgba(255,83,104,0.12))', color: 'var(--color-error, #ff5368)' }}
                role="alert"
              >
                <TriangleAlert size={16} style={{ marginTop: 2, flexShrink: 0 }} />
                <span>{view.error}</span>
              </div>
            )}

            {shot.state === 'loading' && (
              <div className="flex items-center gap-2 text-xs" style={{ color: 'var(--color-text-secondary)' }}>
                <Loader2 size={14} className="animate-spin" /> Rendering screenshot with the engine…
              </div>
            )}
            {shot.state === 'error' && (
              <p className="text-xs" style={{ color: 'var(--color-error, #ff5368)' }}>
                Screenshot failed — the engine could not render this page.
              </p>
            )}
            {shot.state === 'ok' && (
              <img
                src={shot.src}
                alt={`Screenshot of ${view.url}`}
                style={{ maxWidth: '100%', borderRadius: 8, border: '1px solid var(--color-border)' }}
              />
            )}

            {view.loading && (
              <div className="flex items-center gap-2 text-sm" style={{ color: 'var(--color-text-secondary)' }}>
                <Loader2 size={16} className="animate-spin" />
                Fetching and rendering {view.url} through the engine…
              </div>
            )}

            {!view.loading && view.content && (
              showSource ? (
                <pre
                  className="text-xs overflow-x-auto whitespace-pre-wrap"
                  style={{ color: 'var(--color-text-secondary)', fontFamily: 'var(--font-mono, monospace)' }}
                >
                  {view.content.slice(0, 200_000)}
                </pre>
              ) : view.format === 'markdown' ? (
                <div className="prose prose-invert max-w-none text-sm" style={{ color: 'var(--color-text)' }}>
                  <ReactMarkdown remarkPlugins={[remarkGfm]} components={{ a: MarkdownLink }}>
                    {view.content}
                  </ReactMarkdown>
                </div>
              ) : (
                <pre
                  className="text-xs overflow-x-auto whitespace-pre-wrap"
                  style={{ color: 'var(--color-text-secondary)', fontFamily: 'var(--font-mono, monospace)' }}
                >
                  {view.content}
                </pre>
              )
            )}
            {!view.loading && !view.content && !view.error && (
              <p className="text-sm" style={{ color: 'var(--color-text-secondary)' }}>
                The engine returned an empty page for this URL.
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function IconButton({
  children,
  title,
  disabled,
  onClick,
}: {
  children: React.ReactNode;
  title: string;
  disabled?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      title={title}
      aria-label={title}
      disabled={disabled}
      onClick={onClick}
      className="flex items-center justify-center rounded-lg cursor-pointer transition-colors"
      style={{
        width: 34,
        height: 34,
        background: 'transparent',
        border: 'none',
        color: disabled ? 'var(--color-text-tertiary)' : 'var(--color-text-secondary)',
        opacity: disabled ? 0.4 : 1,
      }}
    >
      {children}
    </button>
  );
}
