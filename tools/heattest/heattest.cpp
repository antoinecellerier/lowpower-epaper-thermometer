#include "heattest.h"

int g_checks, g_failures;
const char *g_case = "";

int main()
{
  const struct
  {
    const char *name;
    void (*run)();
  } groups[] = {
      {"airtime", test_airtime}, {"x2d frame", test_x2d_frame}, {"controller", test_controller},
      {"link", test_link},       {"radio", test_radio},         {"loop", test_loop},
      {"schedule", test_schedule},
      {"log", test_log},
      {"history", test_history},
      {"panel", test_panel},
  };
  for (const auto &g : groups)
  {
    const int checks = g_checks, failures = g_failures;
    g.run();
    printf("%-10s %5d checks, %d failed\n", g.name, g_checks - checks, g_failures - failures);
  }
  printf(g_failures ? "FAILED\n" : "all passed\n");
  return g_failures ? 1 : 0;
}
