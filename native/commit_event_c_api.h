#pragma once

#ifdef __cplusplus
extern "C" {
#endif

void skt_commit_event_push(const char* utf8_text);
int skt_commit_event_pop(char* buffer, unsigned long buffer_size);

#ifdef __cplusplus
}
#endif
