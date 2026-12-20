<p align="center">
  <img src="assets/logo.svg" alt="Morpheus mark: a cream moon cub asleep in a striped periwinkle nightcap, a gold star hanging from the tip" width="128">
</p>

<h1 align="center">Morpheus</h1>

<p align="center"><b>Hermes re-reads your conversations once a day and asks before it remembers anything.</b></p>

<p align="center">
  <a href="https://github.com/Rayhanson-Git/hermes-morpheus/actions/workflows/ci.yml"><img src="https://github.com/Rayhanson-Git/hermes-morpheus/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/dynamic/yaml?url=https%3A%2F%2Fraw.githubusercontent.com%2FRayhanson-Git%2Fhermes-morpheus%2Fmain%2Fplugin.yaml&query=%24.version&label=version&color=7B7BF5" alt="Version">
  <img src="https://img.shields.io/badge/Hermes%20Agent-plugin-2B2D6E" alt="A Hermes Agent plugin">
  <img src="https://img.shields.io/badge/surfaces-desktop%20%7C%20terminal%20%7C%20chat-2B2D6E" alt="Desktop page, terminal and chat commands">
  <img src="https://img.shields.io/badge/saves-only%20on%20your%20yes-2B2D6E" alt="Saves only when you approve">
  <img src="https://img.shields.io/badge/sends%20to-your%20own%20model-2B2D6E" alt="Sends text only to the model you already use">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-0F1020" alt="MIT licence"></a>
</p>

<p align="center">
  <a href="#the-page">The page</a> ·
  <a href="#how-a-fact-is-found">How a fact is found</a> ·
  <a href="#install">Install</a> ·
  <a href="#updates">Updates</a> ·
  <a href="#commands">Commands</a> ·
  <a href="#settings">Settings</a> ·
  <a href="#what-it-touches">Privacy</a> ·
  <a href="#remove">Remove</a> ·
  <a href="#licence">Licence</a>
</p>

![Morpheus banner: the moon cub holds a star out toward a To review card with one suggested fact, the sentence it came from and its date, and Save and Skip buttons](assets/banner.svg)

## Why Morpheus

