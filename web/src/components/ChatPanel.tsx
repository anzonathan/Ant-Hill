import {useState} from 'react';

import {
  ChatComposer,
  ChatMessage,
  ChatMessageBubble,
  ChatMessageList,
} from '@astryxdesign/core/Chat';
import {EmptyState} from '@astryxdesign/core/EmptyState';
import {Stack, StackItem} from '@astryxdesign/core/Layout';
import {StatusDot} from '@astryxdesign/core/StatusDot';
import {Heading, Text} from '@astryxdesign/core/Text';

import {sendChat} from '../api';
import type {LlmStatus} from '../types';

type Message = {id: number; sender: 'user' | 'assistant'; text: string};

function llmIndicator(status: LlmStatus | null) {
  if (!status) return {variant: 'error' as const, text: 'Server unreachable'};
  if (!status.enabled) return {variant: 'neutral' as const, text: 'Off (use --llm)'};
  if (status.connected) return {variant: 'success' as const, text: status.model ?? 'Connected'};
  if (status.error) return {variant: 'error' as const, text: 'Error'};
  return {variant: 'warning' as const, text: status.model ?? 'Not checked yet'};
}

type Props = {llmStatus: LlmStatus | null};

export function ChatPanel({llmStatus}: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [isSending, setIsSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const indicator = llmIndicator(llmStatus);

  const submit = async (value: string) => {
    const text = value.trim();
    if (!text || isSending) return;
    setError(null);
    setMessages(m => [...m, {id: Date.now(), sender: 'user', text}]);
    setIsSending(true);
    try {
      const reply = await sendChat(text);
      setMessages(m => [...m, {id: Date.now() + 1, sender: 'assistant', text: reply}]);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setIsSending(false);
    }
  };

  return (
    <Stack direction="vertical" gap={3} padding={4} height="100%">
      <Stack direction="horizontal" gap={2} align="center" justify="between">
        <Heading level={3}>LLM chat</Heading>
        <Stack direction="horizontal" gap={1.5} align="center">
          <StatusDot
            variant={indicator.variant}
            label={`LLM status: ${indicator.text}`}
            tooltip={llmStatus?.error ?? undefined}
          />
          <Text type="supporting" maxLines={1}>
            {indicator.text}
          </Text>
        </Stack>
      </Stack>
      <StackItem size="fill">
        <ChatMessageList
          density="compact"
          isStreaming={isSending}
          emptyState={
            <EmptyState
              isCompact
              title="No messages yet"
              description="Ask about the swarm, e.g. “which agents are idle?”"
            />
          }>
          {messages.map(m => (
            <ChatMessage key={m.id} sender={m.sender}>
              <ChatMessageBubble>{m.text}</ChatMessageBubble>
            </ChatMessage>
          ))}
          {isSending && (
            <ChatMessage sender="assistant">
              <ChatMessageBubble variant="ghost">
                <Text type="supporting">Thinking…</Text>
              </ChatMessageBubble>
            </ChatMessage>
          )}
        </ChatMessageList>
      </StackItem>
      <ChatComposer
        placeholder="Ask about the swarm…"
        density="compact"
        isDisabled={isSending}
        onSubmit={value => void submit(value)}
        status={error ? {type: 'error', message: error} : undefined}
      />
    </Stack>
  );
}
