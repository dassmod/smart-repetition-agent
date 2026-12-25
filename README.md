# Smart Repetition Agent

This LangGraph tutor reads your Obsidian course notes, asks one question about the due lesson, grades your answer with Claude, and schedules reviews with FSRS. The terminal demo saves no review state and submits no proof. The Telegram bot does both, and it submits each proof to the `ProofOfKnowledge` contract on Ethereum Sepolia (testnet).

## Status

Parked since August 2026. What is true of the code today:

- **Runs today, checked automatically:** 70 Python tests on every push to `main` and on every pull request, with no network and no keys, and 38 Foundry tests whenever the contract changes. [Tests](#tests) says what they cover and what they do not.
- **Runs with your own keys, so no automatic check covers it:** the terminal demo (Claude API), the Telegram bot, and proof submission to Sepolia. I last ran these by hand in the summer of 2026, with the package versions that `requirements.txt` now pins. The fresh-clone run of 25 December 2026 had no working key. In that run the install, the embedding model download and the search index worked. The demo then stopped at its first call to the Claude API, which is what [Try it without your own vault](#try-it-without-your-own-vault) says happens without a key or with a wrong one. No question was generated in that run.
- **Not measured:** the answer grader (`agent/src/ai/answer_assessor.py`, model `claude-sonnet-5`) has no agreement number against a human yet. The search by meaning has no hit rate with the real embedding model yet.
- **Parked, started and not wired in:** one card per retrieval prompt, in `agent/src/course_parser/lesson_cards.py`. Its tests pass. The scheduler still keeps two cards per lesson.
- **Not built:** the local page that `STRATA.md` describes. That file is a spec, and no code for it exists yet.

## Evidence you can check

Each line gives a number, the command or the file behind it, and its limit.

- **70 Python tests pass:** `python -m pytest`, with no network and no keys. Stand-ins replace the model, the embedding model and the chain.
- **38 Foundry tests pass, 3 of them fuzz tests:** `cd contracts && forge test`. They run on a local test chain, not on Sepolia.
- **57 of 61 planted breaks fail a test:** `python tests/mutations.py` breaks the Python code on purpose in 61 places, one at a time. The other 4 breaks are known gaps in code that no test reaches, and [Tests](#tests) names those parts.
- **One EIP-712 encoding, held from both sides:** `tests/test_proof_signing.py` checks the Python signer, and `contracts/test/Eip712Interop.t.sol` checks the contract. A change of the `ReviewProof` type string on either side fails a test.
- **CI:** workflow `tests` runs the Python tests on each push to `main` and on each pull request. Workflow `contracts` runs the Foundry tests when `contracts/` changes. Its last run was on 25 December 2026 (success, 38 tests).
- **Search by meaning with local embeddings:** `python agent/graph/vault_search.py` needs no API key. The tutor dialogue does not call the search yet, and no test measures it with the real embedding model.
- **Fresh clone, 25 December 2026:** the install, the embedding model download and the search index worked. The run had no working key, so the demo stopped at its first call to the Claude API.

## What it does

```
Your notes → the lesson that is due is loaded by its name → Claude asks one question
    → you answer, or say you don't know → if fuzzy, try again easier; if unsure, get taught
    → the whole dialogue becomes one FSRS rating → the bot submits a signed proof to Ethereum Sepolia
```

**The problem:** Most flashcard apps make you write your own cards and ask for surface facts. They mark a weak answer as wrong and move on. They keep no record of a review that another person can check.

**The solution:** This agent reads your notes and loads the lesson that is due. It asks one question at the level that the card's FSRS stability sets. The model grades your answer with a score from 1 to 4, and the code chooses the next step from that score. A score of 3 or 4 ends the dialogue. A lower score asks again one level easier on the same lesson. "I don't know" opens a teaching conversation that ends when you say you are ready. It also runs as a Telegram bot. The bot pauses the dialogue between your messages, for as long as the bot process runs. The bot records a signed proof of each review on Ethereum Sepolia. Search by meaning is built too, and you can run it with `python agent/graph/vault_search.py`. The tutor dialogue does not call it yet.

## Features

- **Search by meaning** - `VaultIndex.search` embeds the query on your machine, with no API key, and ranks all chunks by cosine similarity. Run it with `python agent/graph/vault_search.py`. The tutor dialogue does not call it yet: the dialogue and the bot load the whole lesson by its name
- **FSRS spaced repetition** - The `fsrs` package schedules each card with its default parameters. This build keeps no review log, so it fits nothing to your own memory
- **Adaptive dialogue loop** - A LangGraph graph asks one question, and Claude grades your answer with a score from 1 to 4. The code then branches at `SOLID_SCORE_THRESHOLD = 3`: a score of 3 or 4 ends the dialogue, and a lower score asks again one level easier
- **"I don't know" teaching mode** - Say so, in your own words, typos and all, and the agent teaches the concept from the ground up for as long as you need, then records the card honestly
- **Telegram bot that pauses** - A LangGraph checkpointer (`InMemorySaver`) pauses the dialogue between your messages, and each user has a separate paused dialogue. A paused dialogue lives in process memory, so a restart of the bot loses it. All users share one state file, `data/review_state.json`, and the bot has no access list, so run it for one learner
- **Honest rating policy** - A dialogue that needed retries still records its *first* attempt's score, so an easier retry never inflates what gets scheduled or proven
- **On-chain proof of knowledge** - The agent signs an EIP-712 attestation naming the learner; any relayer can submit it, and the `ProofOfKnowledge` contract on Ethereum Sepolia recovers the signer, checks it against an authorised attestor set, and credits the proof to the learner. Each session id is single-use, so an attestation cannot be replayed
- **Interface-agnostic core** - The same graph nodes drive a terminal demo and the Telegram bot through the same pause and resume mechanism
- **Bundled demo course** - Try the whole thing without configuring your own Obsidian vault at all

## Project structure

```
smart-repetition-agent/
├── agent/
│   ├── graph/
│   │   ├── vault_search.py         # LangGraph node: search-by-meaning demo
│   │   ├── ask_question.py         # pick a due lesson → ask one real question
│   │   ├── adaptive_dialogue.py    # the heart: ask/answer/diagnose/downgrade/explain, CLI demo
│   │   └── telegram_dialogue.py    # same loop, wired for an externally-supplied lesson
│   └── src/
│       ├── settings.py             # loads .env, resolves vault and lesson paths
│       ├── course_parser/
│       │   ├── parser.py           # reads a vault, extracts content
│       │   ├── lesson_cards.py     # one card per retrieval prompt (not wired in yet)
│       │   └── models.py           # Lesson, Chapter, Course dataclasses
│       ├── retrieval/
│       │   ├── embedder.py         # local embeddings (model2vec), no API key
│       │   └── store.py            # chunk, embed, save, search-by-meaning
│       ├── scheduler/
│       │   ├── review.py           # ReviewItem, SchedulerManager, ReviewSession
│       │   ├── dialogue_rating.py  # collapse a whole dialogue into one FSRS rating
│       │   └── cli.py              # legacy CLI (status/review/stats), pre-agentic
│       └── ai/
│           ├── question_generator.py  # Claude API → quiz questions
│           ├── answer_assessor.py     # Claude API → answer scoring
│           └── prompt_builder.py      # dynamic prompts by consolidation level
├── bot/
│   └── telegram_bot.py             # drives the adaptive graph over real Telegram messages
├── blockchain/
│   └── chain.py                    # BlockchainBridge: signs EIP-712 attestations, relays them
├── contracts/
│   ├── src/ProofOfKnowledge.sol    # EIP-712 attested review proofs (deployed to Sepolia)
│   ├── script/Deploy.s.sol         # deploys with the agent's address as first attestor
│   └── test/                       # 38 Foundry tests, incl. Python interop vectors
├── demo/
│   ├── Coffee Science/             # a tiny bundled course, no vault required
│   └── build_demo_data.py          # generates data/demo_courses.json from it
├── data/
│   ├── demo_courses.json           # the demo course, with paths relative to the repo
│   ├── courses.json                # parsed course structure, gitignored (yours, once configured)
│   └── review_state.json           # FSRS card states, gitignored (your personal progress)
├── tests/                          # 70 Python tests, and mutations.py, which breaks the code to check them
├── requirements.txt                # what the code imports, pinned
├── constraints.txt                 # everything those packages pull in, pinned
├── requirements-dev.txt            # the above plus pytest
├── .env.example
├── LICENSE
└── README.md
```

## Try it without your own vault

A bundled two-lesson course ships in `demo/`, so you can try the dialogue loop without a vault. Do the [Installation](#installation) steps first, then:

```bash
cp data/demo_courses.json data/courses.json
rm -rf data/vault_index   # only matters if you indexed another course before
python agent/graph/adaptive_dialogue.py
```

The first run needs the network for two things:

- The embedding model, `minishlab/potion-base-8M`, downloads from Hugging Face on first use, and the library caches it under `~/.cache/huggingface`. It needs no account and no key.
- Every question, grade and explanation is a call to the Claude API, so `ANTHROPIC_API_KEY` has to be set in `.env`. Without a key the demo stops and says so. With a wrong key it prints the API error and shows "Failed to generate question" in place of a question. Stop it with Ctrl+C and fix the key.

Then it asks one question about the coffee course. Type an answer, or say "I don't know" to see the teaching mode.

The demo has two limits. A fresh clone has only new cards, and a new card starts at level 1, the lowest, so a shaky answer ends the dialogue as bottomed out. The step down to an easier question needs a card at level 2 or above. And the terminal demo only asks, grades and teaches. It saves no review state and submits no proof. The Telegram bot does both.

The repo ships `data/demo_courses.json`, and it is exactly what `python demo/build_demo_data.py` writes. Run that script only after changing the demo lessons.

## Using your own Obsidian vault

```
Your-Vault/
└── 04 Resources/
    └── Courses/
        └── Your Course Name/
            ├── _course.yaml              # Required: defines structure
            ├── Lesson 01 - Topic.md
            ├── Lesson 02 - Topic.md
            └── ...
```

Set `VAULT_COURSES_PATH` in `.env` to the folder that holds your courses. That is `Courses` in the tree above, and it can sit anywhere. Then parse it:

```bash
python agent/src/course_parser/parser.py
rm -rf data/vault_index   # the index still holds the old lessons
```

The parser writes `data/courses.json`. The search index in `data/vault_index` does not notice that the courses changed, and a stale index hands the dialogue an empty lesson. Delete it after every parse.

### `_course.yaml` format

```yaml
title: "Your Course Title"
description: "Optional description"
chapters:
  - name: "Chapter 1 Name"
    lessons:
      - "Lesson 01 - Topic"      # Must match filename (without .md)
      - "Lesson 02 - Topic"
  - name: "Chapter 2 Name"
    lessons:
      - "Lesson 03 - Topic"
```

### Lesson frontmatter

Each `.md` file can include optional frontmatter:

```markdown
---
tags: [topic1, topic2]
difficulty: intermediate
estimated_review_minutes: 25
lesson_number: 1
---

# Lesson Content Here
```

## Installation

Use Python 3.12, 3.13 or 3.14. Python 3.15 does not work yet: several of the pinned packages have no build for it.

```bash
git clone https://github.com/dassmod/smart-repetition-agent.git
cd smart-repetition-agent

python3.14 -m venv .venv     # or python3.13, python3.12
source .venv/bin/activate    # from here on, `python` means the one in .venv
python -m pip install -r requirements.txt

cp .env.example .env
# fill in .env with your real ANTHROPIC_API_KEY (required) and, optionally,
# TELEGRAM_BOT_TOKEN / SEPOLIA_RPC_URL / SEPOLIA_PRIVATE_KEY / POK_CONTRACT_ADDRESS / ATTESTOR_ADDRESS
```

`requirements.txt` pins the packages the code imports, and `constraints.txt` pins everything they pull in, to the versions I built and last ran the project with. The code reads `.env` by itself, so you do not have to export anything in the shell.

Then try the bundled demo above, or parse your own vault.

## Usage

### The adaptive dialogue, as a terminal demo

```bash
python agent/graph/adaptive_dialogue.py
```

It reads `data/courses.json`, so copy the demo data or parse your own vault first. It picks the due lesson with the lowest id and asks one question at the level that the card's FSRS stability sets. A solid answer ends the dialogue, a fuzzy answer asks again one level easier, and "I don't know" opens a teaching conversation.

### The Telegram bot

```bash
python -m bot.telegram_bot
```

The bot needs more than the demo does:

- `TELEGRAM_BOT_TOKEN`, `SEPOLIA_RPC_URL`, `SEPOLIA_PRIVATE_KEY` and `POK_CONTRACT_ADDRESS` in `.env`, next to the Claude key, and a `data/courses.json`.
- The contract's ABI, which it loads from `contracts/out/`. That folder is not in the repo, so build the contract once (this needs [Foundry](https://book.getfoundry.sh)):

  ```bash
  git submodule update --init
  cd contracts && forge build && cd ..
  ```

- A contract that accepts your key. The bot signs every proof with `SEPOLIA_PRIVATE_KEY`, and the contract only takes signatures from an authorised attestor. The contract under [Deployed contract](#deployed-contract) authorises my key. To record proofs of your own, deploy a copy with `contracts/script/Deploy.s.sol` and put its address in `.env`.

Commands: `/start`, `/review`, `/status`, `/skip`, `/stop`. The same dialogue loop drives the bot. A LangGraph checkpointer (`InMemorySaver`) pauses the dialogue between your messages, for as long as the bot process runs. A restart of the bot loses a paused dialogue.

The bot saves FSRS card state to `data/review_state.json`. All users share that one file, and the bot has no access list. So anyone who finds the bot can use it, and each user changes the same cards.

At the end of a session the bot submits one proof for each card. If one proof fails, the bot still submits the later proofs. The line "N proofs recorded on-chain" counts the proofs that were written. The "On-chain proofs" line of the session summary counts every attempt, so the two numbers differ after a failure. The bridge prints which proof failed, and the bot does not retry it.

### A sample dialogue

The bot prints the frame of each message below, with the emoji and the long dashes, from `bot/telegram_bot.py`. The lesson, the question, the hint and the explanation are examples. Lines that start with `>` are the learner.

```
📝 Card 1/6 — Level 3/4
📖 Lesson 01 - Decentralized Training Protocols
📂 Foundations of Distributed AI

❓ Why does gradient staleness slow convergence in asynchronous training?

💡 Hint: Think about what happens when workers use outdated parameters.

Type your answer, say you don't know to be taught, or use /skip

> not so sure, explain it to me

🔍 One moment...

[the model's explanation of the concept]

Ask anything else about this, or say you're ready to continue.

> ok got it, thanks

🔍 One moment...

🟠 bottomed_out — recorded as 1/4 at level 3/4
```

## How the adaptive loop works

The model grades your answer with a score from 1 to 4. The code then chooses the next step with fixed rules (`route_after_diagnose` in `agent/graph/adaptive_dialogue.py`):

| Your answer | What happens |
|---|---|
| Solid (score ≥ 3) | Dialogue ends, recorded at the current level |
| Fuzzy, and a level remains below | Drops one level, asks again on the *same* lesson |
| Fuzzy, already at the floor | Ends, recorded as bottomed out |
| "I don't know" (however phrased, typos included) | Opens an open-ended teaching conversation, ends only when you signal you're ready, recorded as Again |

The graph checks the score before it branches. A score that is not an integer from 1 to 4 stops the run with a `ValueError` that names the score. The bot has no handler for that error yet, so the learner gets no reply.

Your starting difficulty each session comes from FSRS stability - the same card gets asked harder as your memory strengthens:

| Level | Stability | Scope |
|-------|-----------|-------|
| 1 | < 5 days | Single lesson recall |
| 2 | 5-19 days | Why/how reasoning |
| 3 | 20-59 days | Cross-lesson connections |
| 4 | 60+ days | Cross-course synthesis |

A dialogue with retries still gets rated on its **first** attempt only - that's the honest signal of what you knew at the level FSRS believed you were at; easier retries help you leave with something solid, but don't inflate what gets scheduled or proven on-chain.

## Architecture

```mermaid
graph TD
    A["Vault + FSRS state<br/>(your notes, or the bundled demo)"] --> B["Vault index<br/>whole lesson, loaded by its name"]
    A --> C["FSRS Scheduler<br/>which lesson, what level"]
    B --> D["Adaptive Dialogue Loop<br/>ask → answer → diagnose →<br/>downgrade or explain if needed"]
    C --> D
    D <--> E["Telegram bot<br/>pauses between messages, in process memory"]
    D --> F["rate_dialogue<br/>first attempt only"]
    F --> G["FSRS Update<br/>saved to disk, next due date"]
    F --> H["Blockchain Proof<br/>ProofOfKnowledge.sol, Ethereum Sepolia"]
```

The vault index also holds the embeddings for search by meaning (`VaultIndex.search` in `agent/src/retrieval/store.py`). Outside the tests, only `agent/graph/vault_search.py` calls the search. Its query is a fixed string in that file, so edit the string to try your own query.

Off-chain, everything is Python and LangGraph: the vault index, scheduling, the dialogue loop itself. Only a signed proof goes on-chain. It holds the learner address, a hash of the lesson id, the score, the level and a session id. This is the oracle pattern: the grading stays off-chain, and the contract stores a small proof that anyone can read. The proof shows that an authorised attestor key signed this score for this learner address. It does not show that the score is right.

### Deployed contract

- **Network:** Ethereum Sepolia (`chainId` 11155111)
- **`ProofOfKnowledge`:** [`0x048cC739CF53eCE45d325E142D20e476CD2e4A03`](https://sepolia.etherscan.io/address/0x048cC739CF53eCE45d325E142D20e476CD2e4A03)
- **Deploy transaction:** [`0xedf18bda…b391f3d`](https://sepolia.etherscan.io/tx/0xedf18bda7a578bf718a44bcca51f6e33badad70eff660e75a13d22a16b391f3d)
- **Owner and first attestor:** [`0xAB396D3b5B8045f23029FE11D2a1286C0f1DF4e3`](https://sepolia.etherscan.io/address/0xAB396D3b5B8045f23029FE11D2a1286C0f1DF4e3)

You can check the EIP-712 encoding against the live contract yourself, without a
wallet or any gas:

```bash
cast call 0x048cC739CF53eCE45d325E142D20e476CD2e4A03 \
  "hashProof(address,bytes32,uint8,uint8,bytes32)(bytes32)" \
  0x3333333333333333333333333333333333333333 \
  $(cast keccak "lesson") 3 2 $(cast keccak "session") \
  --rpc-url https://ethereum-sepolia-rpc.publicnode.com
```

```
0x1339757fcd033c7f061f011e05dac03f440cabb9bf85063706fc2849812660d7
```

That is the same digest `eth-account` produces in `blockchain/chain.py` for the
same inputs, which is what makes an off-chain signature verifiable on-chain.

### How the proof survives having no user wallets

The learners here are Telegram users. They hold no keys and pay no gas, so the naive version of this bridge has the agent call `submitProof` itself and record `msg.sender` as the learner. That collapses **every** learner in the system onto the agent's single relayer address, which makes per-learner history meaningless.

Instead the agent is an **attestor**. It signs an EIP-712 typed attestation naming the learner, and anyone may relay that signature on-chain:

```
agent signs ReviewProof{learner, lessonHash, score, level, sessionId}
        │
        ▼
any relayer submits it and pays gas
        │
        ▼
contract recovers the signer → checks isAttestor → credits `learner`
```

Three properties follow:

- **Learner identity survives.** Per-learner history and averages are real.
- **The relayer is untrusted.** It pays gas and can do nothing else; editing any field invalidates the signature.
- **Attestations are single-use.** Each `sessionId` is consumed on submission, so a captured signature cannot be replayed to inflate a record.

One honest limitation: because Telegram users hold no keys, the learner address is a deterministic pseudonym derived from the user id. It separates learners on-chain, but nobody holds its private key, so it is an identifier rather than an account. Letting a learner link a wallet they control is the natural next step.

### Contract tests

```bash
git submodule update --init   # forge-std, once
cd contracts
forge test
```

38 tests, 100% line and function coverage, three fuzz tests:

```
| File                     | % Lines         | % Branches     | % Funcs         |
| src/ProofOfKnowledge.sol | 100.00% (70/70) | 94.44% (17/18) | 100.00% (13/13) |
```

Coverage alone proves lines ran, not that assertions bite, so the suite was checked against deliberately broken contracts. All five mutations were caught:

| Mutation | Tests that failed |
|---|---|
| Remove the attestor authorisation check | 5 |
| Remove replay protection | 2 |
| Remove the signature malleability check | 1 |
| Credit `msg.sender` instead of the named learner | 6 |
| Drop `chainId` from the EIP-712 domain | 3 |

`test/Eip712Interop.t.sol` pins the EIP-712 encoding against the Python signer. The two are written independently, so a drifting type string would make every signature recover to the wrong address with nothing to indicate why. The digests were verified byte for byte against `eth-account`.

## Tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

70 tests, about ten seconds, no network and no keys. GitHub runs them on every push to `main` and on every pull request (`.github/workflows/tests.yml`).

Stand-ins replace the model, the embedding model and the chain, so the tests check what this repo decides and say nothing about how well a model answers:

| What the tests check | How |
|---|---|
| Where the dialogue goes after a solid answer, a fuzzy one, a fuzzy one at the lowest level, and "I don't know", in those words or in others. That it pauses and resumes. That two learners' paused dialogues stay apart | They run the real graphs, the bot's and the terminal demo's, with the model's replies written in advance |
| A grader score that is not an integer from 1 to 4 (5, 0, `"3"`, 2.5) stops the run with a `ValueError` that names the score | The bot's graph, with the grader's reply written in advance |
| The first attempt decides a dialogue's rating, and each score maps to its FSRS rating | `rate_dialogue`, alone and at the end of a graph run |
| Which cards exist, when a card is due, and that review state survives a save and a load | The real FSRS scheduler, on the demo course |
| Chunking, the cosine score, the ranking by it, and index save and load | A stand-in embedder that counts words |
| The Python signer signs the digest printed under [Deployed contract](#deployed-contract), and every proof in a session gets its own session id | The test recovers the signer from that digest, and fails to once an input, the chain id or the contract address changes |
| When one proof of a session fails, the bridge still sends the later proofs, and it returns a hash only for each proof that was written | A stand-in for `submit_proof` that fails on the second proof of three |
| Lesson cards take only the prompts under their heading, and a card keeps its id when the prompts change order | Small lesson files that the test writes |
| The vault parser reads a courses folder, and vault folders and keys reach the code from `.env` | The parser runs on the demo course in a scratch copy, and each entry point starts in a fresh interpreter |
| The demo data matches the demo lessons, and no tracked file holds a home-folder path | The test runs the builder again and scans every tracked file |

No test checks how good the generated questions and grades are, retrieval with the real embedding model, the Telegram bot's own handlers, the review loop of the legacy CLI, live submission to Sepolia, or what the terminal demo prints and reads.

A passing test only counts if it can fail. `python tests/mutations.py` breaks the code on purpose in 61 places, one at a time, and prints the test that notices. 57 of the breaks sit in code the tests cover, and each of them fails a test. The other 4 sit in the untested parts named above, and they pass. They are in the script so that the limits can be run, and not only read.

## Why FSRS over SM-2?

FSRS (Free Spaced Repetition Scheduler) keeps a stability and a difficulty for each card, and it sets the next review date from them. SM-2 keeps one ease factor for each card. This project needs the stability for a second purpose: the stability of a card sets the level of the next question (see the level table above).

FSRS can fit its parameters to a log of your reviews. This build does not do that. It runs the `fsrs` package with the default parameters and a desired retention of 0.9 (`agent/src/scheduler/review.py`), and it discards the review log. So the schedule is not fitted to your own memory.

## Tech stack

- **Language:** Python 3.12, 3.13 or 3.14 (CI runs 3.14)
- **Agent orchestration:** LangGraph (`interrupt` and a checkpointer for pause and resume)
- **Search by meaning:** model2vec (local static embeddings, no API key) and numpy (cosine similarity over all chunks)
- **Spaced repetition:** py-fsrs (the `fsrs` package on PyPI)
- **Question generation and grading:** Claude API (Anthropic), model `claude-sonnet-5`
- **Telegram interface:** python-telegram-bot
- **Blockchain:** Solidity, Foundry, Ethereum Sepolia
- **Bridge:** web3.py and eth-account (EIP-712 typed-data signing)

## Design principles

- **Interface-agnostic core** - The exact same graph nodes drive a terminal demo and the Telegram bot; only how a question gets shown and an answer collected differs
- **The model grades, the code branches** - The model gives a score from 1 to 4. A phrase list, and then the model, decide if you asked to be taught. The code chooses the next step from those two results with fixed rules, and the threshold is `SOLID_SCORE_THRESHOLD = 3`
- **First attempt decides the rating** - A dialogue with retries records the score of its first attempt, so an easier retry does not raise what FSRS and the chain record
- **Oracle pattern** - The grading runs off-chain. Only a small signed proof goes on-chain, and it names the learner, not the address that submitted it
- **Persistence** - The bot saves FSRS card state to `data/review_state.json` after each card. A paused dialogue lives in process memory, so a restart loses it

## License

MIT - see [LICENSE](LICENSE).

## Author

Das - Building at the intersection of AI agents and blockchain.
