<script lang="ts">
  import { worldState, showAgents } from '$lib/stores';

  $: agents = Object.entries($worldState.agents);
  $: idle = agents.filter(([, a]) => a.status === 'idle').length;

  function batColor(b: number) {
    if (b > 50) return 'var(--status-arrived)';
    if (b > 20) return 'var(--status-idle)';
    return 'var(--status-error)';
  }
</script>

<aside class="panel" class:collapsed={!$showAgents}>
  {#if $showAgents}
    <div class="header">
      <h2>AGENTS</h2>
      <span class="badge">{idle}/{agents.length}</span>
      <button class="toggle" on:click={() => showAgents.set(false)} title="Collapse">◀</button>
    </div>

    <div class="body">
      <div class="grid">
        {#each agents as [id, agent]}
          <div class="card">
            <div class="card-top">
              <div class="dot" style="background:{agent.color}" />
              <span class="name">{id}</span>
              <span class="type">{agent.type}</span>
            </div>
            <div class="card-mid">
              <span class="status {agent.status}">{agent.status}</span>
              {#if agent.goal_name}
                <span class="dest">→ {agent.goal_name}</span>
              {/if}
            </div>
            <div class="battery">
              <div class="battery-fill" style="width:{agent.battery}%;background:{batColor(agent.battery)}" />
            </div>
          </div>
        {/each}
      </div>

      <div class="legend">
        <span class="legend-title">ZONES</span>
        <div class="legend-grid">
          <div class="legend-item"><div class="legend-swatch" style="background:var(--zone-warehouse-stroke)"></div>Warehouse</div>
          <div class="legend-item"><div class="legend-swatch" style="background:var(--zone-hazard-stroke)"></div>Hazard</div>
          <div class="legend-item"><div class="legend-swatch" style="background:var(--zone-charging-stroke)"></div>Charging</div>
          <div class="legend-item"><div class="legend-swatch" style="background:var(--zone-depot-stroke)"></div>Depot</div>
          <div class="legend-item"><div class="legend-swatch" style="background:var(--zone-loading-stroke)"></div>Loading</div>
          <div class="legend-item"><div class="legend-swatch" style="background:var(--zone-gate-stroke)"></div>Gate</div>
        </div>
      </div>
    </div>
  {:else}
    <button class="expand-btn" on:click={() => showAgents.set(true)} title="Expand">
      <span>▶</span>
      <span class="expand-label">AGENTS</span>
    </button>
  {/if}
</aside>

<style>
  .panel {
    width: 280px;
    background: var(--bg-panel);
    border-right: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    transition: width var(--tr);
    overflow: hidden;
  }

  .panel.collapsed { width: 44px; }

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
    font-size: 10px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: var(--r-pill);
    background: var(--ai-dim);
    color: var(--ai);
    font-family: var(--mono);
  }

  .toggle, .expand-btn {
    background: none;
    border: 1px solid var(--border);
    cursor: pointer;
    color: var(--text-tertiary);
    border-radius: var(--r-sm);
    transition: all var(--tr);
  }

  .toggle {
    padding: 3px 6px;
    font-size: 10px;
  }

  .toggle:hover, .expand-btn:hover {
    background: var(--bg-hover);
    color: var(--ai);
    border-color: var(--ai);
  }

  .expand-btn {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: var(--sp-xs);
    padding: var(--sp-md) var(--sp-xs);
    width: 100%;
    height: 100%;
  }

  .expand-btn span:first-child { font-size: 12px; }
  .expand-label {
    writing-mode: vertical-rl;
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 1px;
    color: var(--text-tertiary);
  }

  .body {
    flex: 1;
    overflow-y: auto;
    padding: var(--sp-md);
  }

  .grid {
    display: flex;
    flex-direction: column;
    gap: var(--sp-sm);
  }

  .card {
    padding: var(--sp-md);
    background: var(--bg-card);
    border: 1px solid var(--border-subtle);
    border-radius: var(--r-md);
    transition: border-color var(--tr);
  }

  .card:hover {
    border-color: var(--ai);
  }

  .card-top {
    display: flex;
    align-items: center;
    gap: var(--sp-sm);
    margin-bottom: var(--sp-xs);
  }

  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex-shrink: 0;
    box-shadow: 0 0 6px currentColor;
  }

  .name {
    font-size: 12px;
    font-weight: 600;
    color: var(--text-primary);
  }

  .type {
    margin-left: auto;
    font-size: 9px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--text-tertiary);
    font-family: var(--mono);
  }

  .card-mid {
    display: flex;
    align-items: center;
    gap: var(--sp-sm);
    margin-bottom: var(--sp-sm);
  }

  .status {
    font-size: 9px;
    font-weight: 700;
    padding: 2px 6px;
    border-radius: var(--r-sm);
    text-transform: uppercase;
    letter-spacing: 0.3px;
    font-family: var(--mono);
  }

  .status.idle { background: rgba(255, 176, 32, 0.15); color: var(--status-idle); }
  .status.moving { background: var(--ai-dim); color: var(--ai); }
  .status.arrived { background: rgba(52, 211, 153, 0.15); color: var(--status-arrived); }

  .dest {
    font-size: 10px;
    color: var(--ai);
    font-family: var(--mono);
  }

  .battery {
    width: 100%;
    height: 3px;
    background: var(--border-subtle);
    border-radius: 2px;
    overflow: hidden;
  }

  .battery-fill {
    height: 100%;
    border-radius: 2px;
    transition: width 0.3s;
  }

  .legend {
    margin-top: var(--sp-md);
    padding: var(--sp-md);
    background: var(--bg-card);
    border: 1px solid var(--border-subtle);
    border-radius: var(--r-md);
  }

  .legend-title {
    display: block;
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 1px;
    color: var(--text-tertiary);
    margin-bottom: var(--sp-sm);
  }

  .legend-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: var(--sp-xs);
  }

  .legend-item {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 10px;
    color: var(--text-secondary);
  }

  .legend-swatch {
    width: 8px;
    height: 8px;
    border-radius: 2px;
    flex-shrink: 0;
  }
</style>
