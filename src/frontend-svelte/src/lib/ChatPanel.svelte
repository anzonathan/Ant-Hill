<script lang="ts">
  import { chatMessages, isLoading, sendCommand, llmStatus } from '$lib/stores';
  import { afterUpdate } from 'svelte';

  let input = '';
  let messagesEl: HTMLDivElement;

  afterUpdate(() => {
    if (messagesEl) messagesEl.scrollTop = messagesEl.scrollHeight;
  });

  function handleSend() {
    const text = input.trim();
    if (!text) return;
    sendCommand(text);
    input = '';
  }

  function handleKeydown(e: KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend(); }
  }

  function quickCmd(text: string) { sendCommand(text); }

  function fmtTime(ts: number): string {
    return new Date(ts).toLocaleTimeString('en-US', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' });
  }

  $: messages = $chatMessages;
</script>

<aside class="panel">
  <div class="header">
    <h2>AI COMMAND</h2>
    <span class="badge" class:ok={$llmStatus.status === 'ok'} class:err={$llmStatus.status !== 'ok'}>
      {$llmStatus.model || $llmStatus.status}
    </span>
  </div>

  <div class="loading-bar" class:active={$isLoading} />

  <div class="messages" bind:this={messagesEl}>
    {#if messages.length === 0}
      <div class="empty"><span class="empty-icon">⬡</span><span>Ready for commands</span></div>
    {/if}

    {#each messages as msg (msg.id)}
      <div class="msg {msg.type}">
        <div class="msg-header">
          <span class="msg-label">
            {#if msg.type === 'user'}EXECUTIVE{:else if msg.type === 'system'}HIVE MIND{:else if msg.type === 'thinking'}AI REASONING{:else if msg.type === 'tasks'}TASK DECOMP{:else}ALERT{/if}
          </span>
          <span class="msg-time">{fmtTime(msg.timestamp)}</span>
        </div>
        <div class="msg-content">{msg.content}</div>
      </div>
    {/each}

    {#if $isLoading}
      <div class="msg thinking">
        <div class="msg-header">
          <span class="msg-label">AI REASONING</span>
          <span class="msg-time">now</span>
        </div>
        <div class="msg-content loading">
          <div class="thinking-dots"><span /><span /><span /></div>
          <span>Processing command...</span>
        </div>
      </div>
    {/if}
  </div>

  <div class="quick-actions">
    <button class="quick-btn" on:click={() => quickCmd('send all idle to warehouse_a')}>ALL → WAREHOUSE</button>
    <button class="quick-btn" on:click={() => quickCmd('send all to charging')}>ALL → CHARGE</button>
    <button class="quick-btn" on:click={() => quickCmd('patrol warehouse_a warehouse_b depot')}>PATROL</button>
    <button class="quick-btn hazard" on:click={() => quickCmd('stop')}>■ E-STOP</button>
    <button class="quick-btn" on:click={() => quickCmd('scout the area')}>SCOUT</button>
    <button class="quick-btn" on:click={() => quickCmd('report status')}>STATUS</button>
  </div>

  <div class="input-area">
    <input type="text" bind:value={input} on:keydown={handleKeydown} placeholder="Enter command..." disabled={$isLoading} />
    <button on:click={handleSend} disabled={$isLoading || !input.trim()}>{$isLoading ? '...' : 'EXEC'}</button>
  </div>
</aside>

<style>
  .panel {
    width: 360px;
    background: var(--bg-panel);
    border-left: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }

  .header {
    padding: var(--sp-md) var(--sp-lg);
    border-bottom: 1px solid var(--border-subtle);
    display: flex;
    align-items: center;
    gap: var(--sp-sm);
  }

  h2 {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1px;
    color: var(--text-tertiary);
  }

  .badge {
    margin-left: auto;
    font-size: 9px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: var(--r-pill);
    font-family: var(--mono);
  }

  .badge.ok { background: rgba(52,211,153,0.15); color: var(--status-arrived); }
  .badge.err { background: var(--hazard-dim); color: var(--hazard); }

  .loading-bar {
    height: 2px;
    background: var(--border-subtle);
    overflow: hidden;
    display: none;
  }

  .loading-bar.active { display: block; }

  .loading-bar::after {
    content: '';
    display: block;
    width: 30%;
    height: 100%;
    background: var(--ai);
    animation: slide 1s infinite;
    box-shadow: var(--sh-glow-ai);
  }

  @keyframes slide {
    0% { transform: translateX(-100%); }
    100% { transform: translateX(400%); }
  }

  .messages {
    flex: 1;
    overflow-y: auto;
    padding: var(--sp-md);
    display: flex;
    flex-direction: column;
    gap: var(--sp-sm);
  }

  .empty {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    height: 100%;
    gap: var(--sp-sm);
    color: var(--text-tertiary);
    font-size: 12px;
  }

  .empty-icon {
    font-size: 32px;
    color: var(--ai);
    opacity: 0.4;
  }

  .msg {
    padding: var(--sp-sm) var(--sp-md);
    border-radius: var(--r-md);
    border: 1px solid var(--border-subtle);
    background: var(--bg-card);
  }

  .msg.user {
    background: var(--ai-dim);
    border-color: var(--ai);
  }

  .msg.error {
    background: var(--hazard-dim);
    border-color: var(--hazard);
  }

  .msg.thinking {
    border-color: var(--ai);
    border-style: dashed;
  }

  .msg.tasks {
    background: var(--bg-card);
    border-left: 3px solid var(--ai);
  }

  .msg-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: var(--sp-xs);
  }

  .msg-label {
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 0.8px;
    color: var(--text-tertiary);
    font-family: var(--mono);
  }

  .msg.user .msg-label { color: var(--ai); }
  .msg.error .msg-label { color: var(--hazard); }

  .msg-time {
    font-size: 9px;
    color: var(--text-tertiary);
    font-family: var(--mono);
  }

  .msg-content {
    font-size: 13px;
    line-height: 1.5;
    color: var(--text-primary);
    white-space: pre-wrap;
    font-family: var(--mono);
    font-size: 12px;
  }

  .msg-content.loading {
    display: flex;
    align-items: center;
    gap: var(--sp-sm);
    color: var(--ai);
  }

  .thinking-dots {
    display: flex;
    gap: 4px;
  }

  .thinking-dots span {
    width: 5px;
    height: 5px;
    background: var(--ai);
    border-radius: 50%;
    animation: bounce 1.4s infinite ease-in-out;
  }

  .thinking-dots span:nth-child(1) { animation-delay: -0.32s; }
  .thinking-dots span:nth-child(2) { animation-delay: -0.16s; }

  @keyframes bounce {
    0%, 80%, 100% { transform: scale(0); opacity: 0.5; }
    40% { transform: scale(1); opacity: 1; }
  }

  .quick-actions {
    padding: var(--sp-sm) var(--sp-md);
    display: flex;
    gap: var(--sp-xs);
    flex-wrap: wrap;
    border-top: 1px solid var(--border-subtle);
  }

  .quick-btn {
    padding: var(--sp-xs) var(--sp-sm);
    background: var(--bg-card);
    border: 1px solid var(--border);
    border-radius: var(--r-sm);
    font-size: 9px;
    font-weight: 600;
    letter-spacing: 0.3px;
    color: var(--text-secondary);
    cursor: pointer;
    font-family: var(--mono);
    transition: all var(--tr);
  }

  .quick-btn:hover {
    background: var(--bg-hover);
    color: var(--ai);
    border-color: var(--ai);
  }

  .quick-btn.hazard {
    border-color: var(--hazard);
    color: var(--hazard);
    background: var(--hazard-dim);
  }

  .quick-btn.hazard:hover {
    background: var(--hazard);
    color: #fff;
    box-shadow: var(--sh-glow-hazard);
  }

  .input-area {
    padding: var(--sp-sm) var(--sp-md);
    border-top: 1px solid var(--border-subtle);
    display: flex;
    gap: var(--sp-xs);
  }

  .input-area input {
    flex: 1;
    background: var(--bg-input);
    border: 1px solid var(--border);
    color: var(--text-primary);
    padding: var(--sp-sm) var(--sp-md);
    font-family: var(--mono);
    font-size: 12px;
    border-radius: var(--r-sm);
    outline: none;
    transition: border-color var(--tr);
  }

  .input-area input:focus {
    border-color: var(--ai);
    box-shadow: 0 0 0 2px var(--ai-dim);
  }

  .input-area input:disabled {
    opacity: 0.5;
  }

  .input-area button {
    background: var(--ai);
    border: none;
    color: #1A1D20;
    padding: var(--sp-sm) var(--sp-lg);
    cursor: pointer;
    font-family: var(--mono);
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.5px;
    border-radius: var(--r-sm);
    transition: all var(--tr);
  }

  .input-area button:hover:not(:disabled) {
    box-shadow: var(--sh-glow-ai);
  }

  .input-area button:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }
</style>
