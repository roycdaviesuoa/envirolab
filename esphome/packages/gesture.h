#pragma once

#include <cstdint>

// Keep a sliding four-byte window so a truncated report cannot desynchronise
// later events. SEN0285 sends AA, event, one's complement, 55.
struct GestureReader {
  uint32_t frame = 0;

  uint8_t feed(uint8_t byte) {
    frame = (frame << 8) | byte;
    if ((frame & 0xff0000ffu) != 0xaa000055u) return 0;
    const uint8_t code = frame >> 16;
    const uint8_t inverse = frame >> 8;
    if (code + inverse != 255) return 0;
    if ((code >= 1 && code <= 7) || (code >= 0x21 && code <= 0x25)) return code;
    return 0;
  }
};
