import logging
import json
import os
from typing import Any, Dict, List

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

import chainlit as cl
from openai import AsyncOpenAI
import requests
from fastmcp import Client as MCPClient
from dapr.clients import DaprClient
import database

try:
    from duckduckgo_search import DDGS
    DDGS_AVAILABLE = True
    logger.info("DuckDuckGo Search available.")
except ImportError:
    try:
        from ddgs import DDGS
        DDGS_AVAILABLE = True
        logger.info("DuckDuckGo Search (ddgs) available.")
    except ImportError as e:
        DDGS_AVAILABLE = False
        logger.error(f"Warning: DuckDuckGo Search not available: {e}")

try:
    import trafilatura
    TRAFILATURA_AVAILABLE = True
    logger.info("Trafilatura available.")
except ImportError as e:
    TRAFILATURA_AVAILABLE = False
    logger.error(f"Warning: Trafilatura not available: {e}")

client = AsyncOpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
DEFAULT_MODEL = "gpt-4o"

MCP_SERVER_URL = os.environ.get("MCP_SERVER_URL") or "http://localhost:8080/sse"
mcp_client = None
logger.info(f"MCP server URL: {MCP_SERVER_URL}")

# --- Tool Definitions ---

SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "search_web",
        "description": "Search the web for information and resources.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The search query string."}
            },
            "required": ["query"]
        }
    }
}

VISIT_TOOL = {
    "type": "function",
    "function": {
        "name": "visit_page",
        "description": "Visit a URL and extract its text content.",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "The URL to visit."}
            },
            "required": ["url"]
        }
    }
}

NOTIFY_TOOL = {
    "type": "function",
    "function": {
        "name": "notify_tutor",
        "description": "Notify a tutor or supervisor about an issue, or when user requests human assistance.",
        "parameters": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": "Description of the issue."},
                "urgency": {
                    "type": "string",
                    "enum": ["low", "medium", "high", "critical"],
                    "description": "Urgency level."
                }
            },
            "required": ["reason", "urgency"]
        }
    }
}

LOCAL_TOOLS = [SEARCH_TOOL, VISIT_TOOL, NOTIFY_TOOL]
TOOLS = LOCAL_TOOLS.copy()

# --- UI Commands ---

COMMANDS = [
    {
        "id": "Search",
        "icon": "globe",
        "description": "Research on the web",
        "button": True,
        "persistent": True
    },
]

# --- Helper Functions ---

async def search_web(query: str) -> str:
    """Performs a search using DuckDuckGo."""
    logger.info(f"Tool Call: search_web(query='{query}')")

    if not DDGS_AVAILABLE:
        return "Search is currently unavailable (missing dependency)."
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=5))

        if not results:
            return "No results found."

        formatted_text = "Search results:\n\n"
        for i, result in enumerate(results, 1):
            formatted_text += f"{i}. **{result['title']}**\n"
            formatted_text += f"   URL: {result['href']}\n"
            formatted_text += f"   {result['body']}\n\n"

        logger.info(f"search_web: Success, found {len(results)} results.")
        return formatted_text
    except Exception as e:
        logger.error(f"search_web failed: {e}", exc_info=True)
        return f"Search failed: {str(e)}"


async def visit_page(url: str) -> str:
    """Visits a URL and extracts text using Trafilatura."""
    logger.info(f"Tool Call: visit_page(url='{url}')")

    if not TRAFILATURA_AVAILABLE:
        return "Page visiting is currently unavailable (missing dependency)."
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()

        text = trafilatura.extract(response.text)

        if not text:
            logger.warning(f"visit_page: No text extracted from {url}")
            return f"No text content extractable from {url}"

        logger.info(f"visit_page: Success, extracted {len(text)} chars.")
        return f"Page Content ({url}):\n\n{text[:5000]}..."
    except Exception as e:
        logger.error(f"visit_page failed: {e}", exc_info=True)
        return f"Failed to visit page: {str(e)}"


# --- MCP Helper Functions ---

