# Personal Assistant

A desktop voice assistant that runs entirely on your own machine. It talks to a
free local LLM (Ollama), speaks and listens in **Tamil, Tanglish and English**,
opens any installed app including Microsoft Store apps, and sets real reminders
that go off out loud.

## Setup

1. Install [Ollama](https://ollama.com) (free desktop app, separate from pip).
2. Pull the model:
   ```bash
   ollama pull gemma3:4b
   ```
3. Create a virtual environment and install Python dependencies:
   ```bash
   python -m venv venv
   venv\Scripts\activate          # macOS/Linux: source venv/bin/activate
   pip install -r requirements.txt
   ```
4. Run it:
   ```bash
   python main.py
   ```

## Try it out

- Press **🎙** and say something in Tamil — it transcribes, answers in Tamil, and
  speaks the reply in a Tamil voice.
- "வணக்கம், எப்படி இருக்க?" — replies in Tamil, no translation round-trip.
- "open whatsapp" / "launch calculator" / "chrome thora" — actually opens them.
- "remind me to drink water in 20 minutes" — really schedules it; it chimes and
  speaks when it fires, even if the window is minimised or the app was restarted.
- "what are my reminders" / "cancel my reminders".
- **🔊** in the header mutes spoken replies.

## Two brains

| | Gemini (default) | Local (Ollama) |
|---|---|---|
| Tamil / Tanglish | strong | Tamil OK, Tanglish weak |
| Speed | fast | ~4-5s |
| Needs internet | yes | no |
| Privacy | messages go to Google | never leaves the machine |
| Cost | free tier | free |

Gemini is tried first; the local model catches **every** failure — no key,
offline, quota exhausted, service error — so the assistant degrades in quality
instead of falling over. The toolbar badge always shows which one actually
answered, and why it fell back if it did.

To enable Gemini: get a free key at
[aistudio.google.com/apikey](https://aistudio.google.com/apikey), then paste it
into **⚙ Settings → Gemini API key**. Prefer to keep it off disk? Set the
`GEMINI_API_KEY` environment variable instead — it wins over the stored value.

> `settings.json` stores the key in plain text and is gitignored. Don't commit it.

### Free-tier quota — read this

The Gemini free tier allows **20 requests per day, per model**
(`GenerateRequestsPerDayPerProjectPerModel-FreeTier`). That is not a lot for an
assistant you talk to all day.

The quota is counted **per model**, though, so `llm.py` rotates: when one model
returns 429 it moves to the next in `config.GEMINI_FALLBACK_MODELS`, each with
its own untouched daily bucket. With five models that's roughly 100 Gemini
replies a day before everything falls back to the local model — which still
works, just with weaker Tamil.

Exhausted models are remembered **in memory only**, so a restart tomorrow tries
them all again after the daily reset. The toolbar badge says when you've run out.

### Model names go stale

Google retires models without removing them from `models.list()`. `gemini-2.5-flash`
was the original default here and now returns:

```
404 NOT_FOUND: This model models/gemini-2.5-flash is no longer available to new users.
```

So the same rotation handles 404 too, and persists the move (unlike quota, a
retirement is permanent). If a model dies, the assistant recovers by itself —
no edit needed. You can also pick one by hand in **⚙ Settings → Gemini model**.

Measured on a free key with a Tamil prompt:

| Model | `thinking_budget` | Speed | Notes |
|---|---|---|---|
| `gemini-3.6-flash` | **rejected** | 2.4s | current default |
| `gemini-3-flash-preview` | accepted | 1.4s | fastest; preview, may vanish |
| `gemini-3.1-flash-lite` | accepted | 3.3s | |
| `gemini-3.5-flash` | accepted | 5.7s | |
| `gemini-flash-latest` | rejected | 2.9s | **excluded — echoes the system prompt back** |

Two quirks that cost real debugging time, both now handled automatically:
models that *reject* `thinking_budget` keep reasoning switched on and bill it
against `max_output_tokens` — at 400 tokens that truncated Tamil replies
mid-sentence and returned empty text, which looked like a language bug. The
budget is now 2048.

## Making it yours

Everything below is changeable from inside the app, and none of it downloads
anything:

- **⚙ Settings → Personality** — three presets (close friend, warm & supportive,
  witty butler) plus a box to write your own from scratch.
- **⚙ Settings → Voice** — 8 Tamil voices and 7 English ones, each with a
  **▶ Preview** button, plus a speaking-speed slider. edge-tts streams these, so
  switching costs 0 MB.
- **⚙ Settings → You** — the name it calls you by.
- **Profile** — every fact it knows about you, editable inline.

## Memory

Tell it things and it keeps them:

> "remember that I'm allergic to peanuts" · "what do you know about me" ·
> "forget about peanuts" · "forget everything"

Everything it knows is listed in the **Profile** panel, where you can add, edit
or delete any entry. Nothing is ever saved silently — the panel is always the
complete truth about what it remembers, which is what makes it auditable.

Facts are stored in the third person ("they hate coriander") because they live
in the system prompt describing you, but they're always *shown* back to you in
the second person ("you hate coriander").

## Why the local model is `gemma3:4b`

It fits entirely in 4GB of VRAM (~3.3GB at Q4), so generation stays around
4-5 seconds. An 8B model at Q4 (~4.9GB) spills onto the CPU on a 4GB card and
takes three times as long — fine when you're reading, painful when you're
waiting to *hear* the answer. Gemma 3 also covers 140+ languages including Tamil.

The UI's model picker lists whatever you've pulled, so you can install a second
model and switch live. If you have VRAM to spare, `aya-expanse:8b` is noticeably
stronger at Tamil and especially at Tanglish.

## Language handling

| Input | On Gemini | On the local model |
|---|---|---|
| English | good | good |
| Tamil script | fluent, colloquial | usable |
| Tanglish (`epdi iruka machan`) | fluent | poor — see below |

**Tamil script is the strong path.** Set `NATIVE_MULTILINGUAL = False` in
`config.py` to fall back to the old translate-in/translate-out round-trip, which
you'd want for a model weak in Tamil (llama3.1, qwen2.5). Either way there's a
safety net: if you ask in Tamil and the model answers in English anyway, the
reply is translated before you see it.

**Tanglish is the weak path on the local model only** — it's a model capability
limit, not a prompting one. `gemma3:4b` understands Tanglish reasonably but
generates it poorly, producing sentences like "Enakku need edhu?". Gemini has no
such trouble:

> `Nalla iruken da. Enna Abenanthan, exam ku padichi padichi tired ayitiya illa
> summa build up kudukuriya? Romba over ah stress pannikaama konjam rest edu.`

The scaffolding below (an explicit hint plus few-shot example turns) is
therefore applied **only when Ollama is answering**; it makes Gemini's replies
stiffer, so it's skipped there. Two alternatives were tried and rejected:

- *Transliterating a Tamil-script reply back to Latin* — `indic-transliteration`
  renders "இருக்கேன்" as "irughgheன", because Tamil doesn't mark voiced
  consonants and Tamil-only letters pass through untouched. Unreadable.
- *Giving the model an example Tanglish sentence in the instruction* — it copies
  the example back word for word instead of using it as style.

What's there now (vocabulary cues plus few-shot example *turns*) is the best of
the options tested. Speaking Tamil rather than typing Tanglish sidesteps it
entirely: Whisper transcribes speech into Tamil script, which is the good path.

## Voice

- **Out**: `edge-tts` neural voices, because Windows ships only `en-US` SAPI
  voices here — there is no offline Tamil voice available. Needs internet.
  Falls back to offline SAPI automatically, which is English-only, so Tamil
  falls back to silence rather than an American voice reading Tamil letters.
- **In**: `faster-whisper` (`small`, int8, **on CPU** — the GPU is already
  holding the LLM and a 4GB card can't host both). `small` is the smallest size
  that transcribes Tamil reliably; `base` and `tiny` mangle it.

## How the action system works

Most commands never reach the LLM. `tasks.quick_match()` pattern-matches them
first, because small local models don't reliably self-trigger actions from
instructions alone:

- **Opening apps** — `app_launcher.py` merges `Get-StartApps` (which is what
  makes Store apps like WhatsApp, Calculator and Settings reachable — they have
  no `.lnk` file anywhere) with a Start Menu shortcut scan, then scores your
  spoken name against all ~200 entries rather than taking the first hit.
- **Reminders** — `reminders.py` parses the time with `dateparser`, stores it in
  SQLite and schedules it with APScheduler.

The LLM only emits an `[ACTION: ...]` tag for the one thing pattern matching
can't do — opening a specific file by path:
```
[ACTION: open_file path="C:/Users/you/notes.txt"]
```
`brain.py` strips the tag out of the spoken text and hands it to `tasks.py`.
Paths that don't exist on disk are rejected, since small models otherwise copy
the example path straight out of the system prompt.

## File overview

| File | Purpose |
|---|---|
| `config.py` | Defaults: models, voices, personality presets, base prompt rules |
| `settings.py` | Your saved choices (brain, key, voices, persona) — overrides config |
| `llm.py` | Gemini ↔ Ollama dispatch and fallback |
| `brain.py` | Assembles the prompt, keeps history, extracts action tags |
| `profile.py` | What it knows about you; "remember that…" parsing |
| `voice.py` | Text-to-speech and speech-to-text |
| `reminders.py` | Natural-language reminder parsing, scheduling, audio alerts |
| `app_launcher.py` | Discovers and launches installed apps, including Store apps |
| `tasks.py` | Intent matching for open/reminder/memory commands; executes action tags |
| `translate_utils.py` | Tamil ↔ English translation and language detection |
| `ollama_utils.py` | Starts Ollama if it isn't running; lists installed models |
| `ui.py` | Chat window with mic and speaker controls |
| `panels.py` | Settings and Profile windows |
| `theme.py` | Shared colours |
| `main.py` | Entry point |

Most modules run standalone for debugging — `python reminders.py`,
`python app_launcher.py`, `python voice.py`, `python tasks.py`,
`python profile.py`, `python settings.py`, `python llm.py`, `python brain.py`.

The prompt is assembled fresh on every turn from three pieces — personality,
base rules, and your profile — so switching persona or editing a fact takes
effect on the very next reply. `config.BASE_RULES` (language routing, output
formatting, action tags) is kept separate from the personality text on purpose:
rewriting a personality can't accidentally break Tamil handling.

## Rename it

Change `ASSISTANT_NAME` in `config.py` — the window title and its
self-introduction both update automatically.
