#pragma once
#include <stdio.h>

// Minimal checks. A failure prints and the run goes on, so one run shows all of
// them; main() returns the count.
extern int g_checks, g_failures;
extern const char *g_case;

#define CASE(name) g_case = name
#define CHECK(cond, ...)                                              \
  do                                                                  \
  {                                                                   \
    g_checks++;                                                       \
    if (!(cond))                                                      \
    {                                                                 \
      g_failures++;                                                   \
      printf("FAIL %s:%d [%s] %s  ", __FILE__, __LINE__, g_case, #cond); \
      printf("" __VA_ARGS__);                                         \
      printf("\n");                                                   \
    }                                                                 \
  } while (0)

void test_airtime();
void test_x2d_frame();
void test_controller();
void test_link();
void test_radio();
void test_loop();
void test_schedule();
void test_log();
void test_history();
void test_panel();
