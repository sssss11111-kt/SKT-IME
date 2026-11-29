#include "skt_personal_filter.h"

#include <algorithm>
#include <array>
#include <charconv>
#include <chrono>
#include <cstdlib>
#include <deque>
#include <filesystem>
#include <fstream>
#include <memory>
#include <mutex>
#include <optional>
#include <sstream>
#include <string>
#include <unordered_map>
#include <utility>

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

#include <rime/context.h>
#include <rime/engine.h>
#include <rime/key_event.h>
#include <rime/processor.h>
#include <rime/registry.h>
#include <rime_api.h>

namespace skt_ime {
namespace {

class ScoredTranslation : public rime::Translation {
 public:
  ScoredTranslation(rime::an<rime::Translation> source,
                    PersonalScoreProvider::Scorer score)
      : source_(std::move(source)), score_(std::move(score)) {
    set_exhausted(source_->exhausted());
  }

  bool Next() override {
    FillWindow();
    if (cache_.empty())
      return false;
    cache_.pop_front();
    set_exhausted(cache_.empty() && source_->exhausted());
    return true;
  }

  rime::an<rime::Candidate> Peek() override {
    FillWindow();
    return cache_.empty() ? nullptr : cache_.front();
  }

 private:
  void FillWindow() {
    if (exhausted() || !cache_.empty())
      return;
    constexpr size_t kWindow = 32;
    while (!source_->exhausted() && cache_.size() < kWindow) {
      auto candidate = source_->Peek();
      if (candidate)
        cache_.push_back(std::move(candidate));
      if (!source_->Next())
        break;
    }
    std::stable_sort(cache_.begin(), cache_.end(),
                     [this](const auto& left, const auto& right) {
                       return score_(*left) > score_(*right);
                     });
    set_exhausted(cache_.empty());
  }

  rime::an<rime::Translation> source_;
  std::deque<rime::an<rime::Candidate>> cache_;
  PersonalScoreProvider::Scorer score_;
};

}  // namespace

rime::an<rime::Translation> PersonalFilter::Apply(
    rime::an<rime::Translation> translation,
    rime::CandidateList*) {
  if (!provider_ || !translation || !engine_ || !engine_->context())
    return translation;
  return rime::New<ScoredTranslation>(
      std::move(translation), provider_->ScorerFor(*engine_->context()));
}

}  // namespace skt_ime

namespace {

class SktKeyProcessor : public rime::Processor {
 public:
  using Processor::Processor;

  rime::ProcessResult ProcessKeyEvent(const rime::KeyEvent& key) override {
    auto* context = engine_->context();
    const auto code = key.keycode();
    const bool has_other_modifier = key.ctrl() || key.shift() || key.super();
    if (code == XK_Alt_L || code == XK_Alt_R) {
      if (!key.release()) {
        if (!alt_key_) {
          alt_key_ = code;
          alt_chord_ = has_other_modifier;
        } else if (alt_key_ != code || has_other_modifier) {
          alt_chord_ = true;
        }
      } else if (alt_key_ == code) {
        alt_key_ = 0;
        if (!alt_chord_ && !has_other_modifier) {
          context->set_option("full_shape", !context->get_option("full_shape"));
          return rime::kAccepted;
        }
      }
      return rime::kNoop;
    }

    if (key.release())
      return rime::kNoop;
    if (alt_key_)
      alt_chord_ = true;
    if ((code != '[' && code != ']') || has_other_modifier || key.alt())
      return rime::kNoop;

    if (context->IsComposing())
      context->Commit();
    // CommitText applies the full-shape formatter. These two keys stay ASCII.
    engine_->sink()(std::string(1, static_cast<char>(code)));
    return rime::kAccepted;
  }

 private:
  int alt_key_ = 0;
  bool alt_chord_ = false;
};

class SnapshotScoreProvider : public skt_ime::PersonalScoreProvider {
 public:
  Scorer ScorerFor(const rime::Context& context) override {
    auto counts = Snapshot();
    auto prefix = context.commit_history().latest_text() + "\t";
    return [counts = std::move(counts), prefix = std::move(prefix)](
               const rime::Candidate& candidate) {
      const auto term = candidate.text();
      auto count = counts->find(prefix + term);
      if (count == counts->end() && prefix != "\t")
        count = counts->find("\t" + term);
      return candidate.quality() +
             (count == counts->end() ? 0.0 : 0.5 * count->second);
    };
  }

 private:
  using Counts = std::unordered_map<std::string, int>;
  using Clock = std::chrono::steady_clock;

