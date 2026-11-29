#include "commit_event_c_api.h"

#include <cstring>
#include <string>

#include "commit_event_queue.h"

namespace {
skt_ime::CommitEventQueue& queue() {
  static skt_ime::CommitEventQueue instance;
  return instance;
}
}

extern "C" void skt_commit_event_push(const char* utf8_text) {
  if (utf8_text)
    queue().Push(utf8_text);
}

extern "C" int skt_commit_event_pop(char* buffer, unsigned long buffer_size) {
  if (!buffer || buffer_size == 0)
    return 0;
  std::string event;
  if (!queue().TryPop(&event) || event.size() + 1 > buffer_size)
    return 0;
  std::memcpy(buffer, event.data(), event.size());
  buffer[event.size()] = '\0';
  return 1;
}
