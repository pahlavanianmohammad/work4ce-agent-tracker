# Roadmap

AgentTracker today manages agents. The roadmap is about a version of it that also *thinks*.

## Where it stands

| Done | |
|---|---|
| One clock per agent account, per agent or per task | ✅ |
| The edge tab, the panel, the reminder and the chime | ✅ |
| The task folder, the naming convention, scan and organize | ✅ |
| Notes, checklists, ideas, done and deleted | ✅ |
| Light and dark themes, start with Windows, offline | ✅ |

## Next: the AI layer

### 1. The instruction model

**Problem.** The most valuable thing you can write into an agent is a good next instruction,
and it is the thing you write most slowly, because you have to reconstruct the state of the
task from memory.

**Idea.** A model reads the current task, its notes, its checklist and the last few lines
of the conversation, and writes the *next instruction* for that agent. The orange `Next:` line
on the card becomes something the app produces, not something you type.

**Questions worth answering before the first line of code**

- Where does the model run? A local model, a free API, or one of the very accounts the app
  is already tracking?
- What does it read? Only the app's own data, or also the conversation with the agent?
- What happens when it is wrong? The instruction should always be a suggestion you can
  replace, never something that is sent on its own.

### 2. The splitter

**Problem.** You cut a big task into pieces for five accounts. That is the most human part
of the workflow and the one that scales worst.

**Idea.** Give AgentTracker the task and the list of accounts. It proposes the split: which
piece goes to which agent, in which order, so the free windows get used and nothing sits
idle. The proposal is written as task files, so the whole existing pipeline — organize,
clock, notes, reminder — keeps working.

**Open questions**

- Fixed templates (one prompt per type of work) or free-form splitting?
- Should the model see the *notes* of previous runs, so it learns how you actually split
  work?
- How is the result judged? A split you have to correct every time is worse than no split.

### 3. Autonomous execution

**Problem.** Even with a perfect reminder, you are still the one who starts every piece of
work.

**Idea.** The edge tab already knows which agent is free and what it is free for. With
explicit guardrails — a budget, an allow-list of accounts, a dry-run mode, and a log of
everything that was sent — the app could pick the next piece, prepare the prompt, and start
the session on its own.

**Guardrails I would insist on**

- a dry-run mode that shows what *would* have been sent,
- an allow-list: only accounts and tasks you marked as autonomous,
- a hard cap on how many pieces may be started without you,
- a full log, readable and exportable,
- one big switch that turns the whole thing off, and that defaults to off.

### 4. Smaller things that would help

- **Export and import** of accounts, tasks and notes, so a new machine takes two minutes.
- **A weekly report**: how many hours each agent worked, how many tasks moved, what is still
  open. The app already keeps most of this data.
- **A search box** for tasks and notes — the ideas list is a poor man's search today.
- **Per-account statistics** next to the ring: how often this account was restarted by hand.
- **A "planned" marker** on a task, so the splitter can reserve an agent for work that has
  not started yet.

## How to take part

Ideas are as welcome as code, and for the AI work I would rather design it together than
hand over a half-finished plan. Open an issue, describe what you have in mind, and we can
work it out.

If you want to start with something small and useful, the **instruction model** is the best
first step: it is one function, it has a clear input and a clear output, and it fits the
existing data model without touching the interface.

## The one question

AgentTracker was built to answer a question I had while working alone:

> *Do I know when my agent is free again?*

Everything above is the next question:

> *Can the app do the work too, while I am away?*
