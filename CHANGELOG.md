# Changelog

Each release's notes. A release raises `version` in `plugin.yaml` and is merged to `main`; installed copies pick it up through Hermes's own plugin updater (`hermes plugins update morpheus`, or by itself within about a day).

## 0.1.2

- Archived chats are now read. Morpheus used Hermes's default session list, which leaves archived chats out, so a conversation archived before the daily review was never seen. Hidden and child sessions are still left out.

## 0.1.1

- Fixes every review failing on Claude models. Anthropic's API refuses an answer format with an open object, so the model call came back with an error and nothing was proposed. The format is now closed at every level, which OpenAI's strict mode also accepts. Found on a Hermes set to a Claude model; the earlier tests ran on a GPT model.
- When a model call fails, the review's summary names the kind of error and `hermes morpheus status` shows its first line, so a review that keeps failing can be diagnosed.

## 0.1.0

The first public release.

- A daily review, while Hermes is idle, of what you and Hermes said since the last one. Automated sessions (scheduled jobs, one-shot prompts, webhooks, sub-agent tasks) are left out.
- Each proposed fact carries the sentence you wrote and its date. Code drops any candidate whose quote is not found word for word in one of your messages, that reads as an order, that looks like a secret, or that is already known.
- At most five facts per day, the strongest first; the rest wait.
- Save goes through Hermes's own `memory` tool in a one-time scheduled turn and is confirmed against the memory file. Undo takes it back out. Skipped and undone facts are set aside, never deleted.
- A page for Hermes Desktop: a moon cub whose mood follows what Morpheus is doing, a switch for the daily review, a Review now button, two memory meters and the four lists.
- `hermes morpheus` in the terminal and `/morpheus` in chat: `status`, `save`, `skip`, `undo`, and `hermes morpheus run`.
- One review at a time, whoever starts it.
- Needs Hermes 1.0.8 or later, the release this version was run on. Earlier builds of the plugin ran on 1.0.3, 1.0.4 and 1.0.7; the page now uses app features those releases do not have.
