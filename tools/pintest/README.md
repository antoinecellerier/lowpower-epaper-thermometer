# pintest

Tests the pins that rev B reuses, on a rev A board's J5: the radio's chip select on
GPIO8 (a boot strap), its MISO on GPIO16 (the boot ROM's log output), its interrupt
on a wake pin, and the button ladder on GPIO5. Expected results are in
[`REV-B-STATUS.md`](../../hardware/thermometer-c6/REV-B-STATUS.md#pins-that-rev-b-reuses). The
radio never transmits.

Unplug the panel first. Wire with the power off, and one test at a time: both use
pin 7.

```bash
cd tools/pintest
~/.platformio/penv/bin/pio run -e radio -t upload     # or -e buttons
python3 ../devserial.py watch                         # results
```

The board's history archive survives. Afterwards, flash the thermometer again.

## Radio

| J5 pin | RFM69CW |
|---|---|
| 1 GND | GND |
| 2 3V3 | 3.3V |
| 4 GPIO16 | MISO |
| 5 GPIO17 | SCK |
| 7 GPIO5 | MOSI |
| 8 GPIO8 | NSS, and 10k from here to 3V3 |
| 6 GPIO4 | DIO0, **step 4 only, with USB out** |

At each boot the LED gives one long flash if the radio answered, ten fast ones if not.

1. Press RST 20 times, waiting for the flash each time. Read the counts.
2. Unplug and replug USB 20 times, no battery, 3 s apart. Read the counts.
3. Hold BOOT, press RST, let go of BOOT, and flash again. The counts survive.
4. USB out. Add DIO0 to pin 6, then power the board from the battery input. After
   the long flash it sleeps five times. Two slow flashes, repeating: DIO0 woke it the
   last time. Fast flashes: the timer did. Unwire pin 6 before USB goes back in.

The count of power-ups and resets includes the ones that connect USB to read it. To
clear the counts: `printf c > /dev/serial/by-id/*Espressif*`. Each boot also reads the radio 200 times between blocks sent
as the panel's are, 13.3 MHz with DMA: 0 bad is a pass.

In step 4 the radio receives noise, not a real transmission: 64 bytes at 488 bit/s
raise its PayloadReady about a second into the sleep (computed). A `last sleep` near 1000 ms
is a pass, 5000 ms is the timer. `without PayloadReady` means the radio never raised
the line, so the test says nothing about the wake pin.

## Buttons

100k from pin 7 to 3V3 (pin 2). From pin 7 to GND (pin 1), through a button or a
jumper each: 1k MODE, 10k MINUS, 22k PLUS.

1. On USB, the port prints the voltage and the name. Expected 33, 300 and 595 mV.
2. On the battery input, USB out: a press wakes the board and the LED flashes once
   for MODE, twice for MINUS, three times for PLUS, ten times fast for a wake with no
   button read. Wait 4 s between presses: it looks for a USB host before it sleeps.
3. Sleep current on the PPK2, no button pressed, with the ladder and without it.
