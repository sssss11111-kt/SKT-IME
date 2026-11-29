#include <rime_api.h>
#include <rime/setup.h>

#include <dlfcn.h>

#include <iostream>

int main(int argc, char** argv) {
  if (argc < 4) return 2;
  if (!dlopen(argv[3], RTLD_NOW | RTLD_GLOBAL)) return 3;
  auto* api = rime_get_api();
  RIME_STRUCT(RimeTraits, traits);
  traits.shared_data_dir = argv[1];
  traits.user_data_dir = argv[2];
  traits.app_name = "skt.schema.smoke";
  traits.modules = const_cast<const char**>(rime::kDefaultModules);
  api->setup(&traits);
  api->initialize(&traits);
  api->start_maintenance(True);
  api->join_maintenance_thread();
  auto session = api->create_session();
  if (!session || !api->select_schema(session, "luna_pinyin") || !api->simulate_key_sequence(session, "nihao")) return 4;
  RIME_STRUCT(RimeContext, context);
  if (!api->get_context(session, &context) || context.menu.num_candidates == 0) return 5;
  std::cout << context.menu.candidates[0].text << "\n";
  api->free_context(&context);
  api->destroy_session(session);
  api->finalize();
  return 0;
}
