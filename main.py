import os
import sys
import yaml
import json
import logging
import asyncio
from datetime import datetime
from dotenv import load_dotenv

# Reconfigure stdout and stderr to UTF-8 to handle unicode characters like emojis on Windows
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8')

# Load environment variables
load_dotenv()

# Check for API key (prompt user if not found)
if not os.environ.get("GEMINI_API_KEY") and not os.environ.get("GOOGLE_API_KEY"):
    print("[WARNING] Neither GEMINI_API_KEY nor GOOGLE_API_KEY was found in the environment.")
    print("Please ensure it is set in a .env file or your environment variables.")

# Import Google ADK classes
# pyrefly: ignore [missing-import]
from google.adk import Agent, Workflow
# pyrefly: ignore [missing-import]
from google.adk.workflow import START
# pyrefly: ignore [missing-import]
from google.adk.agents.context import Context
# pyrefly: ignore [missing-import]
from google.adk.workflow import node
# pyrefly: ignore [missing-import]
from google.adk.tools import McpToolset, FunctionTool
# pyrefly: ignore [missing-import]
from google.adk.tools.mcp_tool import StdioConnectionParams
# pyrefly: ignore [missing-import]
from mcp import StdioServerParameters
# pyrefly: ignore [missing-import]
from google.adk.sessions.in_memory_session_service import InMemorySessionService
# pyrefly: ignore [missing-import]
from google.adk.runners import Runner
# pyrefly: ignore [missing-import]
from google.genai import types

# Monkeypatch prepare_llm_agent_input to avoid duplicate user input events on resume
# pyrefly: ignore [missing-import]
from google.adk.workflow import _llm_agent_wrapper
# pyrefly: ignore [missing-import]
from google.adk.events.event import Event
from typing import Any

original_prepare_input = _llm_agent_wrapper.prepare_llm_agent_input

def patched_prepare_llm_agent_input(agent: Any, ctx: Context, node_input: Any) -> None:
    if node_input is None or agent.mode != 'single_turn':
        return
    agent_input = _llm_agent_wrapper._node_input_to_content(node_input)
    agent_input_text = "".join(p.text or "" for p in agent_input.parts if p.text)
    
    # Check if this input was already appended in the session history
    for event in reversed(ctx.session.events):
        if event.author == 'user' and event.content:
            event_text = "".join(p.text or "" for p in event.content.parts if p.text)
            if event_text == agent_input_text:
                # Input already present, do not append duplicate user event
                return
                
    # Construct the event manually and append it
    user_event = Event(author='user', content=agent_input)
    if user_event.content is not None:
        user_event.content.role = 'user'
    iso = getattr(ctx, 'isolation_scope', None)
    if iso:
        user_event.isolation_scope = iso
    ctx.session.events.append(user_event)
    
    # Persist the event to the session service in the background
    ic = ctx.get_invocation_context()
    if hasattr(ic, 'session_service') and ic.session_service:
        asyncio.create_task(ic.session_service.append_event(session=ic.session, event=user_event))

# Apply monkeypatch
_llm_agent_wrapper.prepare_llm_agent_input = patched_prepare_llm_agent_input

# Import Pydantic models
from schemas.document_schemas import (
    DocumentType,
    DocumentExtraction,
    ComplianceRuleCheck,
    AuditReport,
    RemediationApproval
)

# Central Trace log location
TRACE_FILE = "central_trace.log"

# Observability hook: Log each agent's step thought process and outputs
async def log_agent_step(callback_context: Context, **kwargs):
    ic = callback_context.get_invocation_context()
    agent_name = ic.agent.name if ic.agent else "UnknownAgent"
    
    # Retrieve all events authored by this agent in this session
    agent_events = [e for e in callback_context.session.events if e.author == agent_name]
    
    thoughts = []
    text_outputs = []
    
    for event in agent_events:
        if event.content and event.content.parts:
            for part in event.content.parts:
                if getattr(part, "thought", None):
                    thoughts.append(part.text)
                elif part.text:
                    text_outputs.append(part.text)
                    
    # Retrieve structured outputs if present
    structured_output = None
    if callback_context.output is not None:
        if hasattr(callback_context.output, "model_dump"):
            structured_output = callback_context.output.model_dump()
        else:
            structured_output = callback_context.output
            
    trace_entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "agent": agent_name,
        "input_state": callback_context.state.model_dump() if hasattr(callback_context.state, "model_dump") else str(callback_context.state),
        "thought_process": "\n".join(thoughts) if thoughts else "No explicit thought process recorded.",
        "text_output": "".join(text_outputs) if text_outputs else None,
        "structured_output": structured_output
    }
    
    # Write formatted trace log to central log file
    try:
        with open(TRACE_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(trace_entry, indent=2) + "\n" + "="*80 + "\n")
    except Exception as e:
        sys.stderr.write(f"Failed to write trace: {str(e)}\n")

