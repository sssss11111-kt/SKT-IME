#include "skt_personal_filter.h"

#include <algorithm>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

#include <rime/context.h>
#include <rime/engine.h>
#include <rime/registry.h>
#include <rime_api.h>

namespace skt_ime {
namespace {

class ScoredTranslation : public rime::PrefetchTranslation {
 public:
  ScoredTranslation(rime::an<rime::Translation> source,
                    const PersonalScoreProvider* provider,
                    const rime::Context* context)
      : PrefetchTranslation(source), provider_(provider), context_(context) {}

 protected:
  bool Replenish() override {
    constexpr size_t kWindow = 32;
    std::vector<rime::an<rime::Candidate>> window;
    while (!translation_->exhausted() && window.size() < kWindow) {
      auto candidate = translation_->Peek();
      if (candidate)
        window.push_back(candidate);
      translation_->Next();
    }
    std::stable_sort(window.begin(), window.end(), [this](const auto& left,
                                                          const auto& right) {
      return provider_->Score(*left, *context_) >
             provider_->Score(*right, *context_);
    });
    for (auto& candidate : window)
      cache_.push_back(candidate);
    return !cache_.empty();
  }

 private:
  const PersonalScoreProvider* provider_;
  const rime::Context* context_;
};

}  // namespace

rime::an<rime::Translation> PersonalFilter::Apply(
    rime::an<rime::Translation> translation,
    rime::CandidateList*) {
  if (!provider_ || !translation || !engine_ || !engine_->context())
    return translation;
  return rime::New<ScoredTranslation>(translation, provider_, engine_->context());
}

}  // namespace skt_ime

namespace {

class SnapshotScoreProvider : public skt_ime::PersonalScoreProvider {
 public:
  SnapshotScoreProvider() { Load(); }

  double Score(const rime::Candidate& candidate,
               const rime::Context& context) const override {
    const std::string key = context.commit_history().latest_text() + "\t" + candidate.text();
    auto it = counts_.find(key);
    const double personal = it == counts_.end() ? 0.0 : static_cast<double>(it->second);
    return candidate.quality() + 0.5 * personal;
  }

 private:
  void Load() {
    const char* path = std::getenv("SKT_IME_PREFS_SNAPSHOT");
    if (!path)
      return;
    std::ifstream input(path);
    std::string line;
    while (std::getline(input, line)) {
      std::istringstream fields(line);
      std::string context, term, count;
      if (std::getline(fields, context, '\t') &&
          std::getline(fields, term, '\t') &&
          std::getline(fields, count)) {
        try {
          counts_[context + "\t" + term] = std::stoi(count);
        } catch (...) {
          continue;
        }
      }
    }
  }

  std::unordered_map<std::string, int> counts_;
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
      "skt_personal_filter", new PersonalFilterComponent);
}

void rime_skt_ime_finalize() {}

}  // namespace

RIME_REGISTER_MODULE(skt_ime)
