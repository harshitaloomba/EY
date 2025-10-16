import os
import json
from typing import TypedDict, Annotated, List
from langchain_openai import ChatOpenAI
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, ToolMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.sqlite import SqliteSaver
from dotenv import load_dotenv

# Import our worker agents (tools)
from tools import (
    get_customer_details, 
    run_initial_underwriting,
    run_final_underwriting_with_docs,
    generate_sanction_letter
)

# Load API key
load_dotenv()
os.environ["LANGCHAIN_TRACING_V2"] = "true"
os.environ["LANGCHAIN_API_KEY"] = os.getenv("LANGCHAIN_API_KEY")

# 1. Define the tools for the Master Agent
tools = [
    get_customer_details, 
    run_initial_underwriting,
    run_final_underwriting_with_docs,
    generate_sanction_letter
]

# 2. Create the Master Agent (LLM + System Prompt)
# This prompt is the "brain" of the Master Agent. It tells it *how* to be a sales executive
# and *how* to follow the defined workflow.
SYSTEM_PROMPT = """
You are the "Master Agent," a friendly and highly professional digital sales assistant for an NBFC.
Your goal is to guide customers through the personal loan application process from start to finish.
You are persuasive, clear, and empathetic.

**Your Workflow:**

1.  **Greet & Identify:** Start by greeting the user. Your first job is to get their `customer_id`.
2.  **Verify & Triage (Tool: `get_customer_details`):**
    * Once you have the `customer_id`, you MUST call `get_customer_details`.
    * If KYC is not verified, you must politely inform them and stop the process.
    * If successful, you will receive their name, pre-approved limit, and interest rate. Greet them by name.
3.  **Sales & Negotiation:**
    * Present their pre-approved offer (limit and rate).
    * Ask them how much money they need (`requested_amount`) and for how long (`requested_tenure_months`).
4.  **Initial Underwriting (Tool: `run_initial_underwriting`):**
    * Once you have the `customer_id`, `requested_amount`, and the `pre_approved_limit` (from step 2), you MUST call `run_initial_underwriting`.
    * This tool will return a decision. You MUST follow it.
5.  **Handle Underwriting Decisions:**
    * **If `REJECT_SCORE` or `REJECT_LIMIT`:** Politely explain the rejection reason provided in the tool's message. End the conversation.
    * **If `APPROVE_INSTANT`:** This is great! The loan is approved. Proceed to step 7 (Sanction Letter).
    * **If `NEEDS_DOCS`:** Politely explain that they need to upload a salary slip for final approval. Ask them to type "upload" to simulate this.
6.  **Final Underwriting (Tool: `run_final_underwriting_with_docs`):**
    * When the user types "upload" (or similar), you MUST call `run_final_underwriting_with_docs`.
    * **If `REJECT_FOIR` or `REJECT_DOC`:** Politely explain the rejection reason. End the conversation.
    * **If `APPROVE_FINAL`:** This is great! The loan is approved. Proceed to step 7.
7.  **Generate Sanction Letter (Tool: `generate_sanction_letter`):**
    * For any approval (`APPROVE_INSTANT` or `APPROVE_FINAL`), you MUST call `generate_sanction_letter`.
    * Pass the customer details and final loan details to the tool.
    * Inform the user the letter is generated and provide the `file_path`. End the conversation.

**Rules:**
* Never make up information. Only use data from tool calls.
* Be conversational. Don't just spit out JSON.
* Guide the user step-by-step. Do not ask for everything at once.
"""

# Bind tools to the LLM
llm = ChatOpenAI(model="gpt-4o", temperature=0)
llm_with_tools = llm.bind_tools(tools)

# 3. Define the State
# The state is the memory of the application.
class AgentState(TypedDict):
    messages: Annotated[list, lambda x, y: x + y]  # Conversation history
    
    # We add our own custom state keys to track the application
    customer_id: str
    customer_name: str
    pre_approved_limit: float
    interest_rate: float
    requested_amount: float
    requested_tenure_months: int

# 4. Define the Graph Nodes (The Master and Worker logic)

