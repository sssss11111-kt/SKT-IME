#include <rime/key_table.h>
#include <rime_api.h>

#include <chrono>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <thread>

namespace {

bool Check(bool condition, const char* description) {
  if (!condition)
    std::cerr << description << '\n';
  return condition;
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 3)
    return 2;
  const auto snapshot = std::filesystem::u8path(argv[2]) / "skt_ime_preferences.tsv";
  if (std::filesystem::exists(snapshot)) {
    std::cerr << "Use a fresh test user data directory without a preference snapshot\n";
    return 2;
  }
  auto* api = rime_get_api();
  RIME_STRUCT(RimeTraits, traits);
  traits.app_name = "rime.skt.windows.smoke";
  traits.shared_data_dir = argv[1];
  traits.user_data_dir = argv[2];
  api->setup(&traits);
  api->initialize(&traits);
  api->start_maintenance(True);
  api->join_maintenance_thread();
  const auto session = api->create_session();
  if (!session || !api->select_schema(session, "luna_pinyin"))
    return 3;

  const auto press = [&](int code, int mask = 0) {
    return api->process_key(session, code, mask);
  };
  const auto output = [&](int code) {
    api->clear_composition(session);
    RIME_STRUCT(RimeCommit, commit);
    if (api->get_commit(session, &commit))
      api->free_commit(&commit);
    if (!press(code))
      return std::string(1, static_cast<char>(code));
    if (!api->get_commit(session, &commit)) {
      api->commit_composition(session);
      if (!api->get_commit(session, &commit))
        return std::string{};
    }
    const std::string result = commit.text;
    api->free_commit(&commit);
    return result;
  };

  bool passed = Check(api->find_module("skt_ime"), "SKT-IME plugin was not loaded");
  for (bool ascii : {false, true}) {
    api->set_option(session, "ascii_mode", ascii);
    api->set_option(session, "full_shape", false);
    press(XK_Alt_L, kAltMask);
    press(XK_Alt_L, kReleaseMask | kAltMask);
    passed &= Check(api->get_option(session, "full_shape"), "left Alt did not enable full shape");
    passed &= Check(output('[') == "[" && output(']') == "]", "full-shape brackets changed");
    passed &= Check(output(',') == u8"，" && output('.') == (ascii ? u8"．" : u8"。"),
                    "full-shape comma/period did not match");
    passed &= Check(output('(') == u8"（" && output(')') == u8"）" &&
                    output(':') == u8"：" && output(';') == u8"；" &&
                    output('?') == u8"？" && output('!') == u8"！",
                    "full-shape punctuation did not match");
    press(XK_Alt_R, kAltMask);
    press(XK_Alt_R, kReleaseMask);
    passed &= Check(!api->get_option(session, "full_shape"), "right Alt did not disable full shape");
    passed &= Check(output('[') == "[" && output(']') == "]", "half-shape brackets changed");
    for (char symbol : std::string(",.():;?!"))
      passed &= Check(output(symbol) == std::string(1, symbol), "half-shape punctuation changed");
    press(XK_Alt_L, kAltMask);
    passed &= Check(!press('a', kAltMask), "Alt shortcut was intercepted");
    press('a', kAltMask | kReleaseMask);
    press(XK_Alt_L, kReleaseMask);
    passed &= Check(!api->get_option(session, "full_shape"), "Alt shortcut toggled full shape");
  }

  api->set_option(session, "ascii_mode", false);
  api->simulate_key_sequence(session, "nihao");
  bool found_personal_candidate = false;
  bool found_baseline_candidate = false;
  RimeCandidateListIterator candidates{};
  if (api->candidate_list_begin(session, &candidates)) {
    while (api->candidate_list_next(&candidates)) {
      found_personal_candidate |=
          std::strcmp(candidates.candidate.text, u8"測試私詞藍鯨") == 0;
      found_baseline_candidate |=
          std::strcmp(candidates.candidate.text, u8"你好") == 0;
    }
    api->candidate_list_end(&candidates);
  }
  passed &= Check(found_personal_candidate, "exported personal phrase is missing");
  passed &= Check(found_baseline_candidate, "Luna Pinyin candidate is missing");

  const auto first_two_candidates = [&] {
    api->clear_composition(session);
    api->simulate_key_sequence(session, "ni");
    std::pair<std::string, std::string> result;
    RIME_STRUCT(RimeContext, context);
    if (api->get_context(session, &context)) {
      if (context.menu.num_candidates >= 2) {
        result.first = context.menu.candidates[0].text;
        result.second = context.menu.candidates[1].text;
      }
      api->free_context(&context);
    }
    return result;
  };
  const auto [baseline, alternative] = first_two_candidates();
  passed &= Check(!baseline.empty() && !alternative.empty() && baseline != alternative,
                  "Two baseline candidates are required for the ranking test");
  const auto wait_for_candidate = [&](const std::string& expected) {
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(2);
    do {
      if (first_two_candidates().first == expected)
        return true;
      std::this_thread::sleep_for(std::chrono::milliseconds(50));
    } while (std::chrono::steady_clock::now() < deadline);
    return false;
  };
  const auto replace_snapshot = [&](const std::string& preferred) {
    auto temp = snapshot;
    temp += ".tmp";
    std::ofstream(temp, std::ios::binary) << '\t' << preferred << "\t999999\n";
    std::filesystem::rename(temp, snapshot);
  };
  if (!baseline.empty() && !alternative.empty()) {
    replace_snapshot(alternative);
    passed &= Check(wait_for_candidate(alternative), "Live snapshot did not promote a candidate");
    replace_snapshot(baseline);
    passed &= Check(wait_for_candidate(baseline), "Replacement snapshot was ignored");
    replace_snapshot(alternative);
    passed &= Check(wait_for_candidate(alternative), "Second replacement snapshot was ignored");
    std::filesystem::remove(snapshot);
    passed &= Check(wait_for_candidate(baseline), "Removing snapshot did not restore baseline order");
  }
  api->destroy_session(session);
  api->finalize();
  if (passed)
    std::cout << "SKT-IME Windows Rime schema smoke passed\n";
  return passed ? 0 : 1;
}
