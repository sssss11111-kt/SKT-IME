# SKT-IME commit event contract

Both frontends use the same sequence after every librime update.

1. Call `get_commit(session, &commit)`.
2. If a commit is available, copy the UTF-8 text immediately.
3. Free the Rime commit structure.
4. Push the copied text into `CommitEventQueue`.
5. A background relay segments the confirmed text through `POST /learning/commit`; the service stores only aggregate terms.

The queue is intentionally independent of SQLite, HTTP and API credentials.
It prevents a network or database delay from blocking TSF or InputMethodKit key handling.

Weasel already performs commit extraction in `WeaselTSF/EditSession.cpp`. Squirrel performs it in `SquirrelInputController.rimeConsumeCommittedText()`. The first platform integration should call the queue at those two points.

The macOS bridge reference implementation also sends the confirmed text to the
local service asynchronously. The network request never runs on the input
handling path.

The Weasel bridge uses WinHTTP from a detached worker with the same local
endpoint. A stopped local service therefore leaves normal input handling
available while learning simply skips that commit.

The macOS bridge reference implementation is
`platform/macos/SKTCommitEventBridge.swift`. It resolves the exported symbol
at runtime so Squirrel does not need to link directly against the optional
SKT-IME plugin at build time.