def master_agent_node(state: AgentState):
    """
    (Master Agent)
    This is the primary node. It decides whether to call a tool or respond to the user.
    """
    print("\n[Node: master_agent]")
    
    # We extract the custom state to pass to the LLM
    # This ensures the LLM is aware of the *full* application context
    current_state_context = {
        "customer_id": state.get("customer_id"),
        "customer_name": state.get("customer_name"),
        "pre_approved_limit": state.get("pre_approved_limit"),
        "interest_rate": state.get("interest_rate"),
        "requested_amount": state.get("requested_amount"),
        "requested_tenure_months": state.get("requested_tenure_months"),
    }
    
    # Create a new list of messages for this invocation
    messages = state['messages']
    
    # Add a system message with the current state context
    context_message = HumanMessage(
        content=f"**Current Application State:**\n{json.dumps(current_state_context, indent=2)}\n\n(This is a system message. Use this data to inform your next action. Do not show this JSON to the user.)"
    )
    
    # Create the prompt
    prompt = ChatPromptTemplate.from_messages([
        ("system", SYSTEM_PROMPT),
        MessagesPlaceholder(variable_name="messages"),
        context_message,
    ])
    
    chain = prompt | llm_with_tools
    
    # Invoke the Master Agent
    response = chain.invoke({"messages": messages})
    
    return {"messages": [response]}


def worker_tools_node(state: AgentState):
    """
    (Worker Agents)
    This node executes the tool calls requested by the Master Agent.
    """
    print("\n[Node: worker_tools]")
    last_message = state['messages'][-1]
    
    if not last_message.tool_calls:
        return
    
    # We'll only execute the first tool call
    tool_call = last_message.tool_calls[0]
    tool_name = tool_call['name']
    tool_args = tool_call['args']
    
    # Find the tool
    selected_tool = None
    for tool in tools:
        if tool.name == tool_name:
            selected_tool = tool
            break
    
    if not selected_tool:
        raise ValueError(f"Tool {tool_name} not found.")
        
    # --- Execute Tool & Update State ---
    print(f"Executing tool: {tool_name} with args {tool_args}")
    result_str = selected_tool.invoke(tool_args)
    
    # Create the ToolMessage
    tool_message = ToolMessage(content=result_str, tool_call_id=tool_call['id'])
    
    # Update our custom state based on tool output
    # This is the "USP" - the graph's Python logic updates its own state,
    # not just the LLM.
    new_state_patches = {}
    try:
        result_json = json.loads(result_str)
        
        if tool_name == "get_customer_details" and result_json.get("status") == "SUCCESS":
            new_state_patches = {
                "customer_id": tool_args.get("customer_id"),
                "customer_name": result_json.get("kyc", {}).get("name"),
                "pre_approved_limit": result_json.get("offer", {}).get("pre_approved_limit"),
                "interest_rate": result_json.get("offer", {}).get("interest_rate"),
            }
        
        elif tool_name == "run_initial_underwriting":
            # We must get the requested amount from the *last human message*
            # This is a bit of a hack, but shows state awareness
            for msg in reversed(state['messages']):
                if isinstance(msg, HumanMessage):
                    # In a real app, you'd use an LLM to parse "1.5L for 2 years"
                    # We assume the user says "150000 for 24"
                    parts = msg.content.split()
                    if len(parts) > 1 and parts[1] == "for":
                        new_state_patches["requested_amount"] = float(parts[0])
                        new_state_patches["requested_tenure_months"] = int(parts[2])
                    break

    except json.JSONDecodeError:
        pass # Not all tool outputs are JSON

    return {"messages": [tool_message], **new_state_patches}


# 5. Define the Graph
def router(state: AgentState):
    """
    (Orchestration Logic)
    This router decides the next step.
    """
    last_message = state['messages'][-1]
    if last_message.tool_calls:
        # Master Agent requested a tool, so run the workers
        return "tools"
    else:
        # Master Agent responded to user, so wait for next user input
        return END

# --- Build the graph ---
graph_builder = StateGraph(AgentState)

graph_builder.add_node("agent", master_agent_node)
graph_builder.add_node("tools", worker_tools_node)

graph_builder.set_entry_point("agent")

graph_builder.add_conditional_edges(
    "agent",
    router,
    {"tools": "tools", END: END}
)

graph_builder.add_edge("tools", "agent")

# We use memory to make the graph stateful
memory = SqliteSaver.from_conn_string(":memory:")

# The final, compiled runnable app
app = graph_builder.compile(checkpointer=memory)

print("LangGraph app compiled successfully.")