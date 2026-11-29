# SKT-IME commit event contract

The Windows and macOS bridges send confirmed text to the local learning service
with `POST /learning/commit` and a UTF-8 JSON body containing a `text` field.
The service segments the text and stores aggregate statistics.

## Windows (Weasel)

The TSF insertion edit session queues the text after `ITfRange::SetText`
succeeds. One background callback drains up to 64 waiting events in order per
host process. The callback holds a DLL reference until it returns. WinHTTP
connects directly to loopback with bounded timeouts and disables redirects.
Queue overflow, a stopped service and transport failures drop learning events.

The bridge defaults to `127.0.0.1:8765`. To use another port, give the local
service `--port PORT` and set `SKT_IME_LEARNING_PORT=PORT` in the environment
inherited by the applications hosting TSF. Restart those applications after
changing the environment. The WinHTTP bridge links directly into WeaselTSF.

## macOS (Squirrel)

Squirrel collects the confirmed Rime commit in
`SquirrelInputController.rimeConsumeCommittedText()`. Its bridge resolves the
optional native plugin symbol at runtime and sends the text asynchronously
using URLSession. The reference bridge is
`platform/macos/SKTCommitEventBridge.swift`.
