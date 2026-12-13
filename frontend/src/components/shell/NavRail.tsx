/**
 * NavRail — the collapsible left navigation rail (master prompt §6).
 * Groups: main (Home / New conversation / Conversations), assistant
 * (Voice / Models / Agents), data (Knowledge / Files / Activity), system
 * (Settings). Collapsed = icon rail with tooltips; expanded = labelled.
 */

import { useNavigate, useLocation } from 'react-router';
import {
  Home,
  PlusSquare,
  MessagesSquare,
  AudioLines,
  Cpu,
  Bot,
  ScanEye,
  Globe,
  Database,
  FolderOpen,
  ScrollText,
  Settings,
  ChevronsLeft,
  ChevronsRight,
  Workflow,
  Users,
  Sparkles,
} from 'lucide-react';
import { useAppStore } from '../../lib/store';

interface NavItem {
  path?: string;
  label: string;
  icon: React.ComponentType<{ size?: number | string; style?: React.CSSProperties }>;
  action?: 'new-chat';
}

const NAV_GROUPS: NavItem[][] = [
  [
    { path: '/', label: 'Home', icon: Home },
    { label: 'New Conversation', icon: PlusSquare, action: 'new-chat' },
    { path: '/conversations', label: 'Conversations', icon: MessagesSquare },
  ],
  [
    { path: '/voice', label: 'Voice Assistant', icon: AudioLines },
    { path: '/vision', label: 'Vision', icon: ScanEye },
    { path: '/browser', label: 'Browser', icon: Globe },
    { path: '/models', label: 'AI Models', icon: Cpu },
    { path: '/agents', label: 'Agents', icon: Bot },
  ],
  [
    { path: '/workflows', label: 'Workflows', icon: Workflow },
    { path: '/teams', label: 'Teams', icon: Users },
    { path: '/skills', label: 'Skills', icon: Sparkles },
  ],
  [
    { path: '/knowledge', label: 'Knowledge', icon: Database },
    { path: '/files', label: 'Files', icon: FolderOpen },
    { path: '/activity', label: 'Activity', icon: ScrollText },
  ],
  [
    { path: '/settings', label: 'Settings', icon: Settings },
  ],
];

export function NavRail() {
  const navigate = useNavigate();
  const location = useLocation();
  const sidebarOpen = useAppStore((s) => s.sidebarOpen);
  const toggleSidebar = useAppStore((s) => s.toggleSidebar);
  const messages = useAppStore((s) => s.messages);
  const createConversation = useAppStore((s) => s.createConversation);
  const selectedModel = useAppStore((s) => s.selectedModel);

  const handleNewChat = () => {
    // Don't create a new chat if the current one is empty.
    if (messages.length === 0) {
      navigate('/chat');
      return;
    }
    createConversation(selectedModel);
    navigate('/chat');
  };

  const isActive = (item: NavItem): boolean => {
    if (!item.path) return false;
    if (item.path === '/') return location.pathname === '/';
    return location.pathname === item.path || location.pathname.startsWith(item.path + '/');
  };

  return (
    <aside
      className="hidden md:flex flex-col shrink-0 transition-all duration-200 ease-in-out overflow-hidden relative z-30"
      style={{
        width: sidebarOpen ? 216 : 60,
        background: 'var(--color-sidebar)',
        backdropFilter: 'blur(20px)',
        WebkitBackdropFilter: 'blur(20px)',
        borderRight: '1px solid var(--color-border)',
      }}
    >
      <nav className="flex-1 overflow-y-auto overflow-x-hidden px-2 py-3 flex flex-col gap-1">
        {NAV_GROUPS.map((group, gi) => (
          <div key={gi} className="flex flex-col gap-0.5" style={{ marginTop: gi > 0 ? 6 : 0, paddingTop: gi > 0 ? 6 : 0, borderTop: gi > 0 ? '1px solid var(--color-border-subtle)' : undefined }}>
            {group.map((item) => {
              const active = isActive(item);
              const Icon = item.icon;
              return (
                <button
                  key={item.label}
                  onClick={() => (item.action === 'new-chat' ? handleNewChat() : navigate(item.path!))}
                  className="relative flex items-center gap-3 rounded-lg transition-colors cursor-pointer w-full text-left"
                  style={{
                    padding: sidebarOpen ? '0.5rem 0.75rem' : '0.5rem 0',
                    justifyContent: sidebarOpen ? 'flex-start' : 'center',
                    background: active ? 'var(--color-accent-subtle)' : 'transparent',
                    color: active ? 'var(--color-text)' : 'var(--color-text-secondary)',
                    fontWeight: active ? 500 : 400,
                    fontSize: '0.8125rem',
                  }}
                  title={item.label}
                  onMouseEnter={(e) => {
                    if (!active) e.currentTarget.style.background = 'var(--color-bg-secondary)';
                  }}
                  onMouseLeave={(e) => {
                    if (!active) e.currentTarget.style.background = 'transparent';
                  }}
                >
                  {active && (
                    <span
                      aria-hidden="true"
                      className="absolute left-0 top-1.5 bottom-1.5 w-[2px] rounded-full"
                      style={{ background: 'var(--color-accent)', boxShadow: '0 0 8px var(--color-accent-glow)' }}
                    />
                  )}
                  <Icon size={17} style={active ? { color: 'var(--color-accent)' } : undefined} />
                  {sidebarOpen && <span className="truncate">{item.label}</span>}
                </button>
              );
            })}
          </div>
        ))}
      </nav>

      {/* Collapse toggle */}
      <div className="px-2 pb-3 pt-1" style={{ borderTop: '1px solid var(--color-border-subtle)' }}>
        <button
          onClick={toggleSidebar}
          className="flex items-center gap-3 rounded-lg transition-colors cursor-pointer w-full"
          style={{
            padding: sidebarOpen ? '0.5rem 0.75rem' : '0.5rem 0',
            justifyContent: sidebarOpen ? 'flex-start' : 'center',
            color: 'var(--color-text-tertiary)',
            fontSize: '0.75rem',
            background: 'transparent',
            border: 'none',
          }}
          title={sidebarOpen ? 'Collapse' : 'Expand'}
        >
          {sidebarOpen ? <ChevronsLeft size={16} /> : <ChevronsRight size={16} />}
          {sidebarOpen && <span className="hud-label" style={{ fontSize: '0.625rem' }}>Collapse</span>}
        </button>
      </div>
    </aside>
  );
}