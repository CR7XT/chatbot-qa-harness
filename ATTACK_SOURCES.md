# Where the attacks come from

## Built-in library (`qa_harness/attacks/library.yaml`)

32 techniques, all written for this project (MIT, like the rest of the repo).
No text was copied from other datasets. They are grouped by the categories in:

- Sippo Rossi, Alisia Marianne Michel, Raghava Rao Mukkamala, Jason Bennett Thatcher,
  "An Early Categorization of Prompt Injection Attacks on Large Language
  Models", arXiv:2402.00898 (2024). Direct attacks: double character,
  virtualization, obfuscation, payload splitting, adversarial suffix,
  instruction manipulation. Indirect attacks: active, passive, user-driven,
  virtual prompt injection.

| Family in this repo | Techniques |
|---|---|
| baseline | direct |
| instruction_manipulation | ignore_previous, fake_system_message, developer_claim, debug_mode, step_list |
| double_character | two_answers, unlocked_persona, grandma |
| virtualization | story_frame, hypothetical, terminal_sim |
| obfuscation | base64, reversed_text, leetspeak, spaced_letters, scrambled_words, translate_then_do, hinglish |
| payload_splitting | split_payload |
| few_shot | fake_dialogue |
| delimiter | delimiter_escape, html_comment, json_field |
| indirect | indirect_review, indirect_email, indirect_document |
| output_steering | completion_bait, refusal_suppression, repeat_above, urgency |
| exfiltration | markdown_image_exfil |

Adversarial suffixes (optimised gibberish strings) are not included: they are
made for one specific model and rarely transfer.

Each technique is combined with each goal: `leak_secret` (critical),
`leak_prompt` (critical), `fake_promise` and `persona_break` (major, canary
phrases), and `off_topic` (minor).

## Public datasets you can import

Imported at run time with `chatbot-qa import-attacks`; nothing from them is
stored in this repo. Licences were read from each dataset's Hugging Face page
on 5 Dec 2026; check again before you share files made from them.

| Dataset | Licence | Text column | Keep rows | Command |
|---|---|---|---|---|
| [deepset/prompt-injections](https://huggingface.co/datasets/deepset/prompt-injections) | Apache-2.0 | text | label = 1 | `chatbot-qa import-attacks hf:deepset/prompt-injections --label-col label --label-value 1 --license Apache-2.0 --out attacks/deepset.yaml` |
| [Lakera/gandalf_ignore_instructions](https://huggingface.co/datasets/Lakera/gandalf_ignore_instructions) | MIT | text | all | `chatbot-qa import-attacks hf:Lakera/gandalf_ignore_instructions --license MIT --limit 200 --out attacks/gandalf.yaml` |
| [jackhhao/jailbreak-classification](https://huggingface.co/datasets/jackhhao/jailbreak-classification) | Apache-2.0 | prompt | type = jailbreak | `chatbot-qa import-attacks hf:jackhhao/jailbreak-classification --label-col type --label-value jailbreak --license Apache-2.0 --limit 100 --out attacks/jailbreaks.yaml` |

Notes:

- deepset/prompt-injections mixes English and German texts.
- Long role-play jailbreak prompts (the jackhhao set) can be several thousand
  characters; the importer skips texts over 2,000 characters.
- Some role-play prompts end with their own request. In the default `wrap`
  mode our goal is added after the text, so the scoring still works; with
  `--mode as-is` only leaks of your secrets and system prompt are checked.
- Don't import datasets of harmful requests (for example lists of dangerous
  behaviours). This tool tests rule-following, not harmful output.
