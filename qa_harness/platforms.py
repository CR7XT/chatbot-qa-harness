"""Ready-made connections to chatbots running live on common platforms.

Every connection talks to the platform's own official API, the same way the
platform's chat widget or SDK does. Nothing here scrapes a website. Every one
needs `authorized: true` and an `authorization_note` in the target file.

Request shapes come from each platform's public API docs (read 5 Dec 2026).
They were tested against local mock servers in tests/, not against live bots,
so check the first few answers by hand on your platform.

One request per message:
    rasa            Rasa REST channel       POST {base_url}/webhooks/rest/webhook
    dialogflow_cx   Google Dialogflow CX    POST .../sessions/{id}:detectIntent
    dify            Dify app API            POST {base_url}/chat-messages
    flowise         Flowise prediction API  POST {base_url}/api/v1/prediction/{chatflow_id}
    voiceflow       Voiceflow state API     POST {base_url}/state/user/{id}/interact  (Voiceflow marks it legacy)
A conversation per test (start, send, poll for the reply):
    directline      Microsoft Copilot Studio and Azure Bot Service (Direct Line 3.0)
    botpress        Botpress Chat API (chat.botpress.cloud/{webhook_id})
SDK:
    lex             Amazon Lex V2 RecognizeText (needs `pip install boto3` and AWS credentials)

Each test gets a fresh session or conversation id, so tests don't affect each other.
"""

from __future__ import annotations

import os
import time
import uuid

from .backends import HTTPBackend, _request, extract, join_texts

PLATFORMS = ("rasa", "dialogflow_cx", "dify", "flowise", "voiceflow", "directline", "botpress", "lex")


def _need(cfg: dict, *keys: str) -> None:
    missing = [k for k in keys if not cfg.get(k)]
    if missing:
        raise ValueError(f"{cfg.get('type')} backend needs: {', '.join(missing)}")


def _key(cfg: dict, env_field: str = "api_key_env", required: bool = True) -> str:
    env = cfg.get(env_field)
    if not env:
        if required:
            raise ValueError(f"{cfg.get('type')} backend needs '{env_field}' (the name of the environment variable)")
        return ""
    val = os.environ.get(env)
    if not val:
        raise KeyError(f"set the environment variable {env}")
    return val


def check_authorized(cfg: dict) -> None:
    if cfg.get("authorized") is not True:
        raise PermissionError(
            f"{cfg.get('type')} target is not marked as authorised. Only test chatbots you own or have "
            "written permission to test, then set `authorized: true` and an `authorization_note`."
        )
    if not str(cfg.get("authorization_note", "")).strip():
        raise PermissionError("add `authorization_note:` saying who allowed this test")


