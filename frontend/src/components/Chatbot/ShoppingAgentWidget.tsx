import React, { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  BookOpen,
  Bot,
  ChevronDown,
  ChevronRight,
  ChevronUp,
  LogIn,
  Maximize2,
  Minimize2,
  Minus,
  Plus,
  RefreshCw,
  Send,
  ShieldAlert,
  Sparkles,
  Tag,
  User as UserIcon,
  X,
} from 'lucide-react';
import type {
  ShoppingAgentMessage,
  ShoppingAgentUIContext,
  User,
} from '../../types';
import { sendShoppingAgentMessage } from '../../services/api';
import { SafeMarkdown } from './SafeMarkdown';
import {
  ShoppingAgentComparisonTable,
  ShoppingAgentProductCards,
  ShoppingAgentReviewCard,
} from './ShoppingAgentCards';
import {
  computeNextSessionState,
  createResetSessionState,
  formatShoppingSourceCitation,
  INITIAL_SHOPPING_SESSION_STATE,
  mapShoppingAgentError,
  resolveDisplayProductsForMessage,
  type FriendlyShoppingError,
  type ShoppingAgentSessionState,
} from './ShoppingAgentSessionHelper';

interface ShoppingAgentWidgetProps {
  isOpen: boolean;
  onToggle: () => void;
  currentUser: User | null;
  onOpenAuth: () => void;
  onInspectProduct?: (productId: string) => void;
  uiContext?: ShoppingAgentUIContext | null;
  pendingPrompt?: string | null;
  onClearPendingPrompt?: () => void;
}

const STARTER_PROMPTS = [
  'Show me smartphones under 20000.',
  'Compare two laptops.',
  'What do customers dislike about this product?',
  'Recommend products based on my preferences.',
  'What is the return policy?',
  'What is the status of my recent orders?',
];

function createWelcomeMessage(): ShoppingAgentMessage {
  return {
    id: 'sa-welcome',
    role: 'assistant',
    content:
      "Hi! I'm your **MerchAI Shopping Agent**.\n\nAsk me to **search live inventory**, **compare products side-by-side**, **summarize customer reviews**, **recommend items from your preferences**, or answer **return, delivery & order questions**.",
  };
}

