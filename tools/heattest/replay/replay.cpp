// Runs the real controller on recorded readings, for tools/heatlog.py. Reads lines
// on stdin and writes one line per step:
//   reset             a power-on: the controller's state is lost
//   set NAME VALUE    a setting, as pi_config_fields() names it
//   step CLOCK TEMP TARGET ECO MAX TOP   TEMP nan for a failed reading
//   fields            prints the settings' names, in their order
//   config            prints every setting and its value
#include "PiController.h"
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <type_traits>

int main()
{
  PiState state = {};
  PiConfig c;
  char word[32];
  while (scanf("%31s", word) == 1)
  {
    if (!strcmp(word, "reset"))
      state = {};
    else if (!strcmp(word, "set"))
    {
      char name[32];
      double value;
      bool found = false;
      if (scanf("%31s %lf", name, &value) != 2)
        return 1;
      pi_config_fields(c, [&](const char *n, auto &field) {
        using T = std::remove_reference_t<decltype(field)>;
        if (strcmp(n, name))
          return;
        field = std::is_floating_point<T>::value ? (T)value : (T)llround(value);
        found = true;
      });
      if (!found)
      {
        fprintf(stderr, "replay: no setting %s\n", name);
        return 1;
      }
    }
    else if (!strcmp(word, "fields"))
      pi_config_fields(c, [](const char *n, auto) { printf("%s\n", n); });
    else if (!strcmp(word, "config"))
      pi_config_fields(c, [](const char *n, auto v) { printf("%s %.9g\n", n, (double)v); });
    else if (!strcmp(word, "step"))
    {
      long long now;
      float temp;
      HeatTargets t;
      if (scanf("%lld %f %f %f %f %f", &now, &temp, &t.target_c, &t.eco_c, &t.max_c, &t.top_c) != 6)
        return 1;
      const bool ok = !isnan(temp);
      const HeatRequest r = PiController(state, c).step(now, {ok, ok ? temp : 0}, t);
      printf("%d %d %d %d %.6f\n", r.demand == HeatDemand::On, state.cycle_start_s == now, state.on_s, state.stalled,
             state.integral);
    }
    else
      return 1;
  }
}
