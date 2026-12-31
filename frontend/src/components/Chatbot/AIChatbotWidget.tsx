import React, { useState, useEffect, useRef } from 'react';
import type {
  User,
  ChatMessage,
  ChatConversationSummary,
  ChatSource,
} from '../../types';
import {
  sendAIChatMessage,
  fetchAIConversations,
  fetchAIConversationMessages,
  renameAIConversation,
  archiveAIConversation,
  ApiRequestError,
} from '../../services/api';
import { SafeMarkdown } from './SafeMarkdown';
import {
  Sparkles,
  X,
  Minus,
  Send,
  Bot,
  User as UserIcon,
  AlertCircle,
  LogIn,
  Maximize2,
  Minimize2,
  History,
  Plus,
  BookOpen,
  Clock,
  Pencil,
  Archive,
  Check,
  ChevronDown,
  ChevronUp,
  ChevronRight,
  Hash,
} from 'lucide-react';

interface AIChatbotWidgetProps {
  isOpen: boolean;
  onToggle: () => void;
  currentUser: User | null;
  onOpenAuth: () => void;
  pendingPrompt?: string | null;
  onClearPendingPrompt?: () => void;
  launcherPositionClass?: string;
}

type VerifiedChatRole = 'guest' | 'customer' | 'seller' | 'support' | 'operations' | 'admin';

interface RolePersonaConfig {
  badge: string;
  subtitle: string;
  welcome: string;
  prompts: string[];
  supportsOrderFilter?: boolean;
}

const ROLE_CONFIGS: Record<VerifiedChatRole, RolePersonaConfig> = {
  guest: {
    badge: 'Guest',
    subtitle: 'Public Catalog & Marketplace Policies',
    welcome:
      "Hello! I'm the **MerchAI Hybrid RAG Assistant**.\n\nAs a guest, I can help you explore public products, categories, pricing, and platform return/shipping policies. Sign in anytime to unlock order tracking and saved conversation history.",
    prompts: [
      'Find organic snacks under ₹500',
      'What is your return and refund policy?',
      'How long does shipping take?',
    ],
  },
  customer: {
    badge: 'Customer',
    subtitle: 'Product Discovery, Orders & Policies',
    welcome:
      "Hello! I'm your **MerchAI Customer Copilot** powered by Hybrid RAG.\n\nI can answer questions about our product catalog, check your own orders, and explain return or shipping SLAs.",
    prompts: [
      'Where is my latest order?',
      'Recommend top-rated products under ₹1000',
      'What is the return policy window?',
    ],
  },
  seller: {
    badge: 'Seller',
    subtitle: 'Store Catalog, Inventory & Policy RAG',
    welcome:
      "Hello! I'm your **MerchAI Seller Copilot**.\n\nAsk me about your store products, stock levels, catalog optimization, or marketplace seller SLA policies.",
    prompts: [
      'Summarize my current product inventory and low-stock items',
      'Which of my products have the highest ratings?',
      'What is the seller dispatch SLA?',
    ],
  },
  support: {
    badge: 'Support',
    subtitle: 'Tickets, Order Triage & Policy Guidance',
    welcome:
      "Hello! I'm your **MerchAI Support Desk Copilot**.\n\nI can assist with open support tickets, order troubleshooting (optionally scoped by Order ID), and resolution guidelines.",
    prompts: [
      'Summarize open high-priority support tickets',
      'What is the refund SLA for damaged deliveries?',
      'How should delayed shipment escalations be handled?',
    ],
    supportsOrderFilter: true,
  },
  operations: {
    badge: 'Operations',
    subtitle: 'Logistics, Shipments & Inventory Overview',
    welcome:
      "Hello! I'm your **MerchAI Operations Copilot**.\n\nAsk me about warehouse inventory alerts, shipment bottlenecks, fulfillment status, or specific order logistics.",
    prompts: [
      'Give me an overview of low-stock and out-of-stock inventory',
      'Which shipments are delayed or pending pickup?',
      'What are our courier dispatch SLAs?',
    ],
    supportsOrderFilter: true,
  },
  admin: {
    badge: 'Admin',
    subtitle: 'Executive Analytics & Platform Governance',
    welcome:
      "Hello! I'm your **MerchAI Executive Admin Copilot**.\n\nI can query platform-wide analytics, marketplace health, seller governance insights, and operational metrics.",
    prompts: [
      'Summarize overall marketplace analytics and GMV trends',
      'Highlight top-performing categories and seller activity',
      'Are there any operational or support bottlenecks?',
    ],
  },
};

