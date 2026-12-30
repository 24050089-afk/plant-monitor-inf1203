#include <cassert>
#include <cstdint>
#include "../esp32/PlantMonitor/uart_watchdog.h"

int main() {
  UartWatchdog guard;
  assert(!guard.fresh(0));
  assert(!guard.expire(0));
  guard.heartbeat(100);
  assert(guard.fresh(2599));
  assert(!guard.expire(2599));
  assert(guard.expire(2600));
  assert(!guard.expire(2601));
  assert(!guard.fresh(2601));
  guard.heartbeat(3000);
  assert(guard.fresh(3000));
  guard.heartbeat(UINT32_MAX - 1000);
  assert(guard.fresh(1000));
  assert(guard.expire(1500));
}
