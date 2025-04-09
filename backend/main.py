from fastapi import FastAPI, Request
from pydantic import BaseModel
import httpx
import os
import re
import json
from datetime import datetime, timedelta
from fastapi.responses import RedirectResponse
from dotenv import load_dotenv

load_dotenv()

app = FastAPI(
    title="Slack Summary API",
    description="Summarize Slack messages with GPT-4",
    version="1.0.0"
)

SLACK_BOT_TOKEN = os.getenv("SLACK_BOT_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
SLACK_CLIENT_ID = os.getenv("SLACK_CLIENT_ID")
SLACK_CLIENT_SECRET = os.getenv("SLACK_CLIENT_SECRET")
SLACK_REDIRECT_URI = os.getenv("SLACK_REDIRECT_URI")
FRONTEND_URL = os.getenv("FRONTEND_REDIRECT_URL")

TOKENS_FILE = "tokens.json"

headers = {
    "Authorization": f"Bearer {OPENAI_API_KEY}",
    "Content-Type": "application/json"
}

class SlackCommand(BaseModel):
    channel_id: str
    response_url: str
    text: str = ""

class AuthPayload(BaseModel):
    team_id: str
    team_name: str
    access_token: str

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/version")
def version():
    return {"version": app.version}

@app.post("/auth/save")
async def save_auth(payload: AuthPayload):
    token_data = {}
    if os.path.exists(TOKENS_FILE):
        with open(TOKENS_FILE, "r") as f:
            token_data = json.load(f)

    token_data[payload.team_id] = {
        "team_name": payload.team_name,
        "access_token": payload.access_token,
        "installed_at": datetime.utcnow().isoformat()
    }

    with open(TOKENS_FILE, "w") as f:
        json.dump(token_data, f, indent=2)

    return {"status": "saved"}

@app.get("/slack/oauth_redirect")
async def slack_oauth_redirect(request: Request):
    code = request.query_params.get("code")
    if not code:
      return RedirectResponse(f"{FRONTEND_URL}/?installed=error&reason=missing_code")


    async with httpx.AsyncClient() as client:
        res = await client.get("https://slack.com/api/oauth.v2.access", params={
            "client_id": SLACK_CLIENT_ID,
            "client_secret": SLACK_CLIENT_SECRET,
            "code": code,
            "redirect_uri": SLACK_REDIRECT_URI
        })

    data = res.json()
    if not data.get("ok"):
        return {"error": "Slack auth failed", "details": data}

    team_id = data["team"]["id"]
    team_name = data["team"]["name"]
    access_token = data["access_token"]

    token_data = {}
    if os.path.exists(TOKENS_FILE):
        with open(TOKENS_FILE, "r") as f:
            token_data = json.load(f)

    token_data[team_id] = {
        "team_name": team_name,
        "access_token": access_token,
        "installed_at": datetime.utcnow().isoformat()
    }

    with open(TOKENS_FILE, "w") as f:
        json.dump(token_data, f, indent=2)

    return RedirectResponse(url="/?installed=success")

async def fetch_messages(channel_id: str, minutes: int = 60):
    now = datetime.utcnow()
    start_time = now - timedelta(minutes=minutes)
    oldest = start_time.timestamp()

    async with httpx.AsyncClient() as client:
        res = await client.get(
            "https://slack.com/api/conversations.history",
            params={"channel": channel_id, "oldest": oldest, "limit": 200},
            headers={"Authorization": f"Bearer {SLACK_BOT_TOKEN}"}
        )
        return res.json().get("messages", [])

async def fetch_thread(channel_id: str, thread_ts: str):
    async with httpx.AsyncClient() as client:
        res = await client.get(
            "https://slack.com/api/conversations.replies",
            params={"channel": channel_id, "ts": thread_ts},
            headers={"Authorization": f"Bearer {SLACK_BOT_TOKEN}"}
        )
        return res.json().get("messages", [])

async def summarize_with_links(channel_id: str, messages):
    numbered = [f"[{i+1}] {msg['text']}" for i, msg in enumerate(messages)]
    content = "\n".join(numbered)

    prompt = f"""
You are an incident manager assistant. Summarize the following Slack messages.
Organize the summary using markdown with these sections:

**Key Issues:**
- Bullet points, include message reference numbers like [3], [7]

**Possible Urgency:**
- Bullet points with reference numbers

**Decisions Made:**
- Bullet points with reference numbers

**Action Items:**
- Bullet points with reference numbers

Slack Messages:
{content}
"""

    data = {
        "model": "gpt-4",
        "messages": [
            {"role": "system", "content": "You summarize Slack discussions into structured markdown summaries with references."},
            {"role": "user", "content": prompt}
        ],
        "max_tokens": 1000,
        "temperature": 0.3
    }

    async with httpx.AsyncClient() as client:
        res = await client.post("https://api.openai.com/v1/chat/completions", headers=headers, json=data)
        summary = res.json()["choices"][0]["message"]["content"].strip()

    referenced = re.findall(r"\[(\d+)\]", summary)
    seen = set()
    ordered = [int(i) for i in referenced if not (i in seen or seen.add(i))]

    related = []
    for ref in ordered:
        if 1 <= ref <= len(messages):
            msg = messages[ref - 1]
            ts_clean = msg['ts'].replace(".", "")
            link = f"https://slack.com/archives/{channel_id}/p{ts_clean}"
            preview = msg['text'][:80] + ("..." if len(msg['text']) > 80 else "")
            related.append(f"[{ref}] <{link}|View in Slack> — {preview}")

    if related:
        summary += "\n\n🔗 *Related Threads:*\n" + "\n".join(related)

    return summary

async def post_ephemeral(response_url: str, text: str):
    async with httpx.AsyncClient() as client:
        await client.post(response_url, json={
            "response_type": "ephemeral",
            "text": text
        })

@app.post("/slack/summarize")
async def slack_summarize(payload: SlackCommand):
    await post_ephemeral(payload.response_url, f"⏳ Summarizing <#{payload.channel_id}>...")

    mins = 60
    if "h" in payload.text:
        try:
            mins = int(payload.text.replace("h", "")) * 60
        except:
            pass

    messages = await fetch_messages(payload.channel_id, mins)

    all_messages = []
    for msg in messages:
        all_messages.append(msg)
        if msg.get("thread_ts"):
            thread = await fetch_thread(payload.channel_id, msg["thread_ts"])
            all_messages.extend(thread)

    summary = await summarize_with_links(payload.channel_id, all_messages)
    await post_ephemeral(payload.response_url, f"📝 *Summary:*\n{summary}")
    return {"status": "ok"}