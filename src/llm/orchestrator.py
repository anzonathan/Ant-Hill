import json
import os
from typing import Optional

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None

try:
    import httpx
except ImportError:
    httpx = None


class LLMOrchestrator:
    def __init__(self, provider: str = "openai", model: str = "gpt-4"):
        self.provider = provider
        self.model = model
        self.client = None
        self.system_prompt = self.build_system_prompt()

        if provider == "openai" and OpenAI:
            self.client = OpenAI()
        elif provider == "ollama":
            self.base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")

    def build_system_prompt(self) -> str:
        return """You are the LLM orchestrator for a multi-agent robot swarm.

You receive natural language commands from the user and output JSON task allocations.

Available agents: {agents}
Available zones: {zones}
Agent statuses: idle, moving, stuck, arrived, offline

Output format (JSON only):
{
  "response": "human-readable explanation",
  "tasks": [
    {
      "agent": "agent_1",
      "goal": "zone_name",
      "constraints": ["avoid:red_zone"]
    }
  ],
  "strategy": "parallel_dispatch | sequential | swarm"
}

Rules:
- Never assign offline agents
- Respect no_go zones
- If conflict, suggest alternative
- Be concise in response field
"""

    def format_context(self, world_state: dict) -> str:
        agents_str = json.dumps(world_state.get("agents", {}), indent=2)
        zones_str = json.dumps(world_state.get("zones", {}), indent=2)
        prompt = self.system_prompt.format(agents=agents_str, zones=zones_str)
        return prompt

    async def interpret(
        self, user_message: str, world_state: dict
    ) -> dict:
        system = self.format_context(world_state)
        user_msg = f"World state:\n{json.dumps(world_state, indent=2)}\n\nUser command: {user_message}"

        if self.provider == "openai" and self.client:
            return await self._call_openai(system, user_msg)
        elif self.provider == "ollama":
            return await self._call_ollama(system, user_msg)
        else:
            return self._fallback_parse(user_message, world_state)

    async def _call_openai(self, system: str, user_msg: str) -> dict:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_msg},
            ],
            temperature=0.3,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        return json.loads(content)

    async def _call_ollama(self, system: str, user_msg: str) -> dict:
        if not httpx:
            return self._fallback_parse(user_msg, {})

        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user_msg},
                    ],
                    "stream": False,
                },
                timeout=30.0,
            )
            data = resp.json()
            content = data["message"]["content"]
            json_start = content.find("{")
            json_end = content.rfind("}") + 1
            return json.loads(content[json_start:json_end])

    def _fallback_parse(self, message: str, world_state: dict) -> dict:
        msg_lower = message.lower()
        tasks = []
        agents = world_state.get("agents", {})

        for aid, state in agents.items():
            if state.get("status") == "idle":
                if "warehouse" in msg_lower:
                    tasks.append({"agent": aid, "goal": "warehouse_a"})
                elif "charge" in msg_lower:
                    tasks.append({"agent": aid, "goal": "charging"})
                if len(tasks) >= 2:
                    break

        return {
            "response": f"Fallback: assigned {len(tasks)} idle agents",
            "tasks": tasks,
            "strategy": "sequential",
        }
