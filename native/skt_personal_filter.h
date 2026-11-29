#pragma once

// Phase 1 integration boundary. The implementation must be compiled against
// the pinned librime headers on each platform before it is enabled in a schema.

#include <rime/filter.h>
#include <rime/translation.h>
#include <rime/context.h>

namespace skt_ime {

class PersonalScoreProvider {
 public:
  virtual ~PersonalScoreProvider() = default;
  virtual double Score(const rime::Candidate& candidate,
                       const rime::Context& context) const = 0;
};

class PersonalFilter : public rime::Filter {
 public:
  explicit PersonalFilter(const rime::Ticket& ticket,
                          PersonalScoreProvider* provider)
      : rime::Filter(ticket), provider_(provider) {}

  rime::an<rime::Translation> Apply(rime::an<rime::Translation> translation,
                                    rime::CandidateList* candidates) override;

 private:
  PersonalScoreProvider* provider_;
};

}  // namespace skt_ime
