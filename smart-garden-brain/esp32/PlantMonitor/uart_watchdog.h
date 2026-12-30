#pragma once
#include <stdint.h>

class UartWatchdog {
 public:
  static constexpr uint32_t timeout_ms = 2500;
  void heartbeat(uint32_t now) { last_ = now; active_ = true; }
  bool fresh(uint32_t now) const { return active_ && uint32_t(now - last_) < timeout_ms; }
  bool expire(uint32_t now) {
    if (active_ && !fresh(now)) { active_ = false; return true; }
    return false;
  }
 private:
  uint32_t last_ = 0;
  bool active_ = false;
};
