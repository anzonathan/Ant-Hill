// LLM operator chat: streams the model's reasoning, its tool calls (robot actions),
// and its reply as they happen. Messages scroll inside the panel; the view follows new
// text unless you scroll up to read.

import {useCallback, useEffect, useRef, useState, useSyncExternalStore, type KeyboardEvent} from 'react';
import {
  ArrowUp,
  Bot,
  ChevronDown,
  CircleAlert,
  CircleCheck,
  CircleX,
  Lightbulb,
  Loader2,
  Square,
  TriangleAlert,
} from 'lucide-react';

import {ChatMarkdown} from '@/components/kit/markdown';
import {SectionTitle} from '@/components/kit/section';
import {StatusDot} from '@/components/kit/status-dot';
import {Button} from '@/components/ui/button';
import {Collapsible, CollapsibleContent, CollapsibleTrigger} from '@/components/ui/collapsible';
import {Select, SelectContent, SelectItem, SelectTrigger, SelectValue} from '@/components/ui/select';
import {Tooltip, TooltipContent, TooltipTrigger} from '@/components/ui/tooltip';
import {cn} from '@/lib/utils';

import {
  fetchLlmModels,
  LLM_MODEL_EVENT,
  setLlmModel,
  streamChat,
  type ChatEvent,
  type ChatTurn,
} from '../api';
import type {LlmStatus} from '../types';

const EXAMPLES = ['send ant_0 to (10, 6)', 'stop all robots', 'which agents are idle?'];

type ToolCall = {
  id: string;
  name: string;
  args: Record<string, unknown>;
  status: 'running' | 'complete' | 'error';
  detail: string;
};

type UserMessage = {id: number; sender: 'user'; text: string};

type AssistantMessage = {
  id: number;
  sender: 'assistant';
  reasoning: string;
  content: string;
  tools: ToolCall[];
  notices: string[];
  error: string | null;
  isStreaming: boolean;
  reasoningStartedAt: number | null;
  reasoningMs: number | null;
  /** null = follow the stream (open while thinking); otherwise the user's choice. */
  isReasoningOpen: boolean | null;
};

type Message = UserMessage | AssistantMessage;

type ChatStore = {messages: Message[]; isSending: boolean};
let chat: ChatStore = {messages: [], isSending: false};
const chatListeners = new Set<() => void>();
const chatAbort: {current: AbortController | null} = {current: null};
const chatNextId = {current: 1};
const subscribe = (fn: () => void) => {
  chatListeners.add(fn);
  return () => chatListeners.delete(fn);
};
const getChat = () => chat;
function emit(next: ChatStore) {
  chat = next;
  chatListeners.forEach(fn => fn());
}
function setChatMessages(update: Message[] | ((list: Message[]) => Message[])) {
  emit({...chat, messages: typeof update === 'function' ? update(chat.messages) : update});
}
function setChatSending(isSending: boolean) {
  emit({...chat, isSending});
}

/** Keeps a scroll box pinned to its newest text unless the user scrolled up to read. */
function useFollowScroll(text: string) {
  const ref = useRef<HTMLDivElement | null>(null);
  const isPinned = useRef(true);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const onScroll = () => {
      isPinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
    };
    el.addEventListener('scroll', onScroll, {passive: true});
    return () => el.removeEventListener('scroll', onScroll);
  }, []);
  useEffect(() => {
    const el = ref.current;
    if (el && isPinned.current) el.scrollTop = el.scrollHeight;
  }, [text]);
  return ref;
}

function llmIndicator(status: LlmStatus | null) {
  if (!status) return {variant: 'error' as const, text: 'Server unreachable'};
  if (!status.enabled) return {variant: 'neutral' as const, text: 'Off (use --llm)'};
  if (status.connected) return {variant: 'success' as const, text: status.model ?? 'Connected'};
  if (status.error) return {variant: 'error' as const, text: 'Error'};
  return {variant: 'warning' as const, text: status.model ?? 'Not checked yet'};
}

function num(value: unknown): string {
  return typeof value === 'number' ? String(Math.round(value * 100) / 100) : String(value);
}

function toolTarget(call: ToolCall): string {
  const robot = String(call.args.robot ?? '?');
  if (call.name === 'move_robot') return `${robot} → (${num(call.args.x)}, ${num(call.args.y)})`;
  if (call.name === 'stop_robot') return robot;
  return JSON.stringify(call.args);
}

