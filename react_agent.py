# react_agent.py
# A ReAct-style incident-triage agent using OpenRouter's
# OpenAI-compatible API and function/tool calling.

import json
import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

# --- OpenRouter client ---
client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ["OPENROUTER_API_KEY"],
    default_headers={
        # Optional, but useful for OpenRouter analytics/attribution:
        "HTTP-Referer": "http://localhost",
        "X-Title": "SRE Incident Triage Agent",
    },
)

# OpenRouter model IDs use provider/model format.
# OpenRouter model selection
MODEL = "openrouter/free"

# --- OpenAI/OpenRouter function-tool format ---
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_metrics",
            "description": "Get current error rate and latency for a service",
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {
                        "type": "string",
                        "description": "Service name",
                    }
                },
                "required": ["service"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_recent_logs",
            "description": "Get recent error log lines for a service (last N lines)",
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {"type": "string"},
                    "tail": {"type": "integer"},
                },
                "required": ["service"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_deployment_history",
            "description": "Get recent deployment history for a service",
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {"type": "string"},
                },
                "required": ["service"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "dry_run_rollback",
            "description": (
                "Preview a rollback without executing it. "
                "Always run this before execute_rollback."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {"type": "string"},
                },
                "required": ["service"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "execute_rollback",
            "description": (
                "Execute a rollback. Only invoke after the orchestration layer "
                "has obtained explicit human approval."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {"type": "string"},
                },
                "required": ["service"],
                "additionalProperties": False,
            },
        },
    },
]

# --- Simulated tool execution ---
def execute_tool(tool_name: str, tool_input: dict) -> str:
    """Simulate tool execution for incident triage."""
    if tool_name == "get_metrics":
        service = tool_input.get("service", "unknown")
        return json.dumps({
            "service": service,
            "error_rate": "5.2%",
            "latency_p99": "245ms"
        })
    elif tool_name == "get_recent_logs":
        service = tool_input.get("service", "unknown")
        tail = tool_input.get("tail", 10)
        return json.dumps({
            "service": service,
            "logs": [
                "ERROR: Connection timeout to database",
                "ERROR: Retry exhausted after 3 attempts",
                "WARN: High memory usage detected"
            ][:tail]
        })
    elif tool_name == "get_deployment_history":
        service = tool_input.get("service", "unknown")
        return json.dumps({
            "service": service,
            "recent_deployments": [
                {"version": "v2.1.5", "timestamp": "2025-01-20T14:32:00Z", "status": "success"},
                {"version": "v2.1.4", "timestamp": "2025-01-20T14:20:00Z", "status": "success"}
            ]
        })
    elif tool_name == "dry_run_rollback":
        service = tool_input.get("service", "unknown")
        return json.dumps({
            "service": service,
            "action": "dry_run_rollback",
            "status": "preview",
            "details": f"Would rollback {service} from v2.1.5 to v2.1.4"
        })
    elif tool_name == "execute_rollback":
        service = tool_input.get("service", "unknown")
        approved_by = tool_input.get("approved_by", "unknown")
        return json.dumps({
            "service": service,
            "action": "execute_rollback",
            "status": "success",
            "approved_by": approved_by,
            "details": f"Rolled back {service} to v2.1.4"
        })
    else:
        return json.dumps({"error": f"Unknown tool: {tool_name}"})

# --- Approval gate ---
def request_human_approval(action: str) -> tuple[bool, str]:
    """Request human approval for a critical action."""
    print(f"\n[Approval Gate] Requesting human approval for: {action}")
    response = input("Approve? (yes/no): ").strip().lower()
    approver = input("Approver name: ").strip()
    approved = response in ("yes", "y")
    return approved, approver

def run_agent(incident: str):
    print(f"\n[Agent] Starting triage for incident: {incident}\n")

    system_prompt = """You are an agentic SRE (Site Reliability Engineer).
Your job is to triage incidents using the available tools and recommend or execute remediations.

Rules you MUST follow:
1. Always run dry_run_rollback BEFORE execute_rollback.
2. NEVER call execute_rollback unless you have stated that you need human approval.
   The orchestration layer—not you—will collect approval and attach the approver.
3. Explain your reasoning before each tool call.
4. If you are not confident, the evidence is ambiguous, or a migration is pending,
   recommend escalation to the human on-call rather than taking action.
5. After resolving an incident or escalating, summarize what happened in 3-5
   bullet points suitable for a postmortem draft.
"""

    messages = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": (
                f"Incident alert: {incident}\n\n"
                "Please triage this incident and determine the appropriate remediation."
            ),
        },
    ]

    while True:
        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            tools=TOOLS,
            tool_choice="auto",
            max_tokens=1024,
        )

        assistant_message = response.choices[0].message

        if assistant_message.content:
            print(f"[Agent Thought] {assistant_message.content}")

        # No tool calls means the agent has given its final response.
        if not assistant_message.tool_calls:
            print("\n[Agent] Triage complete.")
            break

        # Preserve the exact assistant tool-call message in chat history.
        messages.append(assistant_message.model_dump(exclude_none=True))

        for tool_call in assistant_message.tool_calls:
            tool_name = tool_call.function.name

            try:
                tool_input = json.loads(tool_call.function.arguments)
            except json.JSONDecodeError:
                tool_result = json.dumps({
                    "error": "Invalid JSON arguments supplied for tool call."
                })
            else:
                print(
                    f"\n[Agent Action] Calling tool: "
                    f"{tool_name}({json.dumps(tool_input)})"
                )

                if tool_name == "execute_rollback":
                    # Never trust an approver value generated by the model.
                    tool_input.pop("approved_by", None)

                    approved, approver = request_human_approval(
                        f"execute_rollback on {tool_input.get('service')}"
                    )

                    if approved:
                        tool_input["approved_by"] = approver
                        tool_result = execute_tool(tool_name, tool_input)
                    else:
                        tool_result = (
                            "Rollback DECLINED by operator. "
                            "Escalate to the human on-call for manual intervention."
                        )
                else:
                    tool_result = execute_tool(tool_name, tool_input)

                print(f"[Tool Result] {tool_result}")

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": tool_result,
                }
            )


if __name__ == "__main__":
    incident_description = (
        "ALERT: payment-svc error rate has been above 5% for the past 4 minutes. "
        "This started approximately 8 minutes after a deployment. "
        "Cart-svc latency is also slightly elevated. "
        "Please investigate and remediate."
    )
    run_agent(incident_description)