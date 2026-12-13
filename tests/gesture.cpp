#include "../esphome/packages/gesture.h"
#include <cassert>

int main() {
  GestureReader reader;
  auto frame = [&](int code, int inverse) {
    assert(!reader.feed(0xaa));
    assert(!reader.feed(code));
    assert(!reader.feed(inverse));
    return reader.feed(0x55);
  };
  assert(!reader.feed(0xaa));
  assert(!reader.feed(0x02));
  assert(frame(1, 254) == 1);
  assert(frame(0x21, 0xde) == 0x21);
  assert(!frame(0x22, 0xfe));
  assert(!frame(8, 247));
  assert(frame(7, 248) == 7);
}