function applyEvent(msg: AssistantMessage, event: ChatEvent): AssistantMessage {
  const now = performance.now();
  // Reasoning ends when the model starts answering or acting.
  const endReasoning = (m: AssistantMessage): AssistantMessage =>
    m.reasoningStartedAt !== null && m.reasoningMs === null
      ? {...m, reasoningMs: now - m.reasoningStartedAt}
      : m;
  switch (event.type) {
    case 'reasoning':
      return {
        ...msg,
        reasoning: msg.reasoning + event.delta,
        reasoningStartedAt: msg.reasoningStartedAt ?? now,
        reasoningMs: null,
      };
    case 'content':
      return endReasoning({...msg, content: msg.content + event.delta});
    case 'tool': {
      const existing = msg.tools.findIndex(t => t.id === event.id);
      const call: ToolCall = {
        id: event.id,
        name: event.name,
        args: event.args,
        status: event.status,
        detail: event.detail,
      };
      const tools =
        existing >= 0
          ? msg.tools.map((t, i) => (i === existing ? call : t))
          : [...msg.tools, call];
      return endReasoning({...msg, tools});
    }
    case 'notice':
      return {...msg, notices: [...msg.notices, event.message]};
    case 'error':
      return endReasoning({...msg, error: event.message});
    case 'done':
      return endReasoning({...msg, isStreaming: false});
  }
}

function ReasoningBlock({
  message,
  onToggle,
}: {
  message: AssistantMessage;
  onToggle: (isOpen: boolean) => void;
}) {
  const isThinking = message.isStreaming && message.reasoningMs === null;
  const isOpen = message.isReasoningOpen ?? isThinking;
  const reasoningRef = useFollowScroll(message.reasoning);
  const label = isThinking
    ? 'Thinking…'
    : `Thought for ${((message.reasoningMs ?? 0) / 1000).toFixed(1)} s`;
  return (
    <Collapsible open={isOpen} onOpenChange={onToggle}>
      <CollapsibleTrigger className="group flex items-center gap-1.5 text-xs text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring">
        <Lightbulb className={cn('size-3.5', isThinking && 'text-primary motion-safe:animate-pulse')} />
        {label}
        <ChevronDown className="size-3.5 transition-transform duration-200 group-data-[state=open]:rotate-180" />
      </CollapsibleTrigger>
      <CollapsibleContent className="overflow-hidden data-[state=closed]:animate-collapsible-up data-[state=open]:animate-collapsible-down">
        {/* Fixed height: thinking scrolls inside it instead of growing the chat. */}
        <div
          ref={reasoningRef}
          aria-label="Model reasoning"
          className="scrollbar-thin mt-1.5 max-h-40 overflow-y-auto overscroll-contain border-l-2 border-border pl-3 text-muted-foreground"
        >
          <ChatMarkdown className="text-xs">{message.reasoning}</ChatMarkdown>
        </div>
      </CollapsibleContent>
    </Collapsible>
  );
}

