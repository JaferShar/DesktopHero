"""
Claude Sonnet controls the simulated ElRobot through the MCP server.

    export ANTHROPIC_API_KEY=sk-ant-...
    python agent.py "pick up the cube and put it next to the blue pen"

The script starts robot_mcp_server.py (which opens the MuJoCo viewer), hands its
tools to Claude, and runs the tool-use loop until Claude is done.
"""
import asyncio
import json
import os
import sys

import anthropic
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

MODEL = os.environ.get("ELROBOT_MODEL", "claude-haiku-5-5")  # or claude-sonnet-5-5
HERE = os.path.dirname(os.path.abspath(__file__))

SYSTEM = (
    "You control a real-time simulated 7-DOF robot arm with a parallel gripper on a desk, "
    "using the tools provided. Always call get_scene_state first and read object positions "
    "from it - never guess coordinates. Use pick_object and place_at for pick-and-place; "
    "use the single-step tools only to recover from a failure. Check 'holding' after a pick. "
    "If a step fails, read the error, adjust and retry. Finish with a one-sentence summary."
)


def _attr(obj, *names):
    """mcp 2.x uses snake_case (input_schema), mcp 1.x camelCase (inputSchema)."""
    for n in names:
        if hasattr(obj, n):
            return getattr(obj, n)
    return None


async def run(task: str):
    server = StdioServerParameters(command=sys.executable,
                                   args=[os.path.join(HERE, "robot_mcp_server.py")],
                                   env=dict(os.environ))
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            tools = [{"name": t.name, "description": t.description or "",
                      "input_schema": _attr(t, "input_schema", "inputSchema")}
                     for t in listed.tools]
            print(f"[agent] {len(tools)} robot tools: {[t['name'] for t in tools]}")
            if task == "--list-tools":
                return

            client = anthropic.Anthropic()
            messages = [{"role": "user", "content": task}]
            for turn in range(40):
                resp = client.messages.create(model=MODEL, max_tokens=1024, system=SYSTEM,
                                              tools=tools, messages=messages)
                messages.append({"role": "assistant", "content": resp.content})
                for block in resp.content:
                    if block.type == "text" and block.text.strip():
                        print(f"\n[claude] {block.text.strip()}")
                if resp.stop_reason != "tool_use":
                    break

                results = []
                for block in resp.content:
                    if block.type != "tool_use":
                        continue
                    print(f"[tool]   {block.name}({json.dumps(block.input)})")
                    out = await session.call_tool(block.name, block.input)
                    text = "\n".join(c.text for c in out.content if getattr(c, "type", "") == "text")
                    print(f"         -> {text[:160].replace(chr(10), ' ')}")
                    results.append({"type": "tool_result", "tool_use_id": block.id,
                                    "content": text,
                                    "is_error": bool(_attr(out, "is_error", "isError"))})
                messages.append({"role": "user", "content": results})


if __name__ == "__main__":
    task = " ".join(sys.argv[1:]) or "Pick up the cube and lift it."
    asyncio.run(run(task))
