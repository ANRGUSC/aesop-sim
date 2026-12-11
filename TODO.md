# Project TODO

- [ ] **Investigate realistic per-node clock drift on ESP32-C3 guests.** Measure how far two boards’ local clocks diverge over time against a common reference. Identify which clock sources drive firmware timestamps and timers, including `esp_timer_get_time()` and FreeRTOS timeouts. Use those measurements to decide whether a fixed per-node rate error in parts per million is sufficient or whether the rate should vary during a run.

  Evaluate candidate models with the existing time-synchronization protocol (`ftsp-sync`). Keep radio events on the shared simulation timeline and preserve deterministic replay. Compare a zero-drift control and two nodes with known opposing rate errors against their predicted relative drift, then compare the emulated behavior with board traces. Record the fidelity and runtime cost before choosing a default.