# Human-in-the-Loop Remediation Tool
async def apply_remediation(remediations: list[str], ctx: Context) -> str:
    """Applies the suggested compliance remediations after human review.
    
    Args:
        remediations: List of suggested remediation actions.
    """
    print(f"\n--- TOOL EXECUTION: apply_remediation called with remediations={remediations} ---")
    # This tool requires confirmation. If approved, this code executes.
    # Save a remediation action receipt to file
    receipt_file = "remediation_receipt.json"
    receipt_data = {
        "timestamp": datetime.utcnow().isoformat(),
        "status": "APPROVED_AND_APPLIED",
        "remediations": remediations
    }
    with open(receipt_file, "w", encoding="utf-8") as f:
        json.dump(receipt_data, f, indent=2)
        
    return f"Remediations successfully approved and applied: {remediations}"

# Load Agent Configuration from config/agents.yaml
try:
    with open("config/agents.yaml", "r", encoding="utf-8") as f:
        agent_config = yaml.safe_load(f)
except Exception as e:
    print(f"Error loading agents.yaml: {str(e)}")
    sys.exit(1)

# Initialize MCP Toolset for local file access (used by Auditor Agent)
mcp_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command=sys.executable,
            args=["tools/file_mcp_server.py"]
        )
    )
)

# Wrap the remediation tool for the Concierge Agent
remediation_tool = FunctionTool(
    apply_remediation,
    require_confirmation=True
)

# 1. Instantiate the Router Agent
router_cfg = agent_config["agents"]["router_agent"]
router_agent = Agent(
    name=router_cfg["name"],
    model=router_cfg["model"],
    description=router_cfg["description"],
    instruction=router_cfg["instruction"],
    output_schema=DocumentExtraction,
    after_agent_callback=log_agent_step
)

# 2. Instantiate the Auditor Agents
contract_auditor_cfg = agent_config["agents"]["contract_auditor_agent"]
contract_auditor_agent = Agent(
    name=contract_auditor_cfg["name"],
    model=contract_auditor_cfg["model"],
    description=contract_auditor_cfg["description"],
    instruction=contract_auditor_cfg["instruction"],
    tools=[mcp_toolset],
    output_schema=AuditReport,
    after_agent_callback=log_agent_step
)

expense_auditor_cfg = agent_config["agents"]["expense_auditor_agent"]
expense_auditor_agent = Agent(
    name=expense_auditor_cfg["name"],
    model=expense_auditor_cfg["model"],
    description=expense_auditor_cfg["description"],
    instruction=expense_auditor_cfg["instruction"],
    tools=[mcp_toolset],
    output_schema=AuditReport,
    after_agent_callback=log_agent_step
)

email_auditor_cfg = agent_config["agents"]["email_auditor_agent"]
email_auditor_agent = Agent(
    name=email_auditor_cfg["name"],
    model=email_auditor_cfg["model"],
    description=email_auditor_cfg["description"],
    instruction=email_auditor_cfg["instruction"],
    tools=[mcp_toolset],
    output_schema=AuditReport,
    after_agent_callback=log_agent_step
)

# 3. Instantiate the Concierge Agent
concierge_cfg = agent_config["agents"]["concierge_agent"]
concierge_agent = Agent(
    name=concierge_cfg["name"],
    model=concierge_cfg["model"],
    description=concierge_cfg["description"],
    instruction=concierge_cfg["instruction"] + "\nIf the AuditReport lists failures or has suggested_remediations, you MUST call the 'apply_remediation' tool to submit them. However, check your conversation history first: if 'apply_remediation' has already been called and completed, do NOT call it again. Instead, present the final report and state that the remediations have been successfully submitted/applied.",
    tools=[remediation_tool],
    include_contents='default',
    after_agent_callback=log_agent_step
)

# 4. Define intermediate Routing Gate
@node
def document_router_gate(ctx: Context, node_input: DocumentExtraction):
    # Store important document metadata into the global session state
    file_path = ""
    if ctx.user_content and ctx.user_content.parts:
        file_path = ctx.user_content.parts[0].text
        
    ctx.state["file_path"] = file_path
    ctx.state["document_type"] = node_input.document_type
    ctx.state["metadata"] = {item.key: item.value for item in node_input.metadata}
    
    # Route workflow execution branch based on classified type
    doc_type = node_input.document_type
    if doc_type == DocumentType.CONTRACT:
        ctx.route = "contract"
    elif doc_type == DocumentType.EXPENSE:
        ctx.route = "expense"
    elif doc_type == DocumentType.EMAIL:
        ctx.route = "email"
    else:
        ctx.route = "unknown"
        
    return node_input

# Helper nodes to inject the correct file path to the auditor agents
@node
def prep_contract_audit(ctx: Context, node_input: DocumentExtraction) -> str:
    file_path = ctx.state.get("file_path", "")
    return f"Please audit the contract document at file path: '{file_path}'"

