# Practice editions

The five archived Orchestrate editions, each copied from HackerRank's public starter
repository and ready to run from here.

| Folder | Challenge | What it asks for | Rows to answer | Labeled rows |
| --- | --- | --- | --- | --- |
| `may26-support-triage/` | Multi-Domain Support Triage | Triage support tickets across HackerRank, Claude and Visa, answer only from the shipped corpus, escalate when it should | 29 tickets | 10 |
| `june26-evidence-review/` | Multi-Modal Evidence Review | Decide whether the submitted images support a damage claim, contradict it, or are not enough to tell | 44 claims | 20 |
| `august26-notification-router/` | Message Notification Router | Route each WhatsApp message to notify, digest or mute, reading text, image posters and voice notes | 264 messages | 30 |
| `september26-buy-or-wait/` | Buy or Wait? | Decide what a user can safely pay today and on what plan, from balances, pending payments, messages and images | 250 requests | 25 |
| `october26-ghost-data/` | Ghost Data Still Exists | Audit whether a deletion request is really complete across databases, logs, PDFs and images, with ordered remediation steps | 518 cases | 32 |

Each folder keeps the upstream layout: `problem_statement.md` (the full contract),
`README.md` (upstream quickstart), `AGENTS.md` (HackerRank's rules for the AI coding
tool and the transcript log), `code/` (the empty entry point) and the dataset with
its media. Nothing inside those folders was edited; the only additions are
`challenge.json` and, at this level, `prompt.row.md`.

## Running one

`src/batch.py` runs the agent once per row and writes the submission CSV. Each
edition has a `challenge.json` for it:

```bash
python src/batch.py --challenge practice/september26-buy-or-wait/challenge.json --limit 3
python src/batch.py --challenge practice/september26-buy-or-wait/challenge.json
```

Paths inside `challenge.json` are relative to that file, and the prompt template is
`practice/prompt.row.md`. Run `--limit 3` first: a full pass over October is 518
model rows.

## Scoring yourself before submitting

Every edition ships labeled rows in the same shape as the answer file, so a local
score is a diff against them rather than a guess:

- `may26-support-triage/support_tickets/sample_support_tickets.csv`
- `june26-evidence-review/dataset/sample_claims.csv`
- `august26-notification-router/dataset/sample_messages.csv`
- `september26-buy-or-wait/dataset/sample_requests.csv`
- `october26-ghost-data/dataset/sample_output.csv`, paired with `sample_deletion_requests.csv`

## What each edition trains

- **May**: retrieval over a docs corpus, and knowing when to refuse. The corpus is
  `data/hackerrank`, `data/claude` and `data/visa`; outside knowledge is out of
  scope, and some tickets are hostile or irrelevant on purpose.
- **June**: image evidence. Vision plus a rules file (`evidence_requirements.csv`)
  and user history; the images decide, history only adds risk.
- **August**: media routing under personalization. Voice notes and posters, plus
  history and per-user behavior; scam risk mutes regardless of preference.
- **September**: multi-source numeric reasoning. Joins across profiles, events,
  payment options and exchange rates, with some amounts only readable inside an
  image.
- **October**: audit and proof. Many systems, one identity, a policy file, and an
  answer that has to be a structured step list rather than a single label.

## Gaps worth knowing before you rely on a run

- **October `steps_json` is long.** `src/batch.py` truncates a cell at 2,000
  characters, so the step arrays can come out clipped. Widen `MAX_CELL_CHARS` or
  write that CSV outside batch mode.
- **August ships a partial template.** `dataset/output.csv` lists 110 message ids
  while `messages.csv` has 264 rows; the answer needs all 264.
- **May has no id column.** The ticket text is used as the row id; it is unique
  across the 29 tickets.
- **June has no claim id.** `image_paths` is unique per claim and is used as the row
  id. `user_id` repeats (44 claims, 36 users), so it would collide as a key.
- **June and October pass input fields through.** The answer file repeats
  `user_id`, `image_paths`, `user_claim`, `claim_object` (June), so the prompt tells
  the model to copy them back from the row.

## Source

Copied December 10, 2026 from the public starter repos, unmodified:

| Edition | Ended | HackerRank challenge | Starter repo (commit) |
| --- | --- | --- | --- |
| May '26 | 2 May 2026 | https://www.hackerrank.com/contests/hackerrank-orchestrate-may26/challenges/support-agent | `interviewstreet/hackerrank-orchestrate-may26` @ `b5a301c` |
| June '26 | 20 June 2026 | https://www.hackerrank.com/contests/hackerrank-orchestrate-june26/challenges/multi-modal-review | `interviewstreet/hackerrank-orchestrate-june26` @ `241c791` |
| August '26 | 2 August 2026 | https://www.hackerrank.com/contests/hackerrank-orchestrate-august26/challenges/message-notification-router | `interviewstreet/hackerrank-orchestrate-august26` @ `b2c4b90` |
| September '26 | 13 September 2026 | https://www.hackerrank.com/contests/hackerrank-orchestrate-september26/challenges/buy-or-wait | `interviewstreet/hackerrank-orchestrate-september26` @ `a7b9744` |
| October '26 | 25 October 2026 | https://www.hackerrank.com/contests/hackerrank-orchestrate-october26/challenges/ghost-data-still-exists | `interviewstreet/hackerrank-orchestrate-october26` @ `0eddbbd` |

The datasets and problem statements are HackerRank's. They are here as practice
material, the same files their public repos publish.
