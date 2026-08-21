<script lang="ts">
  import { onMount } from 'svelte';
  import { worldState, type Agent, type Zone } from '$lib/stores';

  export let onCellClick: (x: number, y: number) => void = () => {};

  const CELL = 40;
  const GRID = 25;

  let canvas: HTMLCanvasElement;
  let ctx: CanvasRenderingContext2D;

  $: agents = $worldState.agents;
  $: zones = $worldState.zones;
  $: obstacles = $worldState.obstacles;

  function getThemeColors() {
    const s = getComputedStyle(document.documentElement);
    return {
      bg: s.getPropertyValue('--bg-deep').trim(),
      grid: s.getPropertyValue('--grid').trim(),
      obstacle: s.getPropertyValue('--obstacle').trim(),
      obstacleStroke: s.getPropertyValue('--obstacle-stroke').trim(),
      textPrimary: s.getPropertyValue('--text-primary').trim(),
      textSecondary: s.getPropertyValue('--text-secondary').trim(),
      ai: s.getPropertyValue('--ai').trim(),
      aiDim: s.getPropertyValue('--ai-dim').trim(),
      hazard: s.getPropertyValue('--hazard').trim(),
      zoneWarehouse: s.getPropertyValue('--zone-warehouse').trim(),
      zoneWarehouseStroke: s.getPropertyValue('--zone-warehouse-stroke').trim(),
      zoneHazard: s.getPropertyValue('--zone-hazard').trim(),
      zoneHazardStroke: s.getPropertyValue('--zone-hazard-stroke').trim(),
      zoneCharging: s.getPropertyValue('--zone-charging').trim(),
      zoneChargingStroke: s.getPropertyValue('--zone-charging-stroke').trim(),
      zoneDepot: s.getPropertyValue('--zone-depot').trim(),
      zoneDepotStroke: s.getPropertyValue('--zone-depot-stroke').trim(),
      zoneLoading: s.getPropertyValue('--zone-loading').trim(),
      zoneLoadingStroke: s.getPropertyValue('--zone-loading-stroke').trim(),
      zoneGate: s.getPropertyValue('--zone-gate').trim(),
      zoneGateStroke: s.getPropertyValue('--zone-gate-stroke').trim(),
    };
  }

  function zoneStyle(name: string, colors: ReturnType<typeof getThemeColors>) {
    if (name.includes('red')) return { fill: colors.zoneHazard, stroke: colors.zoneHazardStroke };
    if (name.includes('charging')) return { fill: colors.zoneCharging, stroke: colors.zoneChargingStroke };
    if (name.includes('depot')) return { fill: colors.zoneDepot, stroke: colors.zoneDepotStroke };
    if (name.includes('dock')) return { fill: colors.zoneLoading, stroke: colors.zoneLoadingStroke };
    if (name.includes('gate')) return { fill: colors.zoneGate, stroke: colors.zoneGateStroke };
    return { fill: colors.zoneWarehouse, stroke: colors.zoneWarehouseStroke };
  }

  function draw() {
    if (!ctx) return;
    const c = getThemeColors();
    const size = GRID * CELL;

    ctx.fillStyle = c.bg;
    ctx.fillRect(0, 0, size, size);

    // Grid
    ctx.strokeStyle = c.grid;
    ctx.lineWidth = 0.5;
    for (let i = 0; i <= GRID; i++) {
      ctx.beginPath(); ctx.moveTo(i * CELL, 0); ctx.lineTo(i * CELL, size); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, i * CELL); ctx.lineTo(size, i * CELL); ctx.stroke();
    }

    // Obstacles
    ctx.fillStyle = c.obstacle;
    ctx.strokeStyle = c.obstacleStroke;
    ctx.lineWidth = 1;
    obstacles.forEach(o => {
      ctx.fillRect(o.x * CELL + 2, o.y * CELL + 2, CELL - 4, CELL - 4);
      ctx.strokeRect(o.x * CELL + 2, o.y * CELL + 2, CELL - 4, CELL - 4);
    });

    // Zones
    Object.entries(zones).forEach(([name, zone]) => {
      const z = zoneStyle(name, c);
      ctx.fillStyle = z.fill;
      ctx.fillRect(zone.x * CELL, zone.y * CELL, CELL, CELL);
      ctx.strokeStyle = z.stroke;
      ctx.lineWidth = 2;
      ctx.strokeRect(zone.x * CELL, zone.y * CELL, CELL, CELL);
      ctx.lineWidth = 1;
      ctx.fillStyle = c.textSecondary;
      ctx.font = '600 10px Inter';
      ctx.fillText((zone.label || name).slice(0, 6), zone.x * CELL + 4, zone.y * CELL + 20);
    });

    // Trajectory vectors (AI cyan dashed lines)
    Object.entries(agents).forEach(([id, agent]) => {
      if (agent.path?.length > 0) {
        // Glow effect for moving agents
        if (agent.status === 'moving') {
          ctx.shadowColor = c.ai;
          ctx.shadowBlur = 8;
        }
        ctx.strokeStyle = c.ai;
        ctx.lineWidth = 2;
        ctx.setLineDash([6, 4]);
        ctx.globalAlpha = 0.7;
        ctx.beginPath();
        ctx.moveTo(agent.x * CELL + CELL / 2, agent.y * CELL + CELL / 2);
        agent.path.forEach(p => ctx.lineTo(p[0] * CELL + CELL / 2, p[1] * CELL + CELL / 2));
        ctx.stroke();
        ctx.setLineDash([]);
        ctx.globalAlpha = 1;
        ctx.shadowBlur = 0;
        ctx.lineWidth = 1;

        // Trajectory endpoint marker
        const last = agent.path[agent.path.length - 1];
        ctx.strokeStyle = c.ai;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(last[0] * CELL + CELL / 2, last[1] * CELL + CELL / 2, 5, 0, Math.PI * 2);
        ctx.stroke();
      }
    });

    // Agents
    Object.entries(agents).forEach(([id, agent]) => {
      const x = agent.x * CELL;
      const y = agent.y * CELL;
      const moving = agent.status === 'moving';

      // Glow
      if (moving) {
        ctx.shadowColor = agent.color;
        ctx.shadowBlur = 16;
      }

      // Body
      ctx.fillStyle = agent.color;
      ctx.beginPath();
      if (agent.type === 'drone') {
        ctx.moveTo(x + CELL / 2, y + 4);
        ctx.lineTo(x + CELL - 4, y + CELL / 2);
        ctx.lineTo(x + CELL / 2, y + CELL - 4);
        ctx.lineTo(x + 4, y + CELL / 2);
      } else {
        ctx.arc(x + CELL / 2, y + CELL / 2, 14, 0, Math.PI * 2);
      }
      ctx.fill();

      ctx.shadowBlur = 0;

      // Border
      ctx.strokeStyle = moving ? '#fff' : 'rgba(255,255,255,0.4)';
      ctx.lineWidth = moving ? 3 : 2;
      ctx.stroke();
      ctx.lineWidth = 1;

      // Label
      ctx.fillStyle = '#fff';
      ctx.font = 'bold 11px Inter';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(id.replace('agent_', ''), x + CELL / 2, y + CELL / 2);
      ctx.textAlign = 'start';
      ctx.textBaseline = 'alphabetic';
    });
  }

  function handleClick(e: MouseEvent) {
    const rect = canvas.getBoundingClientRect();
    const x = Math.floor((e.clientX - rect.left) / CELL);
    const y = Math.floor((e.clientY - rect.top) / CELL);
    onCellClick(x, y);
  }

  onMount(() => {
    ctx = canvas.getContext('2d')!;
    const interval = setInterval(draw, 50);
    return () => clearInterval(interval);
  });
</script>

<canvas
  bind:this={canvas}
  width={GRID * CELL}
  height={GRID * CELL}
  on:click={handleClick}
  role="img"
  aria-label="World simulation grid"
/>

<style>
  canvas {
    border: 1px solid var(--border);
    border-radius: var(--r-lg);
    box-shadow: var(--sh-md);
    cursor: crosshair;
  }
</style>