function resolveVerifiedRole(currentUser: User | null): VerifiedChatRole {
  if (!currentUser || !currentUser.role) return 'guest';
  const normalized = currentUser.role.toLowerCase();
  if (
    normalized === 'customer' ||
    normalized === 'seller' ||
    normalized === 'support' ||
    normalized === 'operations' ||
    normalized === 'admin'
  ) {
    return normalized;
  }
  return 'guest';
}

function createWelcomeMessage(role: VerifiedChatRole): ChatMessage {
  return {
    id: `welcome-${role}`,
    role: 'assistant',
    content: ROLE_CONFIGS[role].welcome,
  };
}

function formatSourceCitation(src: ChatSource, index: number): {
  title: string;
  meta: string;
  snippet?: string;
} {
  if (typeof src === 'string') {
    return { title: `Source ${index + 1}`, meta: src };
  }
  const title =
    (typeof src.title === 'string' && src.title) ||
    (typeof src.document === 'string' && src.document) ||
    (typeof src.source === 'string' && src.source) ||
    (typeof src.table === 'string' && `Table: ${src.table}`) ||
    `Reference ${index + 1}`;

  const metaParts: string[] = [];
  if (typeof src.source === 'string' && src.source !== title) metaParts.push(src.source);
  if (typeof src.table === 'string' && !title.includes(src.table)) metaParts.push(src.table);
  if (src.page !== undefined && src.page !== null) metaParts.push(`Page ${src.page}`);
  const score = typeof src.score === 'number' ? src.score : typeof src.similarity === 'number' ? src.similarity : null;
  if (score !== null) metaParts.push(`Score ${(score * 100).toFixed(0)}%`);

  const snippet =
    (typeof src.snippet === 'string' && src.snippet) ||
    (typeof src.content === 'string' && src.content) ||
    undefined;

  return {
    title,
    meta: metaParts.join(' · '),
    snippet: snippet ? snippet.slice(0, 220) : undefined,
  };
}

