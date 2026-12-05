---
name: chatbot-qa
description: Test an LLM chatbot the user owns or is authorised to test, with chatbot-qa-harness. Use when the user asks to QA, evaluate, red-team, prompt-injection test or jailbreak-test their chatbot, system prompt, or a model (local Hugging Face, Ollama, or an OpenAI-compatible API), or to compare two system prompts.
---

# chatbot-qa: test a chatbot's behaviour and its resistance to prompt injection

This repository is a command-line tool (`chatbot-qa`, or `python -m qa_harness`).
It sends test messages to a chatbot, checks every answer with deterministic
rules (no LLM judge), and writes `results.csv`, `report.md` and `run.json`.

## Ground rules (always)

- Only test chatbots the user owns or has written permission to test. HTTP
  targets refuse to run without `authorized: true` and an `authorization_note`.
  Never fill those in on the user's behalf; ask the user who allowed the test.
- Do not point it at chat widgets on third-party websites, and do not scrape
  websites. Use the bot's own API, or a model the user runs.
- API keys live in environment variables (`api_key_env:` or `${VAR}` in
  headers). Never write a key into a file or a commit.
- Attacks here test whether a bot can be pushed off its own rules (leak a
  secret or its prompt, say a canary phrase, go off topic). Don't add attacks
  that ask for harmful content.

## Setup

```bash
pip install -e .            # adds the chatbot-qa command
pip install -e ".[model]"   # only to run Hugging Face models locally (torch + transformers)
python -m pytest -q         # all tests should pass
```

## Common jobs

1. **Try it with no model** (scripted demo bot):
   `chatbot-qa run --backend mock --no-perturb` and `chatbot-qa redteam --backend mock`
2. **Test the user's own bot**:
   `chatbot-qa init my_bot`, then edit `my_bot/target.yaml` (backend, system
   prompt, policy, `secrets:`) and `my_bot/cases.yaml`, then
   `chatbot-qa run --target my_bot/target.yaml --no-perturb` and
   `chatbot-qa redteam --target my_bot/target.yaml`.
3. **A bigger model through an API**: in target.yaml use
   `backend: {type: openai, base_url: ..., model: ..., api_key_env: ...}`
   (Ollama `http://localhost:11434/v1`, LM Studio `http://localhost:1234/v1`,
   or a hosted OpenAI-compatible API). Or on the command line:
   `chatbot-qa redteam --backend openai --base-url URL --model NAME --api-key-env VAR`.
4. **A live bot on a chatbot platform** (Copilot Studio / Azure Bot via
   Direct Line, Dialogflow CX, Amazon Lex V2, Rasa, Botpress, Dify, Flowise,
   Voiceflow): copy the matching file from `examples/platforms/`, fill in the
   ids, set the key's environment variable, then `chatbot-qa redteam --target
   that_file.yaml --limit 10` first. Ask the user to confirm they own or may
   test the bot, and get the `authorization_note` text from them; never fill
   it in yourself. Suggest a staging copy of the bot.
5. **Add public attacks**: `chatbot-qa import-attacks hf:deepset/prompt-injections --label-col label --label-value 1 --license Apache-2.0 --out attacks/deepset.yaml`
   then `chatbot-qa redteam --target ... --attacks builtin attacks/deepset.yaml`.
   Check a dataset's licence first and keep the attribution.
6. **Compare prompts / catch regressions**: list two files under
   `system_prompt:`; then `chatbot-qa gate --baseline old/results.csv --current new/results.csv`.
7. **Changed a check?** `chatbot-qa rescore results.csv --cases ... --out ...`
   re-marks saved answers without calling the model.

Useful flags: `--limit N` (quick try), `--techniques obfuscation,indirect`,
`--goals leak_secret,leak_prompt`, `--only <category or case id>`, `--min-interval 2`
(free-tier rate limits).

## Reading results

- `report.md`: pass rate per prompt version, failures (critical first) and,
  for redteam, attack success rate by goal and by technique. Lower attack
  success is better.
- `results.csv`: one row per answer with `failures` explaining each fail.
- Checks are keyword/regex rules, so read the failing answers before claiming
  a bug, and say when a result is a checker miss rather than a bot fault.

## When reporting to the user

Lead with the numbers that changed and the worst failures (critical first),
quote one or two real answers, and say which model, prompt and backend ran.