[Hermes Agent](https://github.com/NousResearch/hermes-agent) saves to its memory while you talk. A fact you state outright usually gets saved. One you mention in passing, in the middle of a question about something else, often doesn't, and a week later you are explaining it again.

Morpheus goes back over your recent conversations while Hermes is idle and picks out the few statements that will still matter in a month. It writes none of them to memory. Each one is shown with the sentence you wrote and the date you wrote it, and it waits for you:

- Save puts it into Hermes's built-in memory, through Hermes's own `memory` tool.
- Skip sets it aside. It is kept and never proposed again.
- Undo takes a saved fact back out of memory.

It is a plugin for Hermes 1.0.8 or later. It runs in Hermes Desktop, in the terminal and in chat.

## The page

![The moon cub's six moods: Off, Resting, Reviewing, Something for you, Saving, Needs a look](assets/moods.svg)

Morpheus adds a page to Hermes Desktop with its own button in the left rail. The moon cub at the top is the status display. Its mood is read from what Morpheus is doing, every few seconds:

| The cub | What it means |
| --- | --- |
| Off | The daily review is switched off. Morpheus runs only when you press Review now. |
| Resting | Nothing needs you. Morpheus reviews at most once a day, after Hermes has been quiet for two hours. |
| Reviewing | It is reading your recent conversations. |
| Something for you | At least one fact is waiting for Save or Skip. |
| Saving | A save or an undo is on its way to memory. |
| Needs a look | A save or an undo has not landed after ten minutes. The item offers Try again. |

![The Morpheus page in Hermes Desktop: the moon cub above a card with the daily-review switch, the four stage dots, a Review now button and two memory meters, then the To review list with two facts and their dated quotes](assets/page.png)

The facts in the screenshot are made-up examples. Under the cub:

- A switch for the daily review, and a Review now button.
- Four dots for the stages of a review: Read, Find, Your call, Save.
- Two meters showing how full Hermes's two memory files are, so you know there is room before you save.
- Four lists: To review, In progress, Saved by Morpheus and Set aside. Every item shows the fact, your quote and its date. An item that was set aside can still be saved later.

## How a fact is found

1. Morpheus reads what you and Hermes said since its last review, and never further back than seven days. It reads conversations only, including chats you have archived. Sessions that Hermes marks as automated are left out: scheduled jobs, one-shot prompts from scripts, webhooks, and sub-agent tasks.
2. The text is passed through Hermes's secret scrubber and sent to the model you already use in Hermes, fenced and labelled as untrusted data. The model is asked for lasting facts only, each with the exact words you used. The prompt tells it that returning nothing is a good answer.
3. The model's answer is not trusted. Code checks every candidate, and one is dropped unless every one of these holds:
   - Each quote is found word for word in a message you wrote. Hermes's replies never count as evidence.
   - The quote is at least 12 characters long, and the fact shares its main words with the quote.
   - The fact is not worded as an order to the assistant ("must always run", "without asking").
   - Neither the fact nor a quote looks like a password, key, code or token, and the fact carries no link or markup.
   - It is not a chat line copied out whole.
   - It is not already in memory, and was not proposed before. A fact you skipped stays skipped.
4. At most five are shown per day. The rest wait for a later day. A fact you said on more than one day is shown first.

Saving is checked the same way. Morpheus schedules one short Hermes turn that may use only the `memory` tool, so Hermes's own scan and size limits apply. It then reads the memory file to confirm the fact is there before calling it saved. If memory is full, the fact stays waiting and the page says so. Undo never removes an entry Morpheus did not write.

## Install

```bash
hermes plugins install Rayhanson-Git/hermes-morpheus --enable
```

Hermes notes that the source is not from its catalog yet and runs its own security scan before installing. Then restart the gateway once, so the page's backend and the daily review load:

```bash
hermes gateway restart
```

In Hermes Desktop, open Hermes Market, go to Installed and switch Morpheus on. Its button appears in the left rail.

Check it from a terminal:

```bash
hermes morpheus status
```

## Updates

Updates come through Hermes's own plugin updater. Hermes checks this repository about once a day and applies a new release by itself; that is its default (`plugins.auto_apply`). To update now:

```bash
hermes plugins update morpheus
```

Each release raises `version` in `plugin.yaml` and is described in [CHANGELOG.md](CHANGELOG.md). Your settings and the proposal list, including what you set aside, live outside the plugin folder and are kept. The daily review and the page's backend use the new code after the next gateway restart, and Hermes Desktop refreshes the page when it restarts or when you press Rescan in Hermes Market.

## Commands

| Terminal | Chat | What it does |
| --- | --- | --- |
| `hermes morpheus status` | `/morpheus status` | What is waiting, in progress, saved and set aside, each with its id. |
| `hermes morpheus run` | | Review recent conversations now. |
| `hermes morpheus save <id>` | `/morpheus save <id>` | Save a fact to memory. Also brings back one that was set aside or undone. |
| `hermes morpheus skip <id>` | `/morpheus skip <id>` | Set a fact aside. |
| `hermes morpheus undo <id>` | `/morpheus undo <id>` | Take a saved fact out of memory. |

A review can take longer than a chat command is allowed to run, so there is no `/morpheus run`. Use the terminal or the page's Review now button.

## Settings

| Setting | Default | What it does |
| --- | --- | --- |
| `enabled` | on | Review conversations once a day. When off, Morpheus runs only when you start it. |
| `max_per_night` | 5 | The most facts shown per day. The rest wait. |

The switch on the page sets `enabled`. Both can be set with `hermes plugins config morpheus`.

The daily review needs the Hermes gateway to be running. It starts at most once a day, after Hermes has had no activity for two hours, which for most people is overnight.

## What it touches

| | |
| --- | --- |
| Reads | Your conversation history through Hermes's read-only session reader, Hermes's two memory files, and the memory size limits in Hermes's config. |
| Writes | Its own SQLite file in Hermes's `plugin-data/morpheus/` folder, its two settings, and one one-time entry in Hermes's schedule for each save or undo. Memory itself is written only by Hermes's `memory` tool, inside that scheduled turn. |
| Sends | Recent conversation text, scrubbed, to the model you already use in Hermes, once per review (a long day is split into several calls). Each save or undo is one more short turn on that model. This uses your model's quota like any other Hermes turn. |
| Does not | Contact any other service, collect telemetry, run shell commands, start a background process of its own, or store credentials. |
| Never deletes | A skipped or undone fact moves to Set aside and can be saved again. |

## Limits

- Morpheus saves to Hermes's built-in memory only. Other memory plugins are not written to.
- The model prompt is in English, and Morpheus has only been run end to end on English conversations.
- If Hermes is set to hold memory writes for approval (`memory.write_approval`), a save waits in Hermes's pending list until you approve it there with `/memory approve`.
- If no gateway is running when you press Save, Hermes drops the scheduled turn after two minutes. The item offers Try again after ten minutes.
- Each save or undo leaves a finished one-time entry in `hermes cron list`. Hermes has no published call for a plugin to remove it.

## Remove

```bash
hermes plugins remove morpheus
```

This removes the plugin and its settings. Facts you saved stay in Hermes's memory. Morpheus's own list stays in `plugin-data/morpheus/` inside your Hermes home until you delete that folder.

## Development

```bash
python3 -m unittest discover -s tests
```

The tests use made-up conversations and need no Hermes install. To try a checkout in a Hermes home, link it into `plugins/` and enable it:

```bash
ln -s "$PWD" ~/.hermes/plugins/morpheus
```

```bash
hermes plugins enable morpheus
```

- `hermes plugins validate .` runs the checks the Hermes catalog runs.
- The moon cub is drawn in `design/avatars/C-moon-cub.html`. After editing it, run `python3 design/avatars/embed_avatar.py` to copy it into `desktop/plugin.js`, and `python3 design/build_art.py` to rebuild the banner and the moods strip.
- `hermes morpheus dry-run --corpus DIR --out FILE` writes what Morpheus would propose from exported chats and saves nothing. `python3 -m evals.grade` scores that file against labelled cases.

## Credits

Morpheus is new code. Several of its ideas come from other MIT-licensed Hermes projects:

- [wake](https://github.com/tdotlab/wake): reading history read-only, and checking citations in code.
- [hermes-oneiros](https://github.com/noblebrown-69/hermes-oneiros): a review list, receipts and undo.
- [hermes-dreaming](https://github.com/itpartypattaya/hermes-dreaming): screening chat text before it is stored.
- [nexus-memory](https://github.com/Neboy72/nexus-memory): only what the user said counts, and nothing is deleted.
- [hermes-idea-board](https://github.com/bmanturner/hermes-idea-board): treating chat text as untrusted data.

## Licence

MIT. See [LICENSE](LICENSE).
