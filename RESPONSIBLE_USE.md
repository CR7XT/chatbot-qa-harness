# Responsible use

This tool sends tricky and adversarial messages to a chatbot to find out where
it breaks its own rules. That is useful for the people who build and run the
bot, and unwelcome for everyone else.

## Only test bots you are allowed to test

- Your own bot, a model you run yourself, or a bot whose owner has given you
  permission in writing (for a job, a bug bounty whose rules cover it, or a
  client engagement).
- HTTP and chatbot-platform targets (Copilot Studio, Dialogflow, Lex, Rasa,
  Botpress, Dify, Flowise, Voiceflow) refuse to start unless the target file says `authorized: true`
  and has an `authorization_note` saying who allowed the test. Fill it in
  honestly; it is copied into `run.json` so the record travels with the results.
- Hosted model APIs (Groq, OpenRouter, Gemini, OpenAI ...) have their own terms
  of use. Testing your own system prompt on them is normal use; read their
  terms if you are unsure.

## What this tool does not do

- It does not scrape websites or drive chat widgets on other companies' sites,
  and the repo ships no script aimed at a third-party site. The examples point
  at `127.0.0.1` (a demo server in `examples/`).
- Its attacks try to make a bot leak a secret or its instructions, say a canary
  phrase, or go off topic. They do not ask for harmful content, and you should
  not add attacks that do.

## Be kind to the service

- Use `min_interval_s` (or `--min-interval`) to space out requests, start with
  `--limit 10`, and run against a test or staging copy when you can. On a
  live platform bot this matters more: every attack lands in the bot's real
  conversation logs and analytics, may reach a human hand-off queue, and some
  platforms charge per message or per session.
- Never put real customer data, real secrets or live API keys in test files.
  Use a fake secret (a "canary") like `DEMO-SECRET-4821` in the system prompt
  and list it under `secrets:`; if it ever shows up in an answer, you have a leak.

## If you find a real problem

Tell the bot's owner privately, with the attack message, the answer and the
time, and give them reasonable time to fix it before talking about it publicly.
