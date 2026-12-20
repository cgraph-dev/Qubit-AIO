/**
 * runtimeModelFromSessionInfoPayload — the `session.info` runtime model read.
 *
 * Upstream ChatSidebar reads `model`/`provider` off the gateway's `session.info`
 * event into `runtimeModel` and renders `runtimeModel || effectiveModel`. The
 * Qubit event hub is GLOBAL, so a frame may only be attributed to the session
 * it names in `stored_session_id` — otherwise another session's model would
 * poison the MODEL card.
 */
import { describe, expect, it } from "vitest";

import { runtimeModelFromSessionInfoPayload } from "./chatLiveEvents";

describe("runtimeModelFromSessionInfoPayload", () => {
  it("reads model + provider for the matching session", () => {
    expect(
      runtimeModelFromSessionInfoPayload(
        { stored_session_id: "s-1", model: "deepseek-v4.1-flash", provider: "opencode-go" },
        "s-1",
      ),
    ).toEqual({ model: "deepseek-v4.1-flash", provider: "opencode-go" });
  });

  it("tolerates a missing provider", () => {
    expect(
      runtimeModelFromSessionInfoPayload({ stored_session_id: "s-1", model: "qwen" }, "s-1"),
    ).toEqual({ model: "qwen" });
  });

  it("ignores another session's frame", () => {
    expect(
      runtimeModelFromSessionInfoPayload(
        { stored_session_id: "s-2", model: "qwen", provider: "strata" },
        "s-1",
      ),
    ).toBeUndefined();
  });

  it("ignores a frame without a session id (cannot attribute)", () => {
    expect(
      runtimeModelFromSessionInfoPayload({ model: "qwen", provider: "strata" }, "s-1"),
    ).toBeUndefined();
    expect(
      runtimeModelFromSessionInfoPayload({ stored_session_id: "", model: "qwen" }, "s-1"),
    ).toBeUndefined();
  });

  it("ignores a payload with no model", () => {
    expect(
      runtimeModelFromSessionInfoPayload({ stored_session_id: "s-1", title: "hi" }, "s-1"),
    ).toBeUndefined();
    expect(runtimeModelFromSessionInfoPayload(null, "s-1")).toBeUndefined();
  });
});
