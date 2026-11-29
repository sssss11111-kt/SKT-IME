#pragma once

#if defined(_WIN32) && defined(SKT_IME_BUILD_PLUGIN)
#define SKT_IME_COMMIT_EXPORT __declspec(dllexport)
#else
#define SKT_IME_COMMIT_EXPORT
#endif

#ifdef __cplusplus
extern "C" {
#endif

SKT_IME_COMMIT_EXPORT void skt_commit_event_push(const char* utf8_text);
SKT_IME_COMMIT_EXPORT int skt_commit_event_pop(char* buffer,
                                              unsigned long buffer_size);

#ifdef __cplusplus
}
#endif

#undef SKT_IME_COMMIT_EXPORT