  static std::filesystem::path SnapshotPath() {
#ifdef _WIN32
    if (const wchar_t* override_path = _wgetenv(L"SKT_IME_PREFS_SNAPSHOT")) {
      if (*override_path)
        return std::filesystem::path(override_path);
    }
#else
    if (const char* override_path = std::getenv("SKT_IME_PREFS_SNAPSHOT")) {
      if (*override_path)
        return std::filesystem::u8path(override_path);
    }
#endif
    std::array<char, 32768> dir{};
    rime_get_api()->get_user_data_dir_s(dir.data(), dir.size());
    return dir[0] ? std::filesystem::u8path(dir.data()) / "skt_ime_preferences.tsv"
                  : std::filesystem::path{};
  }

  static std::optional<std::string> ReadSnapshot(const std::filesystem::path& path) {
#ifdef _WIN32
    // The producer atomically replaces this path. Allow renames while reading.
    const auto file = CreateFileW(path.c_str(), GENERIC_READ,
                                  FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                                  nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE)
      return std::nullopt;
    const std::unique_ptr<void, decltype(&CloseHandle)> close(file, CloseHandle);
    std::string content;
    std::array<char, 8192> buffer;
    DWORD read = 0;
    do {
      if (!ReadFile(file, buffer.data(), static_cast<DWORD>(buffer.size()), &read, nullptr))
        return std::nullopt;
      content.append(buffer.data(), read);
    } while (read);
    return content;
#else
    std::ifstream file(path, std::ios::binary);
    if (!file)
      return std::nullopt;
    std::ostringstream content;
    content << file.rdbuf();
    if (file.bad() || content.bad())
      return std::nullopt;
    return content.str();
#endif
  }

  std::shared_ptr<const Counts> Snapshot() {
    std::lock_guard<std::mutex> lock(mutex_);
    const auto now = Clock::now();
    if (now < next_check_)
      return counts_;
    next_check_ = now + std::chrono::milliseconds(250);

    const auto path = SnapshotPath();
    std::error_code error;
    if (path.empty() || !std::filesystem::exists(path, error)) {
      if (!error && !path_.empty()) {
        counts_ = std::make_shared<Counts>();
        path_.clear();
      }
      return counts_;
    }
    const auto modified = std::filesystem::last_write_time(path, error);
    if (error)
      return counts_;
    const auto size = std::filesystem::file_size(path, error);
    if (error || (path == path_ && modified == modified_ && size == size_ &&
                  now < next_reread_))
      return counts_;

    const auto data = ReadSnapshot(path);
    if (!data)
      return counts_;
    std::istringstream input(*data);
    auto updated = std::make_shared<Counts>();
    std::string line;
    while (std::getline(input, line)) {
      if (!line.empty() && line.back() == '\r')
        line.pop_back();
      std::istringstream fields(line);
      std::string context, term, count;
      if (std::getline(fields, context, '\t') &&
          std::getline(fields, term, '\t') &&
          std::getline(fields, count)) {
        int value = 0;
        const auto end = count.data() + count.size();
        auto result = std::from_chars(count.data(), end, value);
        if (result.ec == std::errc() && result.ptr == end && value > 0)
          (*updated)[context + "\t" + term] = value;
      }
    }
    counts_ = std::move(updated);
    path_ = path;
    modified_ = modified;
    size_ = size;
    // Detect replacements even on filesystems with coarse timestamps.
    next_reread_ = now + std::chrono::seconds(5);
    return counts_;
  }

  std::mutex mutex_;
  std::shared_ptr<const Counts> counts_ = std::make_shared<Counts>();
  std::filesystem::path path_;
  std::filesystem::file_time_type modified_;
  std::uintmax_t size_ = 0;
  Clock::time_point next_check_{};
  Clock::time_point next_reread_{};
};

class PersonalFilterComponent : public rime::Filter::Component {
 public:
  rime::Filter* Create(const rime::Ticket& ticket) override {
    return new skt_ime::PersonalFilter(ticket, &provider_);
  }

 private:
  SnapshotScoreProvider provider_;
};

void rime_skt_ime_initialize() {
  rime::Registry::instance().Register(
      "skt_ime_keys", new rime::Component<SktKeyProcessor>);
  rime::Registry::instance().Register(
      "skt_personal_filter", new PersonalFilterComponent);
}

void rime_skt_ime_finalize() {}

}  // namespace

RIME_REGISTER_MODULE(skt_ime)