function ToolCalls({tools}: {tools: ToolCall[]}) {
  return (
    <div className="border bg-background/60">
      <div className="flex items-center gap-1.5 border-b px-2.5 py-1.5">
        <Bot className="size-3.5 text-muted-foreground" />
        <SectionTitle className="text-[10px]">
          {`${tools.length} robot action${tools.length === 1 ? '' : 's'}`}
        </SectionTitle>
      </div>
      <ul className="divide-y">
        {tools.map(call => (
          <li key={call.id} className="flex items-start gap-2 px-2.5 py-1.5 animate-in fade-in-0 slide-in-from-top-1 duration-200">
            <span className="mt-0.5">
              {call.status === 'running' ? (
                <Loader2 className="size-3.5 animate-spin text-primary" aria-label="running" />
              ) : call.status === 'complete' ? (
                <CircleCheck className="size-3.5 text-[var(--status-completed)]" aria-label="done" />
              ) : (
                <CircleX className="size-3.5 text-destructive" aria-label="failed" />
              )}
            </span>
            <span className="min-w-0 flex-1">
              <span className="flex items-baseline gap-2">
                <span className="font-mono text-[11px] text-muted-foreground">{call.name}</span>
                <span className="truncate font-mono text-xs">{toolTarget(call)}</span>
              </span>
              {call.detail && (
                <span className={cn('block text-xs', call.status === 'error' ? 'text-destructive' : 'text-muted-foreground')}>
                  {call.detail}
                </span>
              )}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function AssistantBody({
  message,
  onToggleReasoning,
}: {
  message: AssistantMessage;
  onToggleReasoning: (isOpen: boolean) => void;
}) {
  const isWaiting =
    message.isStreaming && !message.reasoning && !message.content && !message.tools.length;
  return (
    <div className="flex max-w-full flex-col gap-2">
      {message.reasoning && <ReasoningBlock message={message} onToggle={onToggleReasoning} />}
      {message.tools.length > 0 && <ToolCalls tools={message.tools} />}
      {message.notices.map(notice => (
        <p key={notice} className="flex items-start gap-1.5 text-xs text-muted-foreground">
          <TriangleAlert className="mt-0.5 size-3.5 shrink-0 text-[var(--status-pending)]" />
          {notice}
        </p>
      ))}
      {message.content && <ChatMarkdown>{message.content}</ChatMarkdown>}
      {isWaiting && (
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground" aria-live="polite">
          <span className="flex gap-0.5" aria-hidden>
            <span className="size-1.5 bg-muted-foreground motion-safe:animate-bounce [animation-delay:-0.3s]" />
            <span className="size-1.5 bg-muted-foreground motion-safe:animate-bounce [animation-delay:-0.15s]" />
            <span className="size-1.5 bg-muted-foreground motion-safe:animate-bounce" />
          </span>
          Waiting for the model…
        </p>
      )}
      {message.error && (
        <p className="flex items-start gap-1.5 text-xs text-destructive">
          <CircleAlert className="mt-0.5 size-3.5 shrink-0" />
          {message.error}
        </p>
      )}
    </div>
  );
}

function Composer({
  isSending,
  onSubmit,
  onStop,
  disabled,
}: {
  isSending: boolean;
  onSubmit: (text: string) => void;
  onStop: () => void;
  disabled?: boolean;
}) {
  const [value, setValue] = useState('');
  const send = () => {
    if (!value.trim() || isSending) return;
    onSubmit(value);
    setValue('');
  };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      send();
    }
  };
  return (
    <form
      className="flex items-end gap-2 border bg-background p-2 transition-colors focus-within:border-primary"
      onSubmit={e => {
        e.preventDefault();
        send();
      }}
    >
      <textarea
        aria-label="Message the robots"
        rows={1}
        value={value}
        disabled={disabled}
        onChange={e => setValue(e.target.value)}
        onKeyDown={onKeyDown}
        placeholder={disabled ? 'Chat is off (start Anthill with --llm)' : 'Tell the robots what to do…'}
        className="max-h-40 min-h-8 flex-1 resize-none bg-transparent px-1 py-1.5 text-sm outline-none [field-sizing:content] placeholder:text-muted-foreground disabled:cursor-not-allowed"
      />
      {isSending ? (
        <Button type="button" size="icon-sm" variant="outline" aria-label="Stop" onClick={onStop}>
          <Square className="fill-current" />
        </Button>
      ) : (
        <Button type="submit" size="icon-sm" aria-label="Send" disabled={!value.trim() || disabled}>
          <ArrowUp />
        </Button>
      )}
    </form>
  );
}

type Props = {llmStatus: LlmStatus | null; /** Leave room for the sheet's close button. */ isInSheet?: boolean};

export function ChatPanel({llmStatus, isInSheet = false}: Props) {
  // Module-level store: history survives moving the chat between the sheet and the Operator view.
  const {messages, isSending} = useSyncExternalStore(subscribe, getChat);
  const setMessages = setChatMessages;
  const setIsSending = setChatSending;
  const abortRef = chatAbort;
  const nextId = chatNextId;
  const indicator = llmIndicator(llmStatus);
  const isLlmEnabled = llmStatus?.enabled ?? false;
  const [models, setModels] = useState<string[] | null>(null);
  const [model, setModel] = useState<string | null>(null);
  const [modelError, setModelError] = useState<string | null>(null);

  // Ask the provider (e.g. Ollama) which models it has once chat is enabled.
  useEffect(() => {
    if (!isLlmEnabled) return;
    let isClosed = false;
    fetchLlmModels()
      .then(data => {
        if (isClosed) return;
        setModels(data.models);
        setModel(data.current);
        setModelError(null);
      })
      .catch((err: unknown) => {
        if (isClosed) return;
        setModels([]);
        setModelError(err instanceof Error ? err.message : String(err));
      });
    return () => {
      isClosed = true;
    };
  }, [isLlmEnabled]);

  // Another picker (the new-session form) switched the model.
  useEffect(() => {
    const onChange = (event: Event) => setModel((event as CustomEvent<string>).detail);
    window.addEventListener(LLM_MODEL_EVENT, onChange);
    return () => window.removeEventListener(LLM_MODEL_EVENT, onChange);
  }, []);

  const changeModel = async (next: string) => {
    const previous = model;
    setModel(next);
    try {
      await setLlmModel(next);
      setModelError(null);
    } catch (err) {
      setModel(previous);
      setModelError(err instanceof Error ? err.message : String(err));
    }
  };

  const currentModel = model ?? llmStatus?.model ?? null;
  const isLoadingModels = isLlmEnabled && models === null;
  const known = models ?? [];
  const modelOptions =
    currentModel && !known.includes(currentModel) ? [currentModel, ...known] : known;

  const updateAssistant = useCallback(
    (id: number, fn: (m: AssistantMessage) => AssistantMessage) =>
      setMessages(list =>
        list.map(m => (m.id === id && m.sender === 'assistant' ? fn(m) : m)),
      ),
    [setMessages],
  );

  const submit = async (value: string) => {
    const text = value.trim();
    if (!text || isSending) return;
    const history = messages.flatMap((m): ChatTurn[] => {
      if (m.sender === 'user') return [{role: 'user', content: m.text}];
      return m.content ? [{role: 'assistant', content: m.content}] : [];
    });
    const userId = nextId.current++;
    const replyId = nextId.current++;
    setMessages(list => [
      ...list,
      {id: userId, sender: 'user', text},
      {
        id: replyId,
        sender: 'assistant',
        reasoning: '',
        content: '',
        tools: [],
        notices: [],
        error: null,
        isStreaming: true,
        reasoningStartedAt: null,
        reasoningMs: null,
        isReasoningOpen: null,
      },
    ]);
    setIsSending(true);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await streamChat(
        text,
        history,
        event => updateAssistant(replyId, m => applyEvent(m, event)),
        controller.signal,
      );
    } catch (err) {
      const aborted = (err as Error).name === 'AbortError';
      updateAssistant(replyId, m =>
        applyEvent(
          aborted ? m : {...m, error: `Chat error: ${(err as Error).message}`},
          {type: 'done'},
        ),
      );
    } finally {
      abortRef.current = null;
      setIsSending(false);
    }
  };

  const listRef = useFollowScroll(
    messages.map(m => (m.sender === 'user' ? m.text : m.content + m.reasoning + m.tools.length)).join('|'),
  );

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className={cn('flex h-12 shrink-0 items-center justify-between gap-2 border-b px-4', isInSheet && 'pr-12')}>
        <SectionTitle>LLM operator</SectionTitle>
        <div className="flex min-w-0 items-center gap-2">
          <Tooltip>
            <TooltipTrigger asChild>
              <span className="inline-flex">
                <StatusDot
                  variant={modelError ? 'error' : indicator.variant}
                  label={`LLM status: ${modelError ? 'Error' : indicator.text}`}
                />
              </span>
            </TooltipTrigger>
            <TooltipContent>{modelError ?? llmStatus?.error ?? indicator.text}</TooltipContent>
          </Tooltip>
          {isLlmEnabled ? (
            <Select value={currentModel ?? undefined} onValueChange={next => void changeModel(next)} disabled={isSending || isLoadingModels}>
              <SelectTrigger size="sm" className="h-7 max-w-44 border-transparent px-2 font-mono text-xs shadow-none hover:border-input">
                {isLoadingModels ? <Loader2 className="animate-spin" /> : <SelectValue placeholder="Choose a model" />}
              </SelectTrigger>
              <SelectContent align="end">
                {modelOptions.length ? (
                  modelOptions.map(m => (
                    <SelectItem key={m} value={m} className="font-mono text-xs">
                      {m}
                    </SelectItem>
                  ))
                ) : (
                  <p className="px-2 py-1.5 text-xs text-muted-foreground">{modelError ?? 'No models found'}</p>
                )}
              </SelectContent>
            </Select>
          ) : (
            <span className="truncate text-xs text-muted-foreground">{indicator.text}</span>
          )}
        </div>
      </div>

      <div ref={listRef} className="scrollbar-thin min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-4">
        {messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
            <p className="font-semibold">Command the swarm</p>
            <p className="max-w-60 text-sm text-muted-foreground">Ask in plain words. Robots act on what you say.</p>
            <div className="mt-1 flex flex-col gap-1.5">
              {EXAMPLES.map(example => (
                <Button
                  key={example}
                  size="sm"
                  variant="outline"
                  className="font-mono text-xs"
                  disabled={!isLlmEnabled || isSending}
                  onClick={() => void submit(example)}
                >
                  {example}
                </Button>
              ))}
            </div>
          </div>
        ) : (
          <ol className="flex flex-col gap-4" aria-live="polite">
            {messages.map(m =>
              m.sender === 'user' ? (
                <li key={m.id} className="flex justify-end animate-in fade-in-0 slide-in-from-bottom-1 duration-200">
                  <p className="max-w-[85%] bg-primary px-3 py-2 text-sm whitespace-pre-wrap text-primary-foreground">
                    {m.text}
                  </p>
                </li>
              ) : (
                <li key={m.id} className="animate-in fade-in-0 duration-200">
                  <AssistantBody
                    message={m}
                    onToggleReasoning={isOpen => updateAssistant(m.id, a => ({...a, isReasoningOpen: isOpen}))}
                  />
                </li>
              ),
            )}
          </ol>
        )}
      </div>

      <div className="shrink-0 border-t p-3">
        <Composer
          isSending={isSending}
          disabled={!isLlmEnabled}
          onStop={() => abortRef.current?.abort()}
          onSubmit={text => void submit(text)}
        />
        <p className="mt-1.5 text-[10px] text-muted-foreground">Enter to send · Shift+Enter for a new line</p>
      </div>
    </div>
  );
}
