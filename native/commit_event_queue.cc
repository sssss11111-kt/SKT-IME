#include "commit_event_queue.h"

namespace skt_ime {

void CommitEventQueue::Push(std::string text) {
  if (text.empty())
    return;
  std::lock_guard<std::mutex> lock(mutex_);
  events_.push_back(std::move(text));
}

bool CommitEventQueue::TryPop(std::string* text) {
  if (!text)
    return false;
  std::lock_guard<std::mutex> lock(mutex_);
  if (events_.empty())
    return false;
  *text = std::move(events_.front());
  events_.pop_front();
  return true;
}

size_t CommitEventQueue::size() const {
  std::lock_guard<std::mutex> lock(mutex_);
  return events_.size();
}

}  // namespace skt_ime
