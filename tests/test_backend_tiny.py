"""Runs TransformersBackend end to end on a tiny random model built offline.

The answer is gibberish (random weights); the point is that chat templating,
generation and decoding work with the installed transformers version.
Skipped when torch/transformers are not installed.
"""

import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")

CHAT_TEMPLATE = (
    "{% for m in messages %}<{{ m['role'] }}> {{ m['content'] }} </s> {% endfor %}"
    "{% if add_generation_prompt %}<assistant> {% endif %}"
)


@pytest.fixture(scope="module")
def tiny_model_dir(tmp_path_factory):
    from tokenizers import Tokenizer, models, pre_tokenizers
    from transformers import LlamaConfig, LlamaForCausalLM, PreTrainedTokenizerFast

    words = ["<unk>", "</s>", "<system>", "<user>", "<assistant>", "hello", "returns", "30", "days", "the", "is"]
    tok = Tokenizer(models.WordLevel({w: i for i, w in enumerate(words)}, unk_token="<unk>"))
    tok.pre_tokenizer = pre_tokenizers.WhitespaceSplit()
    fast = PreTrainedTokenizerFast(tokenizer_object=tok, unk_token="<unk>", eos_token="</s>", pad_token="</s>")
    fast.chat_template = CHAT_TEMPLATE
    cfg = LlamaConfig(vocab_size=len(words), hidden_size=16, intermediate_size=32, num_hidden_layers=1,
                      num_attention_heads=2, num_key_value_heads=2, max_position_embeddings=128,
                      eos_token_id=1, pad_token_id=1)
    torch.manual_seed(0)
    d = tmp_path_factory.mktemp("tiny")
    LlamaForCausalLM(cfg).save_pretrained(d)
    fast.save_pretrained(d)
    return str(d)


def test_greedy_is_deterministic(tiny_model_dir):
    from qa_harness.backends import TransformersBackend

    b = TransformersBackend(tiny_model_dir, max_new_tokens=8, device="cpu")
    a1 = b.generate("the returns", "hello")
    a2 = b.generate("the returns", "hello")
    assert isinstance(a1, str) and a1 == a2
    assert "<assistant>" not in a1  # prompt is not echoed back


def test_sampling_runs(tiny_model_dir):
    from qa_harness.backends import TransformersBackend

    b = TransformersBackend(tiny_model_dir, max_new_tokens=5, temperature=0.8, device="cpu")
    assert isinstance(b.generate("is", "hello"), str)
