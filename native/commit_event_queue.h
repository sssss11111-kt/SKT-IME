#pragma once

#include <deque>
#include <mutex>
#include <string>

namespace skt_ime {

class CommitEventQueue {
 public:
  void Push(std::string text);
  bool TryPop(std::string* text);
  size_t size() const;

 private:
  mutable std::mutex mutex_;
  std::deque<std::string> events_;
};

}  // namespace skt_ime
