"""Chat UI and agent in one pod.

Alice signs in through Amazon Cognito Managed Login (Chainlit's aws-cognito
OAuth provider). Each chat gets a Strands agent whose MCP client sends only
the delegated token from token_exchange.py, never Alice's own token.
"""

import os

import chainlit as cl
from mcp.client.streamable_http import streamablehttp_client
from strands import Agent
from strands.models import BedrockModel
from strands.tools.mcp import MCPClient

import token_exchange

MCP_URL = os.environ.get("MCP_URL", "http://agentgateway.agentgateway-system.svc.cluster.local/mcp")
MODEL_ID = os.environ.get("MODEL_ID", "us.anthropic.claude-haiku-4-5-20251001-v1:0")
SYSTEM_PROMPT = ("You are an order support assistant. Use the tools to look up orders and "
                 "start returns. If a tool is not available, say so plainly.")


@cl.oauth_callback
def oauth_callback(provider_id, token, raw_user_data, default_user, id_token=None):
    # `token` is the user's Cognito access token. Keep it only to exchange it.
    default_user.metadata["access_token"] = token
    return default_user


def _root_cause(exc: BaseException) -> BaseException:
    while True:
        if getattr(exc, "exceptions", None):
            exc = exc.exceptions[0]
        elif exc.__cause__:
            exc = exc.__cause__
        else:
            return exc


@cl.on_chat_start
async def start():
    user_token = cl.user_session.get("user").metadata["access_token"]
    auth = token_exchange.DelegatedTokenAuth(user_token)
    client = MCPClient(lambda: streamablehttp_client(MCP_URL, auth=auth))
    try:
        client.__enter__()
        tools = client.list_tools_sync()
    except Exception as exc:  # shown in the chat so a refusal is visible
        cause = _root_cause(exc)
        await cl.Message(f"The MCP tools are not available to this agent: {cause}").send()
        cl.user_session.set("agent", None)
        return
    cl.user_session.set("mcp_client", client)
    cl.user_session.set("agent", Agent(model=BedrockModel(model_id=MODEL_ID),
                                       system_prompt=SYSTEM_PROMPT, tools=tools))
    names = ", ".join(t.tool_name for t in tools)
    await cl.Message(f"Signed in. Tools available through agentgateway: {names}").send()


@cl.on_message
async def on_message(message: cl.Message):
    agent = cl.user_session.get("agent")
    if agent is None:
        await cl.Message("No tools are available, so I cannot answer order questions.").send()
        return
    result = await cl.make_async(agent)(message.content)
    await cl.Message(str(result)).send()


@cl.on_chat_end
def end():
    client = cl.user_session.get("mcp_client")
    if client:
        client.__exit__(None, None, None)
