import { describe, expect, it } from "vitest";

import { SGR_MOUSE_RE } from "./pty-mouse-report";

describe("SGR mouse reports", () => {
  it("matches press, release, drag, and wheel reports", () => {
    for (const report of [
      "\x1b[<0;10;20M",
      "\x1b[<0;10;20m",
      "\x1b[<32;5;6M",
      "\x1b[<64;1;1M",
      "\x1b[<65;1;1M",
    ]) {
      expect(SGR_MOUSE_RE.test(report)).toBe(true);
    }
  });

  it("does not match ordinary typing, paste, or CSI arrow keys", () => {
    for (const input of ["hello", "\x1b[200~paste\x1b[201~", "\x1b[A", "\x1b[<0;10;20Mx"]) {
      expect(SGR_MOUSE_RE.test(input)).toBe(false);
    }
  });
});
