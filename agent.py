import os, re
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.graph import StateGraph, MessagesState, START
from langgraph.prebuilt import ToolNode, tools_condition
from langchain_core.messages import SystemMessage, HumanMessage
import core

mcp = FastMCP("voice-of-punjab", stateless_http=True, json_response=True, streamable_http_path="/",
              transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))

@mcp.tool()
def track_complaint(complaint_id: str) -> str:
    """Get the status of a complaint by its tracking ID."""
    hit = core.find(complaint_id.strip().upper())
    return f"{hit[2]['category']}: {hit[2]['status']}" if hit else "No complaint with that ID."

@mcp.tool()
def check_duplicate(category: str, latitude: float, longitude: float) -> str:
    """Check for an open complaint of this category within 50 m."""
    return core.nearby(category, latitude, longitude) or "No duplicate found."

PROMPT = ("You help citizens of Punjab with civic complaints. Reply in the user's language, including Urdu. "
          "Use tools to track complaints. To file one, direct them to the complaint form. "
          "Never ask for CNIC, OTP or staff keys.")

async def chat(message: str) -> str:
    message = re.sub(r"\d{5}-?\d{7}-?\d", "[CNIC removed]", message)
    servers = {"vop": {"transport": "streamable_http", "url": os.environ["BASE_URL"] + "/mcp/"}}
    if os.getenv("N8N_MCP_URL"):
        servers["n8n"] = {"transport": "streamable_http", "url": os.environ["N8N_MCP_URL"],
                          "headers": {"Authorization": "Bearer " + os.getenv("N8N_MCP_TOKEN", "")}}
    tools = []
    for name, cfg in servers.items():
        try:
            tools += await MultiServerMCPClient({name: cfg}).get_tools()
        except Exception as e:
            print(name, "unavailable:", e)
    model = core.llm().bind_tools(tools)

    async def think(state: MessagesState):
        return {"messages": [await model.ainvoke([SystemMessage(PROMPT)] + state["messages"])]}

    g = StateGraph(MessagesState)
    g.add_node("agent", think)
    g.add_node("tools", ToolNode(tools))
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", tools_condition)
    g.add_edge("tools", "agent")
    result = await g.compile().ainvoke({"messages": [HumanMessage(message)]}, {"recursion_limit": 8})
    return str(result["messages"][-1].text)
