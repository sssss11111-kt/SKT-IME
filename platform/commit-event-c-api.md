# C ABI for platform frontends

The shared native library exports two functions.

```c
void skt_commit_event_push(const char* utf8_text);
int skt_commit_event_pop(char* buffer, unsigned long buffer_size);
```

Weasel can call `skt_commit_event_push(commit.c_str())` after its existing
`get_commit` handling. Squirrel can call the same function from the Swift/C
bridge after copying `RimeCommit.text`. A background worker repeatedly calls
`skt_commit_event_pop`, segments confirmed text, and sends aggregate terms to
the local service.