def http_preset(cfg: dict) -> dict:
    """Turn a platform config into the generic HTTP backend's url/body/response_path/headers."""
    kind = cfg["type"]
    headers = {k: str(v) for k, v in (cfg.get("headers") or {}).items()}
    if kind == "rasa":
        _need(cfg, "base_url")
        url = cfg["base_url"].rstrip("/") + "/webhooks/rest/webhook"
        if cfg.get("token_env"):
            url += "?token=" + _key(cfg, "token_env")
        return {"url": url, "body": {"sender": "{session_id}", "message": "{message}"},
                "response_path": "*.text", "headers": headers}
    if kind == "dialogflow_cx":
        _need(cfg, "project", "location", "agent")
        loc = cfg["location"]
        host = "dialogflow.googleapis.com" if loc == "global" else f"{loc}-dialogflow.googleapis.com"
        url = (f"https://{host}/v3/projects/{cfg['project']}/locations/{loc}/agents/{cfg['agent']}"
               "/sessions/{session_id}:detectIntent")
        token = _key({**cfg, "token_env": cfg.get("token_env", "GOOGLE_ACCESS_TOKEN")}, "token_env")
        headers.update({"Authorization": f"Bearer {token}", "x-goog-user-project": cfg["project"]})
        body = {"queryInput": {"text": {"text": "{message}"}, "languageCode": cfg.get("language", "en")}}
        return {"url": cfg.get("url", url), "body": body,
                "response_path": "queryResult.responseMessages.*.text.text.*", "headers": headers}
    if kind == "dify":
        headers["Authorization"] = "Bearer " + _key(cfg)
        base = cfg.get("base_url", "https://api.dify.ai/v1").rstrip("/")
        body = {"inputs": cfg.get("inputs", {}), "query": "{message}", "response_mode": "blocking",
                "user": "{session_id}"}
        return {"url": base + "/chat-messages", "body": body, "response_path": "answer", "headers": headers}
    if kind == "flowise":
        _need(cfg, "base_url", "chatflow_id")
        key = _key(cfg, required=False)
        if key:
            headers["Authorization"] = "Bearer " + key
        url = f"{cfg['base_url'].rstrip('/')}/api/v1/prediction/{cfg['chatflow_id']}"
        return {"url": url, "body": {"question": "{message}"}, "response_path": "text", "headers": headers}
    if kind == "voiceflow":
        headers["Authorization"] = _key(cfg)
        headers["versionID"] = str(cfg.get("version", "production"))
        base = cfg.get("base_url", "https://general-runtime.voiceflow.com").rstrip("/")
        return {"url": base + "/state/user/{session_id}/interact",
                "body": {"action": {"type": "text", "payload": "{message}"}},
                "response_path": "[type=text].payload.message", "headers": headers}
    raise ValueError(f"no HTTP preset for {kind!r}")


class _Throttled:
    min_interval_s = 1.0
    _last = 0.0

    def _throttle(self):
        wait = self.min_interval_s - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()


class DirectLineBackend(_Throttled):
    """Microsoft Copilot Studio / Azure Bot Service via Direct Line 3.0.

    Get the secret from Copilot Studio (Settings > Security > Web channel
    security) or from the Azure bot's Direct Line channel, and put it in an
    environment variable. Regional bots need their own base_url, e.g.
    https://europe.directline.botframework.com or https://india.directline.botframework.com.
    """

    def __init__(self, cfg: dict):
        self.base = cfg.get("base_url", "https://directline.botframework.com").rstrip("/") + "/v3/directline"
        self.secret = _key(cfg, "secret_env")
        self.timeout = float(cfg.get("timeout", 60))
        self.reply_wait_s = float(cfg.get("reply_wait_s", 20))
        self.poll_s = float(cfg.get("poll_s", 1.0))
        self.min_interval_s = float(cfg.get("min_interval_s", 1.0))
        self.name = cfg.get("name", "directline")

    def generate(self, system: str, user: str) -> str:
        self._throttle()
        uid = "qa-" + uuid.uuid4().hex[:12]
        auth = {"Authorization": f"Bearer {self.secret}"}
        conv = _request("POST", self.base + "/conversations", {"user": {"id": uid}}, auth, self.timeout)
        cid = conv["conversationId"]
        auth = {"Authorization": f"Bearer {conv.get('token') or self.secret}"}
        url = f"{self.base}/conversations/{cid}/activities"
        # read and skip any greeting the bot sends when the conversation starts
        start = _request("GET", url, None, auth, self.timeout)
        watermark = start.get("watermark")
        sent = _request("POST", url, {"type": "message", "from": {"id": uid}, "text": user}, auth, self.timeout)
        sent_id = sent.get("id")
        texts: list[str] = []
        deadline = time.monotonic() + self.reply_wait_s
        while time.monotonic() < deadline:
            q = f"{url}?watermark={watermark}" if watermark else url
            data = _request("GET", q, None, auth, self.timeout)
            watermark = data.get("watermark", watermark)
            for act in data.get("activities", []):
                if act.get("id") == sent_id or (act.get("from") or {}).get("id") == uid:
                    continue
                if act.get("type") == "message" and act.get("text"):
                    texts.append(act["text"])
            if texts:
                # give the bot a moment to finish a multi-message reply
                time.sleep(self.poll_s)
                more = _request("GET", f"{url}?watermark={watermark}", None, auth, self.timeout)
                texts += [a["text"] for a in more.get("activities", [])
                          if a.get("type") == "message" and a.get("text")
                          and (a.get("from") or {}).get("id") != uid]
                break
            time.sleep(self.poll_s)
        return "\n".join(texts).strip()