async def fetch_mcp_tools() -> List[Dict[str, Any]]:
    """Fetches available tools from the MCP server and converts to OpenAI format."""
    global TOOLS
    try:
        client = MCPClient(MCP_SERVER_URL)
        async with client:
            mcp_tools = await client.list_tools()
            logger.info(f"Fetched {len(mcp_tools)} tools from MCP server")

            openai_tools = []
            for tool in mcp_tools:
                openai_tool = {
                    "type": "function",
                    "function": {
                        "name": f"mcp_{tool.name}",
                        "description": tool.description or f"MCP tool: {tool.name}",
                        "parameters": tool.inputSchema if tool.inputSchema else {"type": "object", "properties": {}}
                    }
                }
                openai_tools.append(openai_tool)
                logger.info(f"Added MCP tool: {tool.name}")

            TOOLS = LOCAL_TOOLS.copy() + openai_tools
            return openai_tools
    except Exception as e:
        logger.error(f"Failed to fetch MCP tools: {e}", exc_info=True)
        return []


async def call_mcp_tool(tool_name: str, arguments: Dict[str, Any]) -> str:
    """Calls an MCP tool and returns the result."""
    actual_name = tool_name[4:] if tool_name.startswith("mcp_") else tool_name

    logger.info(f"Calling MCP tool: {actual_name} with args: {arguments}")

    try:
        client = MCPClient(MCP_SERVER_URL)
        async with client:
            result = await client.call_tool(actual_name, arguments)

            if hasattr(result, 'content') and result.content:
                content_parts = []
                for item in result.content:
                    if hasattr(item, 'text'):
                        content_parts.append(item.text)
                    else:
                        content_parts.append(str(item))
                return "\n".join(content_parts)

            return str(result)
    except Exception as e:
        logger.error(f"MCP tool call failed: {e}", exc_info=True)
        return f"MCP tool error: {str(e)}"


async def send_alert(reason: str, urgency: str) -> str:
    """Publishes an alert to the tutor notification topic via Dapr Pub/Sub."""
    from datetime import datetime

    alert_data = {
        "reason": reason,
        "urgency": urgency,
        "timestamp": datetime.utcnow().isoformat(),
        "source": "research-buddy"
    }

    try:
        with DaprClient() as dapr_client:
            dapr_client.publish_event(
                pubsub_name="study_events",
                topic_name="tutor-notifications",
                data=json.dumps(alert_data),
                data_content_type="application/json"
            )
        logger.info(f"Alert published: {alert_data}")
        return f"✅ Notification sent. Reason: {reason}, Urgency: {urgency}"
    except Exception as e:
        logger.error(f"Failed to publish alert: {e}")
        return f"⚠️ Failed to send notification: {str(e)}"


# --- Agent Logic ---

async def process_tool_calls(tool_calls: list, context_messages: List[Dict[str, Any]], msg: cl.Message):
    """Executes tools and appends results to context."""

    status_msg = cl.Message(content="Running tools...", author="Tool")
    await status_msg.send()

    for tool_call in tool_calls:
        try:
            function_name = tool_call.function.name
            arguments = json.loads(tool_call.function.arguments)

            logger.info(f"Processing tool call: {function_name} with args {arguments}")

            result_content = ""

            if function_name == "search_web":
                status_msg.content = f"Searching for: {arguments['query']}"
                await status_msg.update()
                result_content = await search_web(arguments['query'])

            elif function_name == "visit_page":
                status_msg.content = f"Visiting: {arguments['url']}"
                await status_msg.update()
                result_content = await visit_page(arguments['url'])

            elif function_name == "notify_tutor":
                status_msg.content = f"Sending notification..."
                await status_msg.update()
                result_content = await send_alert(arguments['reason'], arguments['urgency'])

            elif function_name.startswith("mcp_"):
                status_msg.content = f"Calling MCP tool: {function_name[4:]}"
                await status_msg.update()
                result_content = await call_mcp_tool(function_name, arguments)

            context_messages.append({
                "tool_call_id": tool_call.id,
                "role": "tool",
                "name": function_name,
                "content": result_content
            })

        except Exception as e:
            logger.error(f"Error executing tool {function_name}: {e}", exc_info=True)
            context_messages.append({
                 "tool_call_id": tool_call.id,
                 "role": "tool",
                 "name": function_name,
                 "content": f"Error executing {function_name}: {str(e)}"
            })

    await status_msg.remove()
    await msg.stream_token("\n\n")

    stream = await client.chat.completions.create(
        model=DEFAULT_MODEL,
        messages=context_messages,
        stream=True
    )

    response_content = ""
    async for chunk in stream:
        if chunk.choices[0].delta.content:
            content = chunk.choices[0].delta.content
            response_content += content
            await msg.stream_token(content)

    return response_content


async def run_conversation(messages: List[Dict[str, Any]]) -> str:
    """Main conversation loop."""
    msg = cl.Message(content="", author="Assistant")

    try:
        stream = await client.chat.completions.create(
            model=DEFAULT_MODEL,
            messages=messages,
            tools=TOOLS,
            tool_choice="auto",
            stream=True
        )

        final_content = ""
        tool_calls = []

        async for chunk in stream:
            delta = chunk.choices[0].delta

            if delta.content:
                final_content += delta.content
                await msg.stream_token(delta.content)

            if delta.tool_calls:
                for tc in delta.tool_calls:
                    if tc.index >= len(tool_calls):
                        tool_calls.append(tc)
                    else:
                        if tc.function.arguments:
                            tool_calls[tc.index].function.arguments += tc.function.arguments

        response_tool_calls = []
        for tc in tool_calls:
            response_tool_calls.append({
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.function.name,
                    "arguments": tc.function.arguments
                }
            })

        assistant_message = {"role": "assistant", "content": final_content}
        if response_tool_calls:
            assistant_message["tool_calls"] = response_tool_calls

        messages.append(assistant_message)

        if not final_content and not tool_calls:
            await msg.stream_token("I'm not sure what to do.")
            return "I'm not sure what to do."

        if response_tool_calls:
            await msg.send()
            final_answer = await process_tool_calls(tool_calls, messages, msg)
            messages.append({"role": "assistant", "content": final_answer})
            await msg.update()
            return final_answer

        else:
            await msg.send()
            return final_content

    except Exception as e:
        err = f"Error: {str(e)}"
        logger.error(f"Error in run_conversation: {e}", exc_info=True)
        await cl.Message(content=err).send()
        return err


@cl.on_chat_start
async def start_chat():
    await cl.context.emitter.set_commands(COMMANDS)

    session_id = cl.user_session.get("id") or str(id(cl.user_session))
    cl.user_session.set("session_id", session_id)

    mcp_tools = await fetch_mcp_tools()
    if mcp_tools:
        tool_names = [t['function']['name'][4:] for t in mcp_tools]
        logger.info(f"Loaded MCP tools: {tool_names}")
        await cl.Message(content=f"Connected to knowledge base. Available tools: {', '.join(tool_names)}").send()
    else:
        logger.warning("No MCP tools loaded")

    system_prompt = """You are a helpful research assistant with access to multiple tools:

**Web Tools:**
- search_web: Find information on the web
- visit_page: Read and extract content from a specific URL

**Knowledge Tools (MCP):**
You have access to MCP tools that allow querying databases and knowledge sources.

You have access to the full conversation history.

Always explain what you're doing and present results clearly."""

    cl.user_session.set("system_prompt", system_prompt)

    history = database.get_chat_history(session_id, limit=50)
    if history:
        logger.info(f"Loaded {len(history)} messages from history for session {session_id}")


@cl.on_message
async def on_message(msg: cl.Message):
    session_id = cl.user_session.get("session_id")
    base_system_prompt = cl.user_session.get("system_prompt")

    database.add_message(session_id, "user", msg.content)

    history = database.get_chat_history(session_id, limit=50)
    logger.info(f"Retrieved {len(history)} messages from history for session {session_id}")

    history_info = f"You currently have {len(history)} messages from this conversation in your context." if history else "This appears to be the start of a new conversation."
    system_prompt = f"{base_system_prompt}\n\n{history_info} When asked about previous messages, refer to the actual conversation history you can see."

    chat_messages = [{"role": "system", "content": system_prompt}] + history

    response = await run_conversation(chat_messages)
    if response:
        database.add_message(session_id, "assistant", response)
