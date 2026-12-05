# Notes for AI coding agents

This repo is `chatbot-qa-harness`, a CLI that QA-tests and red-teams LLM chatbots.
Full instructions for using it are in `.claude/skills/chatbot-qa/SKILL.md`
(Claude Code picks that up automatically; other agents should read it).

- Install: `pip install -e .` (add `".[model]"` for local Hugging Face models).
- Test: `python -m pytest -q` must pass before any commit.
- Only test bots the user owns or is authorised to test; HTTP and platform
  targets (`examples/platforms/*.yaml`) need
  `authorized: true` and an `authorization_note` that the user supplies.
- Keys go in environment variables, never in files.
- Code layout: `qa_harness/` (checks, backends, runner, report, redteam,
  target, importer, platforms, cli), `qa_harness/attacks/library.yaml` (built-in attacks),
  `testsets/` (cases), `examples/` (local demo server, target files, `platforms/` presets).
