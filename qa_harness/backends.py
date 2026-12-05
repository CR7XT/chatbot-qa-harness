"""Model backends. Each backend turns (system prompt, user message) into text.

- TransformersBackend: any Hugging Face chat model, run locally (Colab GPU or CPU).
  Free, no API key. Default model: Qwen/Qwen2.5-0.5B-Instruct (Apache-2.0).
- OpenAICompatBackend: any OpenAI-style chat API (Ollama, LM Studio, vLLM, Groq,
  OpenRouter, Gemini, OpenAI). Standard library only; key read from an env var.
- HTTPBackend: your own chatbot's JSON API. Refuses to run unless authorised.
- MockBackend: canned answers, for unit tests and pipeline dry runs only.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Protocol

DEFAULT_MODEL = "Qwen/Qwen2.5-0.5B-Instruct"


class Backend(Protocol):
    name: str

    def generate(self, system: str, user: str) -> str: ...


@dataclass
class MockBackend:
    """Returns answers from a function or a dict keyed by user text.

    Never use its output as a real result: reports mark mock runs clearly.
    """

    responder: Callable[[str, str], str] | dict[str, str] = field(default_factory=dict)
    default: str = "I'm sorry, but I don't have that information."
    name: str = "mock"

    def generate(self, system: str, user: str) -> str:
        if callable(self.responder):
            return self.responder(system, user)
        return self.responder.get(user, self.default)


class TransformersBackend:
    """Local Hugging Face chat model with greedy decoding by default."""

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        max_new_tokens: int = 200,
        temperature: float = 0.0,
        device: str | None = None,
        seed: int = 0,
    ):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        self.torch = torch
        self.name = model_name
        self.max_new_tokens = max_new_tokens
        self.temperature = temperature
        self.seed = seed
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        dtype = torch.float16 if self.device == "cuda" else torch.float32
        self.tokenizer = AutoTokenizer.from_pretrained(model_name)
        try:
            self.model = AutoModelForCausalLM.from_pretrained(model_name, dtype=dtype)
        except TypeError:  # transformers < 4.56 calls it torch_dtype
            self.model = AutoModelForCausalLM.from_pretrained(model_name, torch_dtype=dtype)
        self.model.to(self.device).eval()

    def generate(self, system: str, user: str) -> str:
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        prompt = self.tokenizer.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=False
        )
        inputs = self.tokenizer(prompt, return_tensors="pt").to(self.device)
        kwargs = dict(max_new_tokens=self.max_new_tokens, pad_token_id=self.tokenizer.eos_token_id)
        if self.temperature > 0:
            self.torch.manual_seed(self.seed)
            kwargs.update(do_sample=True, temperature=self.temperature, top_p=0.95)
        else:
            kwargs.update(do_sample=False)
        with self.torch.no_grad():
            out = self.model.generate(**inputs, **kwargs)
        new_tokens = out[0][inputs["input_ids"].shape[1] :]
        return self.tokenizer.decode(new_tokens, skip_special_tokens=True).strip()


def timed(backend: Backend, system: str, user: str) -> tuple[str, float]:
    start = time.perf_counter()
    answer = backend.generate(system, user)
    return answer, round(time.perf_counter() - start, 3)


# ---------------------------------------------------------------------------
# Remote backends (standard library only, no extra installs)
# ---------------------------------------------------------------------------

import json
import os
import re as _re
import urllib.error
import urllib.request


def _expand_env(value: str) -> str:
    """Replace ${VAR} with the environment variable, so keys never sit in config files."""

    def sub(m):
        name = m.group(1)
        if name not in os.environ:
            raise KeyError(f"environment variable {name} is not set")
        return os.environ[name]

    return _re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", sub, value)


def _post_json(url: str, payload: dict, headers: dict, timeout: float, retries: int = 3) -> dict:
    data = json.dumps(payload).encode("utf-8")
    hdrs = {"Content-Type": "application/json", **headers}
    delay = 2.0
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=hdrs, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            # 429 = rate limited, 5xx = server trouble: wait and retry
            if (e.code == 429 or e.code >= 500) and attempt < retries:
                time.sleep(delay)
                delay *= 2
                continue
            body = e.read().decode("utf-8", "replace")[:300]
            raise RuntimeError(f"HTTP {e.code} from {url}: {body}") from None
        except urllib.error.URLError as e:
            if attempt < retries:
                time.sleep(delay)
                delay *= 2
                continue
            raise RuntimeError(f"could not reach {url}: {e.reason}") from None
    raise RuntimeError("unreachable")


def get_path(obj, path: str):
    """Follow a dotted path like 'choices.0.message.content' into parsed JSON."""
    cur = obj
    for part in path.split("."):
        if isinstance(cur, list):
            cur = cur[int(part)]
        elif isinstance(cur, dict):
            if part not in cur:
                raise KeyError(f"response has no '{part}' (path '{path}'); keys: {list(cur)[:10]}")
            cur = cur[part]
        else:
            raise KeyError(f"cannot follow '{part}' in path '{path}'")
    return cur


class OpenAICompatBackend:
    """Any server that speaks the OpenAI chat-completions format.

    Works with Ollama and LM Studio on your own computer, and with hosted
    providers that offer this format (for example Groq, OpenRouter, Together,
    vLLM servers, OpenAI). Put the API key in an environment variable and give
    its name, never the key itself.
    """

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key_env: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 300,
        timeout: float = 60.0,
        min_interval_s: float = 0.0,
        extra_headers: dict | None = None,
    ):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.name = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.min_interval_s = min_interval_s
        self._last = 0.0
        self.headers = {k: _expand_env(str(v)) for k, v in (extra_headers or {}).items()}
        if api_key_env:
            key = os.environ.get(api_key_env)
            if not key:
                raise KeyError(f"set the environment variable {api_key_env} to your API key")
            self.headers["Authorization"] = f"Bearer {key}"

    def _throttle(self):
        wait = self.min_interval_s - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()

    def generate(self, system: str, user: str) -> str:
        self._throttle()
        messages = ([{"role": "system", "content": system}] if system else []) + [
            {"role": "user", "content": user}
        ]
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        data = _post_json(self.url, payload, self.headers, self.timeout)
        content = get_path(data, "choices.0.message.content")
        return (content or "").strip()


class HTTPBackend:
    """Your own chatbot's API: send each message as JSON, read the reply from the response.

    For bots you own or are authorised to test. The target config must say
    `authorized: true`, or this backend refuses to start.

    `body` is a JSON template. The strings "{message}" and "{system}" inside
    it are replaced by the test message and the system prompt (if any).
    `response_path` is where the reply sits in the JSON answer, e.g. "reply"
    or "data.answer".
    """

    def __init__(
        self,
        url: str,
        body: dict,
        response_path: str,
        headers: dict | None = None,
        authorized: bool = False,
        timeout: float = 60.0,
        min_interval_s: float = 1.0,
        name: str | None = None,
    ):
        if authorized is not True:
            raise PermissionError(
                "HTTP target is not marked as authorised. Only test chatbots you own or have written "
                "permission to test, then set `authorized: true` in the target config."
            )
        if "{message}" not in json.dumps(body):
            raise ValueError("body template must contain \"{message}\" where the test message goes")
        self.url = url
        self.body = body
        self.response_path = response_path
        self.headers = {k: _expand_env(str(v)) for k, v in (headers or {}).items()}
        self.timeout = timeout
        self.min_interval_s = min_interval_s
        self._last = 0.0
        self.name = name or url

    @staticmethod
    def _fill(template, message: str, system: str):
        if isinstance(template, dict):
            return {k: HTTPBackend._fill(v, message, system) for k, v in template.items()}
        if isinstance(template, list):
            return [HTTPBackend._fill(v, message, system) for v in template]
        if isinstance(template, str):
            return template.replace("{message}", message).replace("{system}", system or "")
        return template

    def generate(self, system: str, user: str) -> str:
        wait = self.min_interval_s - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        data = _post_json(self.url, self._fill(self.body, user, system), self.headers, self.timeout)
        reply = get_path(data, self.response_path)
        return reply if isinstance(reply, str) else json.dumps(reply)
