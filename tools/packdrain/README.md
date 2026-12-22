# packdrain

Runs a LiPo pack down to about 3.7 V at rest, for bench tests that need a cell at
that level. For a bare FireBeetle 2 ESP32-E with nothing else on it.

```bash
cd tools/packdrain
~/.platformio/penv/bin/pio run -e packdrain -t upload   # pack disconnected
~/.platformio/penv/bin/pio run -e idle -t upload        # afterwards: sleeps for good
```

1. Flash, unplug USB, check the pack's polarity, connect the pack. With USB in, the
   charger refills it.
2. The LED is on while it works, through the rests too. One short flash a second
   means done: disconnect the pack and check it with a DMM. Left connected, it
   goes dark and sleeps at 3.5 V (not tested).
3. Flash `idle`. A board left with `packdrain` drains any pack connected to it.

Do not leave it unattended. The voltage under load drops below the target before the
pack is done, as only the voltage at rest counts. Disconnect the pack if it reads
under 3.5 V.

For a faster drain, connect 100 Ω, no less, from D2 to GND and from D3 to GND.

One run, 2026-12-22, no resistors, capacity of the pack not recorded: 4.070 V under
load at 16:21, 3.708 V disconnected once it had finished, shortly before 18:08.
