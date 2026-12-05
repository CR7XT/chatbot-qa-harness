"""Model backends. Each backend turns (system prompt, user message) into text.

- TransformersBackend: any Hugging Face chat model, run locally (Colab GPU or CPU).
  Free, no API key. Default model: Qwen/Qwen2.5-0.5B-Instruct (Apache-2.0).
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
