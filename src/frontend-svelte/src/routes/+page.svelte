<script lang="ts">
  import { onMount } from 'svelte';
  import { connectWS, worldState, sendCommand, theme, toggleTheme, initTheme, showAgents, showChat } from '$lib/stores';
  import WorldCanvas from '$lib/WorldCanvas.svelte';
  import AgentPanel from '$lib/AgentPanel.svelte';
  import ChatPanel from '$lib/ChatPanel.svelte';

  onMount(() => {
    initTheme();
    connectWS();
  });

  function handleCellClick(x: number, y: number) {
    const zones = $worldState.zones;
    let clickedZone: string | null = null;
    for (const [name, zone] of Object.entries(zones)) {
      if (Math.abs(zone.x - x) <= 0 && Math.abs(zone.y - y) <= 0) {
        clickedZone = name;
        break;
      }
    }
    let closest: string | null = null;
    let minDist = Infinity;
    for (const [aid, agent] of Object.entries($worldState.agents)) {
      if (agent.status === 'idle') {
        const d = Math.abs(agent.x - x) + Math.abs(agent.y - y);
        if (d < minDist) { minDist = d; closest = aid; }
      }
    }
    if (closest && clickedZone) sendCommand(`${closest} go to ${clickedZone}`);
    else if (closest) sendCommand(`${closest} go to [${x},${y}]`);
  }
</script>

<div class="app">
  {#if $showAgents}
    <AgentPanel />
  {:else}
    <div class="collapsed-side left">
      <button on:click={() => showAgents.set(true)}>
        <span class="arrow">▶</span>
        <span class="label">AGENTS</span>
      </button>
    </div>
  {/if}

  <main class="world">
    <div class="world-header">
      <div class="header-left">
        <span class="logo">⬡</span>
        <h1>HIVE MIND</h1>
        <span class="separator">|</span>
        <span class="subtitle">AUTONOMOUS ORCHESTRATION</span>
      </div>
      <div class="header-right">
        <button class="theme-toggle" on:click={toggleTheme} title="Toggle theme">
          {#if $theme === 'dark'}☀{:else}☾{/if}
        </button>
      </div>
    </div>
    <div class="canvas-area">
      <WorldCanvas onCellClick={handleCellClick} />
    </div>
  </main>

  {#if $showChat}
    <ChatPanel />
  {:else}
    <div class="collapsed-side right">
      <button on:click={() => showChat.set(true)}>
        <span class="arrow">◀</span>
        <span class="label">AI</span>
      </button>
    </div>
  {/if}
</div>

<style>
  .app {
    display: flex;
    height: 100vh;
    overflow: hidden;
  }

  .world {
    flex: 1;
    display: flex;
    flex-direction: column;
    background: var(--bg-deep);
  }

  .world-header {
    padding: var(--sp-md) var(--sp-xl);
    border-bottom: 1px solid var(--border-subtle);
    display: flex;
    justify-content: space-between;
    align-items: center;
    background: var(--bg-panel);
    min-height: 52px;
  }

  .header-left {
    display: flex;
    align-items: center;
    gap: var(--sp-sm);
  }

  .logo {
    font-size: 20px;
    color: var(--ai);
    text-shadow: 0 0 10px var(--ai-glow);
  }

  h1 {
    font-size: 14px;
    font-weight: 700;
    letter-spacing: 2px;
    color: var(--text-primary);
  }

  .separator {
    color: var(--border);
    font-weight: 300;
  }

  .subtitle {
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 1.5px;
    color: var(--text-tertiary);
    font-family: var(--mono);
  }

  .header-right {
    display: flex;
    align-items: center;
    gap: var(--sp-sm);
  }

  .theme-toggle {
    background: var(--bg-card);
    border: 1px solid var(--border);
    color: var(--text-primary);
    width: 32px;
    height: 32px;
    border-radius: var(--r-md);
    cursor: pointer;
    font-size: 16px;
    display: flex;
    align-items: center;
    justify-content: center;
    transition: all var(--tr);
  }

  .theme-toggle:hover {
    border-color: var(--ai);
    color: var(--ai);
  }

  .canvas-area {
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: var(--sp-xl);
    overflow: auto;
  }

  .collapsed-side {
    display: flex;
    align-items: center;
    justify-content: center;
    min-width: 44px;
    background: var(--bg-panel);
  }

  .collapsed-side.left { border-right: 1px solid var(--border); }
  .collapsed-side.right { border-left: 1px solid var(--border); }

  .collapsed-side button {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: var(--sp-xs);
    background: none;
    border: 1px solid var(--border);
    cursor: pointer;
    padding: var(--sp-sm) var(--sp-xs);
    border-radius: var(--r-sm);
    color: var(--text-tertiary);
    transition: all var(--tr);
  }

  .collapsed-side button:hover {
    border-color: var(--ai);
    color: var(--ai);
  }

  .arrow { font-size: 10px; }

  .label {
    writing-mode: vertical-rl;
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 1px;
    font-family: var(--mono);
  }
</style>