export function AIChatbotWidget({
  isOpen,
  onToggle,
  currentUser,
  onOpenAuth,
  pendingPrompt,
  onClearPendingPrompt,
  launcherPositionClass = 'bottom-6 right-6',
}: AIChatbotWidgetProps) {
  const verifiedRole = resolveVerifiedRole(currentUser);
  const roleConfig = ROLE_CONFIGS[verifiedRole];
  const isAuthenticated = Boolean(currentUser);

  const [messages, setMessages] = useState<ChatMessage[]>(() => [createWelcomeMessage(verifiedRole)]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [input, setInput] = useState('');
  const [orderIdFilter, setOrderIdFilter] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<{ message: string; isAuthError?: boolean } | null>(null);
  const [isMinimized, setIsMinimized] = useState(false);
  const [isExpanded, setIsExpanded] = useState(false);

  // Conversation history state (authenticated users only)
  const [showHistory, setShowHistory] = useState(false);
  const [conversations, setConversations] = useState<ChatConversationSummary[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [editingSessionId, setEditingSessionId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState('');

  // Per-message collapsible citations and technical details
  const [expandedSources, setExpandedSources] = useState<Record<string, boolean>>({});
  const [expandedTech, setExpandedTech] = useState<Record<string, boolean>>({});

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const prevUserKeyRef = useRef<string>(`${currentUser?.user_id || 'guest'}:${verifiedRole}`);

  // Reset all chat & session state when user logs in, logs out, or changes account
  useEffect(() => {
    const userKey = `${currentUser?.user_id || 'guest'}:${verifiedRole}`;
    if (prevUserKeyRef.current !== userKey) {
      prevUserKeyRef.current = userKey;
      setMessages([createWelcomeMessage(verifiedRole)]);
      setSessionId(null);
      setInput('');
      setOrderIdFilter('');
      setError(null);
      setConversations([]);
      setShowHistory(false);
      setHistoryError(null);
      setEditingSessionId(null);
      setExpandedSources({});
      setExpandedTech({});
    }
  }, [currentUser?.user_id, verifiedRole]);

  // Auto-scroll to latest message
  useEffect(() => {
    if (isOpen && !isMinimized && !showHistory) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages, loading, isOpen, isMinimized, showHistory]);

  // Focus input when opened
  useEffect(() => {
    if (isOpen && !isMinimized && !showHistory) {
      const t = setTimeout(() => inputRef.current?.focus(), 120);
      return () => clearTimeout(t);
    }
  }, [isOpen, isMinimized, showHistory]);

  // Handle pending prompt passed from storefront hero
  useEffect(() => {
    if (isOpen && pendingPrompt && pendingPrompt.trim()) {
      setIsMinimized(false);
      setShowHistory(false);
      setInput(pendingPrompt.trim());
      onClearPendingPrompt?.();
    }
  }, [isOpen, pendingPrompt, onClearPendingPrompt]);

  const loadConversations = async () => {
    if (!isAuthenticated) return;
    setHistoryLoading(true);
    setHistoryError(null);
    try {
      const items = await fetchAIConversations(false);
      setConversations(items);
    } catch (err: any) {
      if (err instanceof ApiRequestError && err.status === 401) {
        setError({ message: err.message, isAuthError: true });
      }
      setHistoryError(err?.message || 'Unable to load conversation history.');
    } finally {
      setHistoryLoading(false);
    }
  };

  const handleToggleHistory = () => {
    if (!isAuthenticated) {
      onOpenAuth();
      return;
    }
    const next = !showHistory;
    setShowHistory(next);
    if (next) {
      loadConversations();
    }
  };

  const handleNewConversation = () => {
    setSessionId(null);
    setMessages([createWelcomeMessage(verifiedRole)]);
    setError(null);
    setShowHistory(false);
    setExpandedSources({});
    setExpandedTech({});
  };

  const handleSelectConversation = async (targetSessionId: string) => {
    if (!isAuthenticated) return;
    setHistoryLoading(true);
    setHistoryError(null);
    setError(null);
    try {
      const loadedMsgs = await fetchAIConversationMessages(targetSessionId);
      setSessionId(targetSessionId);
      setMessages(loadedMsgs.length > 0 ? loadedMsgs : [createWelcomeMessage(verifiedRole)]);
      setShowHistory(false);
    } catch (err: any) {
      const isAuthError = err instanceof ApiRequestError && err.status === 401;
      setHistoryError(err?.message || 'Failed to load messages for this session.');
      if (isAuthError) {
        setError({ message: err.message, isAuthError: true });
      }
    } finally {
      setHistoryLoading(false);
    }
  };

  const handleSaveRename = async (targetSessionId: string) => {
    const trimmed = editingTitle.trim();
    if (!trimmed) {
      setEditingSessionId(null);
      return;
    }
    try {
      await renameAIConversation(targetSessionId, trimmed);
      setConversations((prev) =>
        prev.map((c) => (c.session_id === targetSessionId ? { ...c, title: trimmed } : c))
      );
      setEditingSessionId(null);
    } catch (err: any) {
      setHistoryError(err?.message || 'Failed to rename conversation.');
    }
  };

  const handleArchiveConversation = async (targetSessionId: string, e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      await archiveAIConversation(targetSessionId);
      setConversations((prev) => prev.filter((c) => c.session_id !== targetSessionId));
      if (sessionId === targetSessionId) {
        handleNewConversation();
      }
    } catch (err: any) {
      setHistoryError(err?.message || 'Failed to archive conversation.');
    }
  };

  const handleSendMessage = async (textToSend?: string) => {
    const rawContent = (textToSend ?? input).trim();
    if (!rawContent || loading) return;

    setError(null);
    setInput('');
    setShowHistory(false);

    const userMsg: ChatMessage = {
      id: `user-${Date.now()}`,
      role: 'user',
      content: rawContent,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };

    setMessages((prev) => [...prev, userMsg]);
    setLoading(true);

    try {
      const response = await sendAIChatMessage(
        rawContent,
        isAuthenticated ? sessionId : null,
        roleConfig.supportsOrderFilter ? orderIdFilter : null
      );

      if (isAuthenticated && response.session_id) {
        setSessionId(response.session_id);
      }

      const answerText = (response.answer || response.reply || '').trim() || 'No response received.';
      const assistantMsg: ChatMessage = {
        id: `ast-${Date.now()}`,
        role: 'assistant',
        content: answerText,
        sources: response.sources || [],
        found_context: response.found_context,
        retrieval_time: response.retrieval_time,
        generation_time: response.generation_time,
        response_time: response.response_time,
        userRole: response.role,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };

      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err: any) {
      const isAuthErr = err instanceof ApiRequestError && err.status === 401;
      setError({
        message: err?.message || 'AI service is temporarily unavailable. Please try again.',
        isAuthError: isAuthErr,
      });
    } finally {
      setLoading(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSendMessage();
    }
  };

  // 1. FLOATING LAUNCHER BUTTON
  if (!isOpen) {
    return (
      <button
        onClick={onToggle}
        className={`fixed ${launcherPositionClass} z-40 flex items-center space-x-2.5 px-4 py-3 bg-[#14213D] hover:bg-[#0B132B] text-white rounded-full shadow-2xl border border-[#FCA311]/40 transition-all transform hover:scale-105 active:scale-95 cursor-pointer group`}
        title="Open MerchAI Hybrid RAG Assistant"
        aria-label="Open AI Assistant"
      >
        <div className="relative">
          <div className="w-8 h-8 rounded-full bg-[#FCA311] flex items-center justify-center text-[#14213D] shadow-inner">
            <Sparkles className="w-4 h-4" />
          </div>
          <span className="absolute -top-1 -right-1 w-3 h-3 bg-emerald-500 rounded-full border-2 border-[#14213D]" />
        </div>
        <div className="text-left hidden sm:block">
          <p className="text-xs font-bold leading-tight font-['Space_Grotesk'] text-white">
            Merch<span className="text-[#FCA311]">AI</span> RAG
          </p>
          <p className="text-[10px] text-[#DCEAF0]/80">{roleConfig.badge} Assistant</p>
        </div>
      </button>
    );
  }

  // 2. MINIMIZED STATE BAR
  if (isMinimized) {
    return (
      <div className="fixed bottom-6 right-6 z-50 flex items-center justify-between w-72 bg-[#14213D] text-white p-3 rounded-2xl shadow-2xl border border-[#233554]">
        <div className="flex items-center space-x-2.5 cursor-pointer" onClick={() => setIsMinimized(false)}>
          <div className="w-6 h-6 rounded-lg bg-[#FCA311] flex items-center justify-center text-[#14213D]">
            <Sparkles className="w-3.5 h-3.5" />
          </div>
          <div>
            <span className="text-xs font-bold font-['Space_Grotesk'] block leading-tight">MerchAI RAG</span>
            <span className="text-[10px] text-[#DCEAF0]/75">{roleConfig.badge} Mode</span>
          </div>
        </div>
        <div className="flex items-center space-x-1">
          <button
            onClick={() => setIsMinimized(false)}
            className="p-1 hover:bg-white/10 rounded-lg text-[#DCEAF0] transition cursor-pointer"
            title="Expand"
          >
            <Maximize2 className="w-3.5 h-3.5" />
          </button>
          <button
            onClick={onToggle}
            className="p-1 hover:bg-white/10 rounded-lg text-[#DCEAF0] transition cursor-pointer"
            title="Close"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    );
  }

  // 3. FULL CHAT PANEL
  const panelSizeClass = isExpanded
    ? 'w-[96vw] sm:w-[680px] md:w-[760px] h-[82vh] max-h-[88vh]'
    : 'w-[94vw] sm:w-[450px] md:w-[480px] h-[620px] max-h-[85vh]';

  return (
    <div
      className={`fixed bottom-4 sm:bottom-6 right-3 sm:right-6 z-50 ${panelSizeClass} flex flex-col bg-white rounded-3xl shadow-2xl border border-[#DCEAF0] overflow-hidden transition-all`}
    >
      {/* HEADER */}
      <div className="flex items-center justify-between px-4 sm:px-5 py-3.5 bg-[#14213D] text-white border-b border-[#233554] shrink-0">
        <div className="flex items-center space-x-3 min-w-0">
          <div className="relative shrink-0">
            <div className="w-9 h-9 rounded-xl bg-[#FCA311] flex items-center justify-center text-[#14213D] shadow-md">
              <Bot className="w-5 h-5" />
            </div>
            <span className="absolute -bottom-0.5 -right-0.5 w-2.5 h-2.5 bg-emerald-400 rounded-full border-2 border-[#14213D]" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center space-x-1.5">
              <h3 className="font-bold text-sm text-white font-['Space_Grotesk'] tracking-tight truncate">
                Merch<span className="text-[#FCA311]">AI</span> Hybrid RAG
              </h3>
              <span className="text-[10px] px-2 py-0.5 rounded-full bg-[#FCA311]/20 text-[#FCA311] font-semibold border border-[#FCA311]/30">
                {roleConfig.badge}
              </span>
            </div>
            <p className="text-[11px] text-[#DCEAF0]/80 truncate">{roleConfig.subtitle}</p>
          </div>
        </div>

        <div className="flex items-center space-x-1 text-[#DCEAF0] shrink-0">
          <button
            onClick={handleNewConversation}
            className="p-1.5 hover:bg-white/10 rounded-xl transition cursor-pointer"
            title="New Conversation"
          >
            <Plus className="w-4 h-4" />
          </button>
          <button
            onClick={handleToggleHistory}
            className={`p-1.5 rounded-xl transition cursor-pointer ${
              showHistory ? 'bg-[#FCA311] text-[#14213D]' : 'hover:bg-white/10'
            }`}
            title={isAuthenticated ? 'Conversation History' : 'Sign in to view history'}
          >
            <History className="w-4 h-4" />
          </button>
          <button
            onClick={() => setIsExpanded((prev) => !prev)}
            className="p-1.5 hover:bg-white/10 rounded-xl transition cursor-pointer hidden sm:inline-flex"
            title={isExpanded ? 'Compact View' : 'Expand View'}
          >
            {isExpanded ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
          </button>
          <button
            onClick={() => setIsMinimized(true)}
            className="p-1.5 hover:bg-white/10 rounded-xl transition cursor-pointer"
            title="Minimize"
          >
            <Minus className="w-4 h-4" />
          </button>
          <button
            onClick={onToggle}
            className="p-1.5 hover:bg-white/10 rounded-xl transition cursor-pointer"
            title="Close Assistant"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* ACTIVE SESSION BAR */}
      {isAuthenticated && (
        <div className="px-4 py-1.5 bg-[#FAF9F6] border-b border-[#DCEAF0] flex items-center justify-between text-[10px] text-[#667085] shrink-0">
          <span className="truncate">
            {sessionId ? (
              <>
                Session: <span className="font-mono text-[#14213D] font-semibold">{sessionId.slice(0, 14)}…</span>
              </>
            ) : (
              'New conversation session (memory starts on first reply)'
            )}
          </span>
          {sessionId && (
            <button
              onClick={handleNewConversation}
              className="text-[#567C8D] hover:text-[#14213D] font-semibold cursor-pointer shrink-0 ml-2"
            >
              + Start Fresh
            </button>
          )}
        </div>
      )}

      {/* OPTIONAL ORDER ID SCOPE FOR SUPPORT / OPERATIONS */}
      {roleConfig.supportsOrderFilter && !showHistory && (
        <div className="px-4 py-2 bg-slate-50 border-b border-[#DCEAF0] flex items-center gap-2 shrink-0">
          <Hash className="w-3.5 h-3.5 text-[#567C8D] shrink-0" />
          <input
            type="text"
            value={orderIdFilter}
            onChange={(e) => setOrderIdFilter(e.target.value)}
            placeholder="Optional Order ID scope (e.g. ORD-1001)"
            className="flex-1 bg-white border border-[#DCEAF0] rounded-lg px-2.5 py-1 text-[11px] text-[#1F2937] placeholder-[#667085] focus:outline-none focus:border-[#567C8D]"
          />
          {orderIdFilter && (
            <button
              onClick={() => setOrderIdFilter('')}
              className="text-[10px] text-[#667085] hover:text-[#14213D] cursor-pointer"
            >
              Clear
            </button>
          )}
        </div>
      )}

      {/* ERROR BANNER */}
      {error && (
        <div className="px-4 py-2.5 bg-red-50 border-b border-red-200 text-[#B42318] text-xs flex items-center justify-between gap-2 shrink-0">
          <div className="flex items-center space-x-2 min-w-0">
            <AlertCircle className="w-4 h-4 shrink-0 text-[#B42318]" />
            <span className="break-words">{error.message}</span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {error.isAuthError && (
              <button
                onClick={onOpenAuth}
                className="px-2.5 py-1 bg-[#14213D] text-white rounded-lg text-[11px] font-bold flex items-center gap-1 cursor-pointer"
              >
                <LogIn className="w-3 h-3 text-[#FCA311]" />
                <span>Sign In</span>
              </button>
            )}
            <button
              onClick={() => setError(null)}
              className="text-xs font-bold hover:underline cursor-pointer"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {/* CONVERSATION HISTORY VIEW */}
      {showHistory ? (
        <div className="flex-1 p-4 overflow-y-auto bg-[#F5F1E8]/35 space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <h4 className="text-xs font-bold text-[#14213D] uppercase tracking-wider">
                Your Conversations
              </h4>
              <p className="text-[11px] text-[#667085]">
                Select a session to load history and continue chatting.
              </p>
            </div>
            <button
              onClick={() => setShowHistory(false)}
              className="text-xs font-semibold text-[#567C8D] hover:text-[#14213D] cursor-pointer"
            >
              Back to Chat
            </button>
          </div>

          {historyError && (
            <div className="p-2.5 rounded-xl bg-red-50 border border-red-200 text-xs text-[#B42318]">
              {historyError}
            </div>
          )}

          {historyLoading ? (
            <div className="py-12 text-center text-xs text-[#667085]">Loading conversation sessions...</div>
          ) : conversations.length === 0 ? (
            <div className="py-12 text-center space-y-2 bg-white rounded-2xl border border-[#DCEAF0] p-6">
              <History className="w-8 h-8 text-[#567C8D]/50 mx-auto" />
              <p className="text-xs font-semibold text-[#14213D]">No saved conversations yet</p>
              <p className="text-[11px] text-[#667085]">
                Start asking questions to create your first persistent RAG session.
              </p>
              <button
                onClick={handleNewConversation}
                className="mt-2 px-4 py-1.5 bg-[#14213D] text-white rounded-xl text-xs font-semibold cursor-pointer"
              >
                Start Conversation
              </button>
            </div>
          ) : (
            <div className="space-y-2">
              {conversations.map((conv) => {
                const isActive = sessionId === conv.session_id;
                const isEditing = editingSessionId === conv.session_id;

                return (
                  <div
                    key={conv.session_id}
                    onClick={() => !isEditing && handleSelectConversation(conv.session_id)}
                    className={`p-3 rounded-2xl border transition cursor-pointer flex items-center justify-between gap-2 ${
                      isActive
                        ? 'bg-[#14213D] text-white border-[#14213D]'
                        : 'bg-white hover:bg-[#FAF9F6] text-[#14213D] border-[#DCEAF0]'
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      {isEditing ? (
                        <div className="flex items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="text"
                            value={editingTitle}
                            onChange={(e) => setEditingTitle(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') handleSaveRename(conv.session_id);
                              if (e.key === 'Escape') setEditingSessionId(null);
                            }}
                            autoFocus
                            className="flex-1 px-2 py-1 rounded-lg bg-white text-[#14213D] border border-[#567C8D] text-xs"
                          />
                          <button
                            onClick={() => handleSaveRename(conv.session_id)}
                            className="p-1 rounded-lg bg-emerald-600 text-white cursor-pointer"
                            title="Save title"
                          >
                            <Check className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ) : (
                        <>
                          <p className="text-xs font-semibold truncate">{conv.title || 'Untitled Conversation'}</p>
                          <p
                            className={`text-[10px] mt-0.5 truncate ${
                              isActive ? 'text-[#DCEAF0]/80' : 'text-[#667085]'
                            }`}
                          >
                            {conv.updated_at || conv.created_at || conv.session_id}
                          </p>
                        </>
                      )}
                    </div>

                    {!isEditing && (
                      <div className="flex items-center gap-1 shrink-0" onClick={(e) => e.stopPropagation()}>
                        <button
                          onClick={() => {
                            setEditingSessionId(conv.session_id);
                            setEditingTitle(conv.title || '');
                          }}
                          className={`p-1.5 rounded-lg transition cursor-pointer ${
                            isActive ? 'hover:bg-white/15 text-[#DCEAF0]' : 'hover:bg-slate-100 text-[#667085]'
                          }`}
                          title="Rename conversation"
                        >
                          <Pencil className="w-3.5 h-3.5" />
                        </button>
                        <button
                          onClick={(e) => handleArchiveConversation(conv.session_id, e)}
                          className={`p-1.5 rounded-lg transition cursor-pointer ${
                            isActive ? 'hover:bg-white/15 text-[#FCA311]' : 'hover:bg-rose-50 text-rose-600'
                          }`}
                          title="Archive conversation"
                        >
                          <Archive className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      ) : (
        /* MESSAGES SCROLL CONTAINER */
        <div className="flex-1 p-4 overflow-y-auto space-y-4 bg-[#F5F1E8]/35">
          {messages.map((msg, idx) => {
            const isUser = msg.role === 'user';
            const msgKey = msg.id || `msg-${idx}`;
            const hasSources = !isUser && Array.isArray(msg.sources) && msg.sources.length > 0;
            const hasTiming =
              !isUser &&
              (msg.response_time !== undefined && msg.response_time !== null ||
                msg.retrieval_time !== undefined && msg.retrieval_time !== null ||
                msg.generation_time !== undefined && msg.generation_time !== null);
            const sourcesOpen = Boolean(expandedSources[msgKey]);
            const techOpen = Boolean(expandedTech[msgKey]);

            return (
              <div
                key={msgKey}
                className={`flex flex-col ${isUser ? 'items-end' : 'items-start'} space-y-1.5`}
              >
                {/* Message Bubble */}
                <div className="flex items-start space-x-2 max-w-[90%]">
                  {!isUser && (
                    <div className="w-6 h-6 rounded-lg bg-[#567C8D] flex items-center justify-center text-white shrink-0 mt-1 shadow-2xs">
                      <Sparkles className="w-3.5 h-3.5 text-[#FCA311]" />
                    </div>
                  )}

                  <div
                    className={`p-3.5 rounded-2xl text-xs leading-relaxed shadow-xs ${
                      isUser
                        ? 'bg-[#14213D] text-white rounded-tr-xs whitespace-pre-wrap'
                        : 'bg-white text-[#1F2937] border border-[#DCEAF0] rounded-tl-xs'
                    }`}
                  >
                    {isUser ? (
                      <p>{msg.content}</p>
                    ) : (
                      <SafeMarkdown content={msg.content} />
                    )}

                    {/* Citations & Technical Details Controls */}
                    {(hasSources || hasTiming) && (
                      <div className="mt-2.5 pt-2 border-t border-[#DCEAF0]/70 flex flex-wrap items-center gap-2 text-[10px]">
                        {hasSources && (
                          <button
                            onClick={() =>
                              setExpandedSources((prev) => ({ ...prev, [msgKey]: !prev[msgKey] }))
                            }
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-[#FAF9F6] hover:bg-[#DCEAF0]/60 border border-[#DCEAF0] text-[#14213D] font-semibold cursor-pointer"
                          >
                            <BookOpen className="w-3 h-3 text-[#567C8D]" />
                            <span>Sources ({msg.sources!.length})</span>
                            {sourcesOpen ? (
                              <ChevronUp className="w-3 h-3" />
                            ) : (
                              <ChevronDown className="w-3 h-3" />
                            )}
                          </button>
                        )}

                        {hasTiming && (
                          <button
                            onClick={() =>
                              setExpandedTech((prev) => ({ ...prev, [msgKey]: !prev[msgKey] }))
                            }
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-slate-50 hover:bg-slate-100 border border-slate-200 text-[#667085] font-medium cursor-pointer"
                          >
                            <Clock className="w-3 h-3" />
                            <span>
                              {typeof msg.response_time === 'number'
                                ? `${msg.response_time.toFixed(2)}s`
                                : 'Details'}
                            </span>
                            {techOpen ? (
                              <ChevronUp className="w-3 h-3" />
                            ) : (
                              <ChevronDown className="w-3 h-3" />
                            )}
                          </button>
                        )}
                      </div>
                    )}

                    {/* Expanded Sources Citations */}
                    {hasSources && sourcesOpen && (
                      <div className="mt-2 space-y-1.5 pt-2 border-t border-[#DCEAF0]/60">
                        {msg.sources!.map((src, sIdx) => {
                          const formatted = formatSourceCitation(src, sIdx);
                          return (
                            <div
                              key={sIdx}
                              className="p-2 rounded-xl bg-[#FAF9F6] border border-[#DCEAF0] text-[11px] space-y-0.5"
                            >
                              <div className="font-semibold text-[#14213D]">{formatted.title}</div>
                              {formatted.meta && (
                                <div className="text-[10px] text-[#567C8D] font-mono">{formatted.meta}</div>
                              )}
                              {formatted.snippet && (
                                <p className="text-[10px] text-[#667085] leading-snug">{formatted.snippet}</p>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}

                    {/* Expanded Technical Timing Section */}
                    {hasTiming && techOpen && (
                      <div className="mt-2 p-2 rounded-xl bg-slate-50 border border-slate-200 text-[10px] text-[#475467] grid grid-cols-2 gap-x-3 gap-y-1 font-mono">
                        <span>Role: {msg.userRole || verifiedRole}</span>
                        <span>Context: {msg.found_context ? 'Matched' : 'None'}</span>
                        {typeof msg.retrieval_time === 'number' && (
                          <span>Retrieval: {msg.retrieval_time.toFixed(2)}s</span>
                        )}
                        {typeof msg.generation_time === 'number' && (
                          <span>Generation: {msg.generation_time.toFixed(2)}s</span>
                        )}
                        {typeof msg.response_time === 'number' && (
                          <span className="col-span-2">Total: {msg.response_time.toFixed(2)}s</span>
                        )}
                      </div>
                    )}

                    {/* Guest sign-in nudge on welcome message */}
                    {!isUser && !isAuthenticated && idx === 0 && (
                      <div className="mt-2.5 pt-2 border-t border-[#DCEAF0]/60 flex items-center justify-between">
                        <span className="text-[11px] text-[#667085]">Sign in for personalized RAG & history:</span>
                        <button
                          onClick={onOpenAuth}
                          className="px-3 py-1 bg-[#14213D] hover:bg-[#0B132B] text-white rounded-lg text-[11px] font-bold transition flex items-center space-x-1 cursor-pointer"
                        >
                          <LogIn className="w-3 h-3 text-[#FCA311]" />
                          <span>Sign In</span>
                        </button>
                      </div>
                    )}
                  </div>

                  {isUser && (
                    <div className="w-6 h-6 rounded-lg bg-[#14213D] flex items-center justify-center text-[#FCA311] shrink-0 mt-1 shadow-2xs">
                      <UserIcon className="w-3.5 h-3.5" />
                    </div>
                  )}
                </div>

                {msg.timestamp && (
                  <span className="text-[10px] text-[#667085] px-8">{msg.timestamp}</span>
                )}
              </div>
            );
          })}

          {/* ROLE QUICK STARTER PROMPTS (Shown when conversation is fresh) */}
          {messages.length === 1 && !loading && (
            <div className="flex flex-wrap gap-1.5 ml-8 pt-1">
              {roleConfig.prompts.map((promptText, pIdx) => (
                <button
                  key={pIdx}
                  onClick={() => handleSendMessage(promptText)}
                  className="px-2.5 py-1 bg-white hover:bg-[#FAF9F6] border border-[#DCEAF0] text-[#14213D] rounded-full text-[11px] font-medium transition flex items-center space-x-1 cursor-pointer shadow-2xs"
                >
                  <span>{promptText}</span>
                  <ChevronRight className="w-2.5 h-2.5 text-[#667085]" />
                </button>
              ))}
            </div>
          )}

          {/* LOADING INDICATOR */}
          {loading && (
            <div className="flex items-start space-x-2">
              <div className="w-6 h-6 rounded-lg bg-[#567C8D] flex items-center justify-center text-white shrink-0 mt-1 shadow-2xs">
                <Sparkles className="w-3.5 h-3.5 text-[#FCA311] animate-pulse" />
              </div>
              <div className="p-3.5 bg-white border border-[#DCEAF0] rounded-2xl rounded-tl-xs shadow-xs">
                <div className="flex items-center space-x-2">
                  <div className="flex space-x-1">
                    <div className="w-2 h-2 bg-[#567C8D] rounded-full animate-bounce [animation-delay:-0.3s]" />
                    <div className="w-2 h-2 bg-[#567C8D] rounded-full animate-bounce [animation-delay:-0.15s]" />
                    <div className="w-2 h-2 bg-[#567C8D] rounded-full animate-bounce" />
                  </div>
                  <span className="text-[11px] text-[#667085] font-medium">
                    Querying {roleConfig.badge} Hybrid RAG...
                  </span>
                </div>
              </div>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>
      )}

      {/* INPUT FORM */}
      <div className="p-3 bg-white border-t border-[#DCEAF0] shrink-0">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleSendMessage();
          }}
          className="flex items-center space-x-2"
        >
          <input
            ref={inputRef}
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            maxLength={4000}
            placeholder={`Ask ${roleConfig.badge} AI anything...`}
            disabled={loading}
            className="flex-1 bg-[#FAF9F6] border border-[#DCEAF0] rounded-xl px-3.5 py-2.5 text-xs text-[#1F2937] placeholder-[#667085] focus:outline-none focus:border-[#567C8D] focus:ring-1 focus:ring-[#567C8D] transition"
          />

          <button
            type="submit"
            disabled={loading || !input.trim()}
            className="p-2.5 bg-[#14213D] hover:bg-[#0B132B] disabled:bg-[#DCEAF0] text-white disabled:text-[#667085] rounded-xl transition shadow-xs flex items-center justify-center cursor-pointer disabled:cursor-not-allowed"
            title="Send Message"
          >
            <Send className="w-4 h-4 text-[#FCA311]" />
          </button>
        </form>

        <div className="flex items-center justify-between text-[10px] text-[#667085] px-1 pt-1.5">
          <span>Press Enter to send</span>
          <span className="font-mono">{input.length}/4000</span>
        </div>
      </div>
    </div>
  );
}