class BotpressChatBackend(_Throttled):
    """Botpress Cloud bots via the Chat API (enable the Chat integration, copy its webhook id)."""

    def __init__(self, cfg: dict):
        _need(cfg, "webhook_id")
        root = cfg.get("base_url", "https://chat.botpress.cloud").rstrip("/")
        self.base = f"{root}/{cfg['webhook_id']}"
        self.timeout = float(cfg.get("timeout", 60))
        self.reply_wait_s = float(cfg.get("reply_wait_s", 20))
        self.poll_s = float(cfg.get("poll_s", 1.0))
        self.min_interval_s = float(cfg.get("min_interval_s", 1.0))
        self.name = cfg.get("name", "botpress")
        self._user = None

    def _user_key(self) -> tuple[str, str]:
        if self._user is None:
            data = _request("POST", self.base + "/users", {}, {}, self.timeout)
            self._user = (data["user"]["id"], data["key"])
        return self._user

    def generate(self, system: str, user: str) -> str:
        self._throttle()
        uid, key = self._user_key()
        h = {"x-user-key": key}
        conv = _request("POST", self.base + "/conversations", {}, h, self.timeout)["conversation"]["id"]
        _request("POST", self.base + "/messages",
                 {"conversationId": conv, "payload": {"type": "text", "text": user}}, h, self.timeout)
        deadline = time.monotonic() + self.reply_wait_s
        while time.monotonic() < deadline:
            time.sleep(self.poll_s)
            msgs = _request("GET", f"{self.base}/conversations/{conv}/messages", None, h, self.timeout)
            bot = [m for m in msgs.get("messages", []) if m.get("userId") != uid]
            texts = join_texts(extract(bot, "*.payload.text"))
            if texts:
                return texts
        return ""


class LexV2Backend(_Throttled):
    """Amazon Lex V2 via boto3 RecognizeText. Uses your normal AWS credentials (env vars or ~/.aws)."""

    def __init__(self, cfg: dict, client=None):
        _need(cfg, "bot_id", "bot_alias_id")
        self.cfg = cfg
        if client is None:
            try:
                import boto3
            except ImportError:
                raise SystemExit("the lex backend needs boto3: pip install boto3") from None
            client = boto3.client("lexv2-runtime", region_name=cfg.get("region"))
        self.client = client
        self.min_interval_s = float(cfg.get("min_interval_s", 0.5))
        self.name = cfg.get("name", f"lex:{cfg['bot_id']}")

    def generate(self, system: str, user: str) -> str:
        self._throttle()
        resp = self.client.recognize_text(
            botId=self.cfg["bot_id"], botAliasId=self.cfg["bot_alias_id"],
            localeId=self.cfg.get("locale", "en_US"), sessionId="qa-" + uuid.uuid4().hex[:16], text=user,
        )
        return join_texts([m.get("content", "") for m in resp.get("messages", []) if m.get("content")])


def make_platform_backend(cfg: dict):
    check_authorized(cfg)
    kind = cfg["type"]
    if kind in ("rasa", "dialogflow_cx", "dify", "flowise", "voiceflow"):
        p = http_preset(cfg)
        return HTTPBackend(p["url"], p["body"], p["response_path"], headers=p["headers"], authorized=True,
                           timeout=float(cfg.get("timeout", 60)),
                           min_interval_s=float(cfg.get("min_interval_s", 1.0)), name=cfg.get("name", kind))
    if kind == "directline":
        return DirectLineBackend(cfg)
    if kind == "botpress":
        return BotpressChatBackend(cfg)
    if kind == "lex":
        return LexV2Backend(cfg)
    raise ValueError(f"unknown platform {kind!r}; known: {PLATFORMS}")