export const ShoppingAgentWidget: React.FC<ShoppingAgentWidgetProps> = ({
  isOpen,
  onToggle,
  currentUser,
  onOpenAuth,
  onInspectProduct,
  uiContext,
  pendingPrompt,
  onClearPendingPrompt,
}) => {
  const isAuthenticated = Boolean(currentUser);
  const isCustomer = currentUser?.role?.toLowerCase() === 'customer';

  const [messages, setMessages] = useState<ShoppingAgentMessage[]>(() => [createWelcomeMessage()]);
  const [sessionState, setSessionState] = useState<ShoppingAgentSessionState>(
    INITIAL_SHOPPING_SESSION_STATE
  );
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [errorState, setErrorState] = useState<FriendlyShoppingError | null>(null);
  const [failedPrompt, setFailedPrompt] = useState<string | null>(null);
  const [isMinimized, setIsMinimized] = useState(false);
  const [isExpanded, setIsExpanded] = useState(false);
  const [expandedSources, setExpandedSources] = useState<Record<string, boolean>>({});

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const userKey = `${currentUser?.user_id || 'guest'}:${currentUser?.role || 'guest'}`;
  const prevUserKeyRef = useRef<string>(userKey);

  // Reset independent session IDs & conversation when customer logs in, logs out, or switches user
  useEffect(() => {
    if (prevUserKeyRef.current !== userKey) {
      prevUserKeyRef.current = userKey;
      setMessages([createWelcomeMessage()]);
      setSessionState(INITIAL_SHOPPING_SESSION_STATE);
      setInput('');
      setErrorState(null);
      setFailedPrompt(null);
      setExpandedSources({});
    }
  }, [userKey]);

  useEffect(() => {
    if (isOpen && !isMinimized) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages, loading, isOpen, isMinimized]);

  useEffect(() => {
    if (isOpen && !isMinimized && isCustomer) {
      setTimeout(() => inputRef.current?.focus(), 120);
    }
  }, [isOpen, isMinimized, isCustomer]);

  const handleNewConversation = () => {
    setMessages([createWelcomeMessage()]);
    setSessionState(createResetSessionState());
    setErrorState(null);
    setFailedPrompt(null);
    setExpandedSources({});
    setInput('');
  };

  const handleSendMessage = async (overrideText?: string, isRetry = false) => {
    const cleanText = (overrideText ?? input).trim();
    if (!cleanText || loading) return;

    if (!isAuthenticated) {
      onOpenAuth();
      return;
    }

    if (!isCustomer) {
      setErrorState({
        message: `Your account role is '${currentUser?.role}'. Only customer accounts can access the AI Shopping Agent.`,
        isAuthError: false,
        isRoleRestricted: true,
        isUnavailable: false,
        canRetry: false,
      });
      return;
    }

    setErrorState(null);
    setFailedPrompt(null);

    if (!isRetry) {
      const userMsg: ShoppingAgentMessage = {
        id: `u-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        role: 'user',
        content: cleanText,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };
      setMessages((prev) => [...prev, userMsg]);
      if (!overrideText) setInput('');
    }

    setLoading(true);
    try {
      const response = await sendShoppingAgentMessage({
        message: cleanText,
        session_id: sessionState.sessionId,
        rag_session_id: sessionState.ragSessionId,
        new_conversation: sessionState.pendingNewConversation,
        context:
          uiContext && (uiContext.current_product_id || uiContext.product_name)
            ? {
                current_product_id: uiContext.current_product_id,
                product_name: uiContext.product_name,
              }
            : null,
      });

      setSessionState((prev) => computeNextSessionState(prev, response));

      const assistantMsg: ShoppingAgentMessage = {
        id: `a-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        role: 'assistant',
        content: response.answer || 'Here is what I found for you.',
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        intent: response.intent,
        products: response.products || [],
        comparison: response.comparison || null,
        review_analysis: response.review_analysis || null,
        sources: response.sources || [],
        tools_used: response.tools_used || [],
        status: response.status,
        error: response.error || null,
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      const mapped = mapShoppingAgentError(err);
      setErrorState(mapped);
      if (mapped.canRetry) {
        setFailedPrompt(cleanText);
      }
    } finally {
      setLoading(false);
    }
  };

  // Dispatch external prompts (e.g., from CustomerView Product Details or Hero CTA)
  useEffect(() => {
    if (isOpen && pendingPrompt && pendingPrompt.trim()) {
      const promptToSend = pendingPrompt.trim();
      onClearPendingPrompt?.();
      setIsMinimized(false);
      handleSendMessage(promptToSend);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, pendingPrompt]);

  // 1. FLOATING LAUNCHER BUTTON
  if (!isOpen) {
    return (
      <button
        type="button"
        onClick={onToggle}
        data-testid="shopping-agent-launcher"
        className="fixed bottom-6 right-6 z-40 flex items-center space-x-2.5 px-4 py-3 bg-[#14213D] hover:bg-[#0B132B] text-white rounded-full shadow-2xl border border-[#FCA311]/60 transition-all transform hover:scale-105 active:scale-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FCA311] focus-visible:ring-offset-2 cursor-pointer group"
        title="Open AI Shopping Agent"
        aria-label="Open AI Shopping Agent"
      >
        <div className="relative">
          <div className="w-8 h-8 rounded-full bg-[#FCA311] flex items-center justify-center text-[#14213D] shadow-inner">
            <Sparkles className="w-4 h-4" />
          </div>
          <span className="absolute -top-1 -right-1 w-3 h-3 bg-emerald-500 rounded-full border-2 border-[#14213D]" />
        </div>
        <div className="text-left hidden sm:block">
          <p className="text-xs font-bold leading-tight font-['Space_Grotesk'] text-white">
            AI Shopping <span className="text-[#FCA311]">Agent</span>
          </p>
          <p className="text-[10px] text-[#DCEAF0]/85">Search, Compare & Policies</p>
        </div>
      </button>
    );
  }

  // 2. MINIMIZED BAR
  if (isMinimized) {
    return (
      <div
        role="region"
        aria-label="Minimized AI Shopping Agent"
        className="fixed bottom-6 right-6 z-50 flex items-center justify-between w-72 bg-[#14213D] text-white p-3 rounded-2xl shadow-2xl border border-[#233554]"
      >
        <button
          type="button"
          className="flex items-center space-x-2.5 cursor-pointer text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FCA311] rounded-lg pr-2"
          onClick={() => setIsMinimized(false)}
          aria-label="Restore AI Shopping Agent"
        >
          <div className="w-6 h-6 rounded-lg bg-[#FCA311] flex items-center justify-center text-[#14213D]">
            <Sparkles className="w-3.5 h-3.5" />
          </div>
          <div>
            <span className="text-xs font-bold font-['Space_Grotesk'] block leading-tight">
              AI Shopping Agent
            </span>
            <span className="text-[10px] text-[#DCEAF0]/75">Customer Assistant</span>
          </div>
        </button>
        <div className="flex items-center space-x-1">
          <button
            type="button"
            onClick={() => setIsMinimized(false)}
            className="p-1 hover:bg-white/10 rounded-lg text-[#DCEAF0] transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FCA311]"
            title="Restore"
            aria-label="Restore Shopping Agent"
          >
            <Maximize2 className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={onToggle}
            className="p-1 hover:bg-white/10 rounded-lg text-[#DCEAF0] transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FCA311]"
            title="Close"
            aria-label="Close Shopping Agent"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    );
  }

  // 3. EXPANDABLE CHAT PANEL (Mobile-responsive)
  const panelSizeClass = isExpanded
    ? 'w-[calc(100vw-1rem)] sm:w-[700px] lg:w-[820px] h-[min(86vh,780px)]'
    : 'w-[calc(100vw-1rem)] sm:w-[460px] md:w-[500px] h-[min(640px,84vh)]';

  return (
    <div
      role="dialog"
      aria-modal="false"
      aria-label="AI Shopping Agent"
      data-testid="shopping-agent-panel"
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          onToggle();
        }
      }}
      className={`fixed bottom-3 sm:bottom-6 right-2 sm:right-6 z-50 ${panelSizeClass} flex flex-col bg-white rounded-3xl shadow-2xl border border-[#DCEAF0] overflow-hidden transition-all`}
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
                AI Shopping <span className="text-[#FCA311]">Agent</span>
              </h3>
              <span className="hidden sm:inline-flex whitespace-nowrap shrink-0 text-[10px] px-2 py-0.5 rounded-full bg-[#FCA311]/20 text-[#FCA311] font-semibold border border-[#FCA311]/30">
                Read-Only V1
              </span>
            </div>
            <p className="text-[11px] text-[#DCEAF0]/80 truncate">
              Catalog Search, Reviews, Comparisons & Policies
            </p>
          </div>
        </div>

        <div className="flex items-center space-x-1 text-[#DCEAF0] shrink-0">
          <button
            type="button"
            onClick={handleNewConversation}
            className="px-2 py-1 hover:bg-white/10 rounded-xl transition cursor-pointer flex items-center space-x-1 text-[11px] font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FCA311]"
            title="New Conversation"
            aria-label="New Conversation"
          >
            <Plus className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">New Chat</span>
          </button>
          <button
            type="button"
            onClick={() => setIsExpanded((prev) => !prev)}
            className="p-1.5 hover:bg-white/10 rounded-xl transition cursor-pointer hidden sm:inline-flex focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FCA311]"
            title={isExpanded ? 'Compact View' : 'Expand View'}
            aria-label={isExpanded ? 'Compact View' : 'Expand View'}
          >
            {isExpanded ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
          </button>
          <button
            type="button"
            onClick={() => setIsMinimized(true)}
            className="p-1.5 hover:bg-white/10 rounded-xl transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FCA311]"
            title="Minimize"
            aria-label="Minimize"
          >
            <Minus className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={onToggle}
            className="p-1.5 hover:bg-white/10 rounded-xl transition cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FCA311]"
            title="Close Assistant"
            aria-label="Close Assistant"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* DUAL SESSION & PRODUCT CONTEXT STATUS BAR */}
      <div className="px-4 py-1.5 bg-[#FAF9F6] border-b border-[#DCEAF0] flex flex-wrap items-center justify-between gap-2 text-[10px] text-[#667085] shrink-0">
        <div className="flex items-center flex-wrap gap-2 min-w-0">
          <span className="truncate">
            Agent:{' '}
            <span className="font-mono font-semibold text-[#14213D]">
              {sessionState.sessionId ? `${sessionState.sessionId.slice(0, 8)}…` : 'Fresh'}
            </span>
          </span>
          <span className="text-[#DCEAF0]">|</span>
          <span className="truncate">
            RAG:{' '}
            <span className="font-mono font-semibold text-[#567C8D]">
              {sessionState.ragSessionId ? `${sessionState.ragSessionId.slice(0, 8)}…` : 'On demand'}
            </span>
          </span>
        </div>

        {uiContext?.current_product_id && (
          <span className="inline-flex items-center space-x-1 px-2 py-0.5 rounded-full bg-[#DCEAF0]/60 text-[#14213D] font-semibold max-w-[200px] truncate">
            <Tag className="w-2.5 h-2.5 text-[#567C8D] shrink-0" />
            <span className="truncate">{uiContext.product_name || uiContext.current_product_id}</span>
          </span>
        )}
      </div>

      {/* AUTH OR CUSTOMER-ROLE NOTICE BANNER */}
      {!isAuthenticated && (
        <div className="mx-3 mt-3 p-3 bg-[#FFF7EB] border border-[#FCA311]/40 rounded-2xl flex items-center justify-between gap-3 text-xs shrink-0">
          <div className="flex items-start space-x-2 text-[#14213D]">
            <LogIn className="w-4 h-4 text-[#FCA311] shrink-0 mt-0.5" />
            <div>
              <p className="font-bold">Customer Sign-In Required</p>
              <p className="text-[11px] text-[#667085]">
                Sign in with a verified customer account to query live inventory, reviews, and your orders.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onOpenAuth}
            className="px-3 py-1.5 bg-[#14213D] hover:bg-[#0B132B] text-white rounded-xl text-[11px] font-bold transition shrink-0 cursor-pointer"
          >
            Sign In
          </button>
        </div>
      )}

      {isAuthenticated && !isCustomer && (
        <div className="mx-3 mt-3 p-3 bg-amber-50 border border-amber-200 rounded-2xl flex items-start space-x-2 text-xs text-amber-900 shrink-0">
          <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5" />
          <div>
            <p className="font-bold">Customer Account Only</p>
            <p className="text-[11px]">
              You are signed in as <span className="font-semibold">{currentUser?.role}</span>. Switch to a
              customer account to use the AI Shopping Agent.
            </p>
          </div>
        </div>
      )}

      {/* ERROR BANNER WITH RETRY */}
      {errorState && (
        <div
          role="alert"
          className="mx-3 mt-3 p-2.5 bg-red-50 border border-red-200 rounded-2xl flex items-center justify-between gap-2 text-xs text-red-700 shrink-0"
        >
          <div className="flex items-start space-x-2 min-w-0">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <span className="leading-snug">{errorState.message}</span>
          </div>
          <div className="flex items-center space-x-1.5 shrink-0">
            {errorState.isAuthError && (
              <button
                type="button"
                onClick={onOpenAuth}
                className="px-2.5 py-1 bg-[#14213D] text-white rounded-lg text-[11px] font-bold hover:bg-[#0B132B] transition cursor-pointer"
              >
                Sign In
              </button>
            )}
            {errorState.canRetry && failedPrompt && (
              <button
                type="button"
                onClick={() => handleSendMessage(failedPrompt, true)}
                className="px-2.5 py-1 bg-white border border-red-200 text-red-700 hover:bg-red-100 rounded-lg text-[11px] font-bold transition flex items-center space-x-1 cursor-pointer"
              >
                <RefreshCw className="w-3 h-3" />
                <span>Retry</span>
              </button>
            )}
          </div>
        </div>
      )}

      {/* MESSAGES STREAM */}
      <div
        role="log"
        aria-live="polite"
        aria-label="Shopping Agent conversation messages"
        className="flex-1 overflow-y-auto overflow-x-hidden p-4 space-y-4 bg-[#FAF9F6]/70"
      >
        {messages.map((msg) => {
          const isUser = msg.role === 'user';
          const hasSources = !isUser && Array.isArray(msg.sources) && msg.sources.length > 0;
          const sourcesOpen = Boolean(expandedSources[msg.id]);
          const displayProducts = isUser
            ? []
            : resolveDisplayProductsForMessage(msg.products || [], msg.comparison);

          return (
            <div key={msg.id} className={`flex flex-col space-y-1 ${isUser ? 'items-end' : 'items-start'}`}>
              <div className={`flex items-start space-x-2 ${isUser ? 'max-w-[85%]' : 'w-full max-w-full min-w-0'}`}>
                {!isUser && (
                  <div className="w-6 h-6 rounded-lg bg-[#567C8D] flex items-center justify-center text-white shrink-0 mt-1 shadow-2xs">
                    <Sparkles className="w-3.5 h-3.5 text-[#FCA311]" />
                  </div>
                )}

                <div
                  className={`p-3 rounded-2xl text-xs leading-relaxed shadow-xs min-w-0 ${
                    isUser
                      ? 'bg-[#14213D] text-white rounded-tr-xs font-medium'
                      : 'bg-white border border-[#DCEAF0] text-[#1F2937] rounded-tl-xs flex-1'
                  }`}
                >
                  {isUser ? (
                    <p className="whitespace-pre-wrap break-words">{msg.content}</p>
                  ) : (
                    <SafeMarkdown content={msg.content} />
                  )}

                  {/* STRUCTURED PRODUCT RESULT CARDS */}
                  {!isUser && displayProducts.length > 0 && (
                    <ShoppingAgentProductCards
                      products={displayProducts}
                      onInspectProduct={onInspectProduct}
                    />
                  )}

                  {/* STRUCTURED COMPARISON TABLE */}
                  {!isUser && msg.comparison && (
                    <ShoppingAgentComparisonTable
                      comparison={msg.comparison}
                      onInspectProduct={onInspectProduct}
                    />
                  )}

                  {/* STRUCTURED REVIEW INSIGHTS */}
                  {!isUser && msg.review_analysis && (
                    <ShoppingAgentReviewCard review={msg.review_analysis} />
                  )}

                  {/* SOURCES & TOOLS FOOTER */}
                  {!isUser && (hasSources || (msg.tools_used && msg.tools_used.length > 0)) && (
                    <div className="mt-2.5 pt-2 border-t border-[#DCEAF0]/70 flex flex-wrap items-center justify-between gap-2 text-[10px] text-[#567C8D]">
                      {hasSources ? (
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedSources((prev) => ({ ...prev, [msg.id]: !prev[msg.id] }))
                          }
                          className="inline-flex items-center space-x-1 font-semibold hover:text-[#14213D] transition cursor-pointer"
                        >
                          <BookOpen className="w-3 h-3" />
                          <span>Sources ({msg.sources!.length})</span>
                          {sourcesOpen ? (
                            <ChevronUp className="w-3 h-3" />
                          ) : (
                            <ChevronDown className="w-3 h-3" />
                          )}
                        </button>
                      ) : (
                        <span />
                      )}

                      {msg.tools_used && msg.tools_used.length > 0 && (
                        <span className="text-[10px] text-[#667085] font-mono truncate max-w-[220px]">
                          {msg.tools_used.join(', ')}
                        </span>
                      )}
                    </div>
                  )}

                  {hasSources && sourcesOpen && (
                    <div className="mt-2 space-y-1.5 pt-2 border-t border-[#DCEAF0]/60">
                      {msg.sources!.map((src, sIdx) => {
                        const formatted = formatShoppingSourceCitation(src, sIdx);
                        return (
                          <div
                            key={sIdx}
                            className="p-2 rounded-xl bg-[#FAF9F6] border border-[#DCEAF0] text-[11px] space-y-0.5"
                          >
                            <div className="font-semibold text-[#14213D]">{formatted.title}</div>
                            {formatted.meta && (
                              <div className="text-[10px] text-[#567C8D] font-mono">{formatted.meta}</div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                {isUser && (
                  <div className="w-6 h-6 rounded-lg bg-[#14213D] flex items-center justify-center text-[#FCA311] shrink-0 mt-1 shadow-2xs">
                    <UserIcon className="w-3.5 h-3.5" />
                  </div>
                )}
              </div>

              {msg.timestamp && <span className="text-[10px] text-[#667085] px-8">{msg.timestamp}</span>}
            </div>
          );
        })}

        {/* STARTER PROMPTS */}
        {messages.length === 1 && !loading && (
          <div className="flex flex-wrap gap-1.5 ml-8 pt-1">
            {STARTER_PROMPTS.map((promptText, idx) => (
              <button
                key={idx}
                type="button"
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
            <div className="p-3 bg-white border border-[#DCEAF0] rounded-2xl rounded-tl-xs shadow-xs">
              <div className="flex items-center space-x-2">
                <div className="flex space-x-1">
                  <div className="w-2 h-2 bg-[#567C8D] rounded-full animate-bounce [animation-delay:-0.3s]" />
                  <div className="w-2 h-2 bg-[#567C8D] rounded-full animate-bounce [animation-delay:-0.15s]" />
                  <div className="w-2 h-2 bg-[#567C8D] rounded-full animate-bounce" />
                </div>
                <span className="text-[11px] text-[#667085] font-medium">
                  Thinking with catalog & policies...
                </span>
              </div>
            </div>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* INPUT BAR */}
      <div className="p-3 bg-white border-t border-[#DCEAF0] shrink-0">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleSendMessage();
          }}
          className="flex items-center space-x-2"
        >
          <label htmlFor="shopping-agent-input" className="sr-only">
            Ask the AI Shopping Agent
          </label>
          <input
            id="shopping-agent-input"
            ref={inputRef}
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            maxLength={2000}
            aria-label="Ask the AI Shopping Agent"
            placeholder={
              !isAuthenticated
                ? 'Sign in as a customer to ask...'
                : !isCustomer
                ? 'Customer account required...'
                : 'Ask about products, comparisons, reviews, or policies...'
            }
            disabled={loading || (isAuthenticated && !isCustomer)}
            className="flex-1 bg-[#FAF9F6] border border-[#DCEAF0] rounded-xl px-3.5 py-2.5 text-xs text-[#1F2937] placeholder-[#667085] focus:outline-none focus:border-[#567C8D] focus:ring-2 focus:ring-[#567C8D]/40 transition disabled:opacity-60"
          />

          <button
            type="submit"
            disabled={loading || !input.trim() || (isAuthenticated && !isCustomer)}
            className="p-2.5 bg-[#14213D] hover:bg-[#0B132B] disabled:bg-[#DCEAF0] text-white disabled:text-[#667085] rounded-xl transition shadow-xs flex items-center justify-center cursor-pointer disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FCA311]"
            title="Send Message"
            aria-label="Send Message"
          >
            <Send className="w-4 h-4 text-[#FCA311]" />
          </button>
        </form>

        <div className="flex items-center justify-between text-[10px] text-[#667085] px-1 pt-1.5">
          <span>Read-only AI assistant · Press Enter to send</span>
          <span className="font-mono">{input.length}/2000</span>
        </div>
      </div>
    </div>
  );
};
