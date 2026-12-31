# How ArchCoder works

## What was studied

| Source | Used for |
| --- | --- |
| [how-claude-code-works](https://github.com/Windy3f3f3f3f/how-claude-code-works) | An analysis of Claude Code's loop, tools, editing, context and permissions. The main source. |
| [claw-code](https://github.com/ultraworkers/claw-code) | An open implementation in Rust. Its turn loop and compaction code were read. |
| [claude-code](https://github.com/anthropics/claude-code) | The official repository. It holds documentation, plugins and examples, not the program's source, and its licence reserves all rights. |

Statements about Claude Code below come from the analysis project, not from Anthropic. No code was copied from these repositories.

## From Claude Code to ArchCoder

| Mechanism | In Claude Code | In ArchCoder | Reason for the difference |
| --- | --- | --- | --- |
| Agent loop | The model calls tools until it answers with plain text | The same, in `agent/loop.py` | |
| Stop hook | A hook can refuse to let the model stop | A fixed check decides, at most 4 times | One task with known requirements, so the check can be ordinary code |
| Editing | Exact text replacement that must match once; read before edit; modification time checked | The same three rules, in `tools/workspace.py` | |
| Tool set | More than 60 built-in tools | 8 tools | Enough to write and test a project |
| Tool order | Safe tools run in parallel | One after another | Writing dominates here, and order makes the log readable |
| Large results | Saved to disk, with a short reference left in the conversation | Cut in the middle, keeping both ends; output of a command that worked is kept very short | Files are on disk already and can be read again |
| Long conversations | Five levels of compression | Two: drop old tool results, then summarise | A run seldom reaches the limit of 200,000 tokens |
| Permissions | Several modes, rules, and analysis of shell commands | Ask, allow or never; a short list of programs; no shell | Without a shell there is nothing to analyse |
| Instructions | Fixed text first, changing text last, so the prefix can be cached | The same: the system prompt never changes | DeepSeek also caches prefixes |

Left out because one unattended task does not need them: sub-agents, plugins, MCP, memory across sessions and slash commands.

## The path of a run

```
Architecture_Documentation.md ─┐
                               ├─ spec/  ──> design.json + findings
Architecture_View.md ──────────┘                 │
                                                 v
             ┌────────────── agent/loop.py ──────────────┐
             │  ask DeepSeek ──> run tools ──> results ──┐│
             │       ^                                   ││
             │       └───────────────────────────────────┘│
             │  model stops ──> agent/verify.py           │
             │       problems? ──> back to the model      │
             └───────────────────────┬────────────────────┘
                                     v
                  project + TRACEABILITY.md + run report
```

1. **Read.** `spec/markdown.py` splits the documents into sections, tables and code blocks. `spec/plantuml.py` reads the diagrams. `spec/contracts.py` reads OpenAPI, protobuf, SQL and Kubernetes. The result is JSON, because a model follows named elements more reliably than long prose, and the check at the end needs the same elements.
2. **Question the design.** `spec/consistency.py` compares the parts with each other. Its eleven rules are general and mention nothing about Space Fractions.
3. **Generate.** The model plans, settles the findings, and writes contracts, code and tests with the tools.
4. **Verify.** `agent/verify.py` looks for every class, method, state, transition, component, endpoint, table, file, use case and requirement. It also checks syntax, imports, declared packages, unfinished code, that the project opens a desktop window, that its package will contain every file it loads, and that the tests, the window check and the build passed after the last change. Problems go back to the model.
5. **Report.** The traceability table and the run report are written by the program, not by the model.

## Decisions worth explaining

**The model does not decide when it is done.** Language models tend to declare success early. A fixed check gives the same verdict every time and names the exact gap.

**A model that cannot see gets a measuring script.** In the fourth run the game passed every check, yet three menu buttons had no design and the rocket covered the title. The model never sees its screens. ArchCoder now adds `smoke/layout-audit.js` to each project. It runs inside the page and reports in words what is wrong: overlapping text, pictures over text, unstyled buttons, controls outside the window, and choices that look selected in advance. The model must run it on every screen and cannot change it. Tried on the first screens of the four earlier games, it reported the flaws of games three and four and nothing for games one and two.

**The program is built, not only described.** In the third run the package script left out a file that the start-up code loads, so the packaged game would not have started. ArchCoder now follows the imports from the entry point, compares them with the package script, and requires a successful build after the last change.

**The design says web, the assignment says desktop.** The architecture names Node.js and Express, so the generated project keeps them and runs them inside an Electron application. The services listen only on the local computer, and the window shows them. This keeps the components of the design and still gives a program with its own window. The conflict is recorded as a finding and settled like the others.

**The spending limit comes before the request, not after.** Before each call ArchCoder works out how many output tokens the remaining money can buy, assuming that nothing comes from the cache, and sends that as `max_tokens`. If too little is left for a useful answer, the run ends and says so.

**A review after the checks.** In the first real run every check passed, but the correct answer was always the first button, so a child could win without thinking. Fixed checks cannot see that. ArchCoder now asks the model once to review the product as a new player, as an administrator and as an engineer, and to fix what it finds. The game was not corrected by hand; the agent was improved and run again. A copy of the accepted version is kept during the review, and restored if the money runs out half way.

**Errors are answers.** A failed edit, a refused path or broken JSON goes back to the model as text that says what to do next. The run ends only for problems the model cannot solve, such as a wrong key or an empty account.

**Reasoning is returned.** With thinking switched on, DeepSeek expects `reasoning_content` back in conversations with tool calls. `Reply.as_message()` keeps it with its message.

**Stop works at once.** A blocked network read on Windows cannot be interrupted safely. A helper thread does the reading, and the agent leaves it when the user presses Stop. The first version tried to close the socket; the tests showed that this waited 20 seconds.

**Few dependencies.** The window uses Tkinter and the API client uses Python's standard library. PyYAML is the only extra package, which keeps the program at about 11 MB.

## Security

- File tools accept only paths inside the project folder. Absolute paths, `..`, links that lead outside and names reserved by Windows are refused.
- Commands start without a shell, from a short list of programs, with a time limit that also ends child processes.
- Environment variables that look like secrets are not passed to commands.
- The API key is never written to a log. It is stored only on request, encrypted with Windows DPAPI for the current account.
- The input documents are marked as data in the prompt, so text inside them is not an instruction about how to work.