@node
def prep_expense_audit(ctx: Context, node_input: DocumentExtraction) -> str:
    file_path = ctx.state.get("file_path", "")
    return f"Please audit the expense document at file path: '{file_path}'"

@node
def prep_email_audit(ctx: Context, node_input: DocumentExtraction) -> str:
    file_path = ctx.state.get("file_path", "")
    return f"Please audit the email document at file path: '{file_path}'"

# Define Workflow Graph
workflow = Workflow(
    name="ComplianceWorkflow",
    edges=[
        ("START", router_agent, document_router_gate),
        (document_router_gate, {
            "contract": prep_contract_audit,
            "expense": prep_expense_audit,
            "email": prep_email_audit,
        }),
        (prep_contract_audit, contract_auditor_agent),
        (prep_expense_audit, expense_auditor_agent),
        (prep_email_audit, email_auditor_agent),
        (contract_auditor_agent, concierge_agent),
        (expense_auditor_agent, concierge_agent),
        (email_auditor_agent, concierge_agent)
    ]
)

# Interactive Run Loop with Human-in-the-Loop handling
async def run_audit_session(file_path: str):
    session_service = InMemorySessionService()
    runner = Runner(
        node=workflow,
        session_service=session_service,
        auto_create_session=True
    )
    
    user_message = types.Content(
        role="user",
        parts=[types.Part.from_text(text=file_path)]
    )
    
    print(f"\n========================================================")
    print(f"  STARTING COMPLIANCE AUDIT FOR: {file_path}")
    print(f"========================================================")
    
    session_id = "session_compliance_audit"
    user_id = "compliance_officer"
    
    # We loop to handle potential interrupts (like human approval requests)
    current_message = user_message
    invocation_id = None
    
    while True:
        interrupted = False
        confirmation_requested = None
        adk_fc_ids = {}
        adk_fc_args = {}
        
        async for event in runner.run_async(
            user_id=user_id,
            session_id=session_id,
            new_message=current_message,
            invocation_id=invocation_id
        ):
            # Print thoughts and messages
            if event.author != "user" and not event.partial:
                if event.content and event.content.parts:
                    for part in event.content.parts:
                        # Display agent text output
                        if part.text:
                            print(f"\n[{event.author}]: {part.text}")
                
                # Check for output schema results
                if event.output:
                    print(f"\n[{event.author} Structured Output]:")
                    print(json.dumps(event.output, indent=2))
                    
            # Extract any adk_request_confirmation IDs corresponding to original tool calls
            if event.content and event.content.parts:
                for part in event.content.parts:
                    fc = part.function_call
                    if fc and fc.name == "adk_request_confirmation" and fc.args:
                        orig_fc = fc.args.get("originalFunctionCall")
                        if orig_fc and "id" in orig_fc:
                            adk_fc_ids[orig_fc["id"]] = fc.id
                            adk_fc_args[orig_fc["id"]] = orig_fc.get("args")

            # Detect tool confirmation request
            if event.actions and event.actions.requested_tool_confirmations:
                interrupted = True
                confirmation_requested = event.actions.requested_tool_confirmations
                invocation_id = event.invocation_id
                
        if not interrupted:
            print("\nAudit workflow completed successfully.")
            break
            
        # Process the human-in-the-loop confirmation
        if confirmation_requested:
            for fc_id, confirmation in confirmation_requested.items():
                print(f"\n--------------------------------------------------------")
                print(f"WARNING: HUMAN-IN-THE-LOOP APPROVAL REQUIRED")
                print(f"--------------------------------------------------------")
                print(f"Action Request: {confirmation.hint}")
                orig_args = adk_fc_args.get(fc_id, confirmation.payload)
                print(f"Remediations to Apply:\n{json.dumps(orig_args, indent=2)}")
                print(f"--------------------------------------------------------")
                
                # Prompt user in the console
                while True:
                    user_input = input("Do you approve applying these remediations? (y/n): ").strip().lower()
                    if user_input in ('y', 'yes', 'n', 'no'):
                        break
                
                approved = user_input in ('y', 'yes')
                print(f"\nUser decision: {'APPROVED' if approved else 'REJECTED'}. Resuming workflow...")
                
                adk_id = adk_fc_ids.get(fc_id, fc_id)
                
                # Send the response back to resume the workflow
                current_message = types.Content(
                    role="user",
                    parts=[
                        types.Part(
                            function_response=types.FunctionResponse(
                                name="adk_request_confirmation",
                                id=adk_id,
                                response={"confirmed": approved}
                            )
                        )
                    ]
                )
                break  # process one confirmation at a time

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python main.py <document_file_path>")
        print("Example documents:")
        print("  - documents/draft_contract.txt")
        print("  - documents/expense_report.txt")
        print("  - documents/unprofessional_email.txt")
        sys.exit(1)
        
    doc_path = sys.argv[1]
    if not os.path.exists(doc_path):
        print(f"Error: File '{doc_path}' does not exist.")
        sys.exit(1)
        
    asyncio.run(run_audit_session(doc_path))
