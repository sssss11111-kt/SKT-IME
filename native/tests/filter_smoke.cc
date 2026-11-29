#include <dlfcn.h>
#include <cstdlib>
#include <fstream>
#include <iostream>

#include <rime/candidate.h>
#include <rime/context.h>
#include <rime/engine.h>
#include <rime/filter.h>
#include <rime/module.h>
#include <rime/setup.h>
#include <rime/service.h>
#include <rime/translation.h>

int main() {
  std::ofstream("/tmp/skt-prefs.tsv") << "哪里\t哪里\t10\n";
  setenv("SKT_IME_PREFS_SNAPSHOT", "/tmp/skt-prefs.tsv", 1);
  void* plugin = dlopen("work/librime/build/lib/rime-plugins/librime-skt_ime.dylib", RTLD_NOW | RTLD_GLOBAL);
  if (!plugin)
    return 2;
  rime::LoadModules(rime::kDefaultModules);
  rime::Service::instance().StartService();
  auto* engine = rime::Engine::Create();
  rime::Ticket ticket(engine);
  auto* component = rime::Filter::Require("skt_personal_filter");
  if (!component)
    return 3;
  auto filter = component->Create(ticket);
  engine->context()->commit_history().Push({"phrase", "哪里"});
  auto source = rime::New<rime::FifoTranslation>();
  source->Append(rime::New<rime::SimpleCandidate>("x", 0, 1, "那里"));
  source->Append(rime::New<rime::SimpleCandidate>("x", 0, 1, "哪里"));
  auto result = filter->Apply(source, nullptr);
  auto first = result->Peek();
  if (!first)
    return 4;
  std::cout << first->text() << "\n";
  return first->text() == "哪里" ? 0 : 1;
}
