// LLM operator chat: streams the model's reasoning, its tool calls (robot actions),
// and its reply as they happen. Messages scroll inside a fixed-height panel.

import {useCallback, useEffect, useRef, useState, type CSSProperties} from 'react';

import {
  ChatComposer,
  ChatLayout,
  ChatMessage,
  ChatMessageBubble,
  ChatMessageList,
  ChatToolCalls,
} from '@astryxdesign/core/Chat';
import type {ChatToolCallItem} from '@astryxdesign/core/Chat';
import {Collapsible} from '@astryxdesign/core/Collapsible';
import {EmptyState} from '@astryxdesign/core/EmptyState';
import {Icon} from '@astryxdesign/core/Icon';
import {Stack} from '@astryxdesign/core/Layout';
import {Markdown} from '@astryxdesign/core/Markdown';
import {Selector} from '@astryxdesign/core/Selector';
import {StatusDot} from '@astryxdesign/core/StatusDot';
import {Heading, Text} from '@astryxdesign/core/Text';
import {LightBulbIcon} from '@heroicons/react/24/outline';

import {fetchLlmModels, setLlmModel, streamChat, type ChatEvent, type ChatTurn} from '../api';
import type {LlmStatus} from '../types';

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

const styles: Record<string, CSSProperties> = {
  // Same sizing the Astryx ai-chat template gives ChatLayout: fill the panel and
  // scroll inside it, so the composer stays put and older messages scroll up.
  chatLayout: {flex: 1, minHeight: 0},
  // Thinking scrolls inside a fixed-height box instead of growing the chat.
  reasoningBox: {maxHeight: 160, overflowY: 'auto', overscrollBehavior: 'contain'},
};

/** Keeps a scroll box pinned to its newest text unless the user scrolled up to read. */
function useFollowScroll(text: string) {
  const ref = useRef<HTMLDivElement | null>(null);
  const isPinned = useRef(true);
  useEffect(() => {
    const el = ref.current;
    if (el && isPinned.current) el.scrollTop = el.scrollHeight;
  }, [text]);
  const onScroll = () => {
    const el = ref.current;
    if (el) isPinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
  };
  return {ref, onScroll};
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

function toToolItems(tools: ToolCall[]): ChatToolCallItem[] {
  return tools.map(call => ({
    key: call.id,
    name: call.name,
    target: toolTarget(call),
    status: call.status,
    errorMessage: call.status === 'error' ? call.detail : undefined,
    resultDetail: call.status === 'complete' && call.detail ? call.detail : undefined,
  }));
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
  const {ref: reasoningRef, onScroll: onReasoningScroll} = useFollowScroll(message.reasoning);
  const label = isThinking
    ? 'Thinking…'
    : `Thought for ${((message.reasoningMs ?? 0) / 1000).toFixed(1)} s`;
  return (
    <Collapsible
      isOpen={isOpen}
      onOpenChange={onToggle}
      chevronPosition="end"
      trigger={
        <Stack direction="horizontal" gap={1.5} align="center">
          <Icon icon={LightBulbIcon} size="sm" color={isThinking ? 'accent' : 'secondary'} />
          <Text type="supporting">{label}</Text>
        </Stack>
      }>
      <div ref={reasoningRef} onScroll={onReasoningScroll} style={styles.reasoningBox}>
        <Text as="div" type="supporting" display="block">
          <Markdown density="compact" isStreaming={isThinking}>
            {message.reasoning}
          </Markdown>
        </Text>
      </div>
    </Collapsible>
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
    <>
      {message.reasoning && (
        <ChatMessageBubble variant="ghost">
          <ReasoningBlock message={message} onToggle={onToggleReasoning} />
        </ChatMessageBubble>
      )}
      {message.tools.length > 0 && (
        <ChatToolCalls
          defaultIsExpanded
          label={`${message.tools.length} robot action${message.tools.length === 1 ? '' : 's'}`}
          calls={toToolItems(message.tools)}
        />
      )}
      {message.notices.map(notice => (
        <ChatMessageBubble key={notice} variant="ghost">
          <Stack direction="horizontal" gap={1.5} align="start">
            <Icon icon="warning" color="warning" size="sm" />
            <Text type="supporting">{notice}</Text>
          </Stack>
        </ChatMessageBubble>
      ))}
      {message.content && (
        <ChatMessageBubble>
          <Markdown density="compact" isStreaming={message.isStreaming}>
            {message.content}
          </Markdown>
        </ChatMessageBubble>
      )}
      {isWaiting && (
        <ChatMessageBubble variant="ghost">
          <Text type="supporting">Waiting for the model…</Text>
        </ChatMessageBubble>
      )}
      {message.error && (
        <ChatMessageBubble variant="ghost">
          <Stack direction="horizontal" gap={1.5} align="start">
            <Icon icon="error" color="error" size="sm" />
            <Text type="supporting">{message.error}</Text>
          </Stack>
        </ChatMessageBubble>
      )}
    </>
  );
}

type Props = {llmStatus: LlmStatus | null};

export function ChatPanel({llmStatus}: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [isSending, setIsSending] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const nextId = useRef(1);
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
    [],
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

  return (
    <Stack direction="vertical" height="100%">
      <Stack
        direction="horizontal"
        gap={2}
        align="center"
        justify="between"
        paddingInline={4}
        paddingBlock={3}>
        <Heading level={3}>LLM operator</Heading>
        <Stack direction="horizontal" gap={1.5} align="center">
          <StatusDot
            variant={modelError ? 'error' : indicator.variant}
            label={`LLM status: ${modelError ? 'Error' : indicator.text}`}
            tooltip={modelError ?? llmStatus?.error ?? undefined}
          />
          {isLlmEnabled ? (
            <Selector
              label="Model"
              isLabelHidden
              size="sm"
              variant="ghost"
              options={modelOptions}
              value={currentModel ?? undefined}
              onChange={next => void changeModel(next)}
              isLoading={isLoadingModels}
              isDisabled={isSending}
              disabledMessage="Wait for the current reply to finish"
              hasSearch={modelOptions.length > 8}
              placeholder="Choose a model"
              emptyText={modelError ?? 'No models found'}
            />
          ) : (
            <Text type="supporting" maxLines={1}>
              {indicator.text}
            </Text>
          )}
        </Stack>
      </Stack>
      <ChatLayout
        density="compact"
        style={styles.chatLayout}
        emptyState={
          <EmptyState
            isCompact
            title="Command the swarm"
            description="Try “send ant_0 to (10, 6)”, “stop all robots”, or “which agents are idle?”"
          />
        }
        composer={
          <ChatComposer
            placeholder="Tell the robots what to do…"
            density="compact"
            isStopShown={isSending}
            onStop={() => abortRef.current?.abort()}
            onSubmit={value => void submit(value)}
          />
        }>
        {messages.length > 0 && (
          <ChatMessageList density="compact" isStreaming={isSending}>
            {messages.map(m =>
              m.sender === 'user' ? (
                <ChatMessage key={m.id} sender="user">
                  <ChatMessageBubble>{m.text}</ChatMessageBubble>
                </ChatMessage>
              ) : (
                <ChatMessage key={m.id} sender="assistant">
                  <AssistantBody
                    message={m}
                    onToggleReasoning={isOpen =>
                      updateAssistant(m.id, a => ({...a, isReasoningOpen: isOpen}))
                    }
                  />
                </ChatMessage>
              ),
            )}
          </ChatMessageList>
        )}
      </ChatLayout>
    </Stack>
  );
}
