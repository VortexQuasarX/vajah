import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { clearAuth, getCase, getStoredUser, saveAuth, shareCase, unshareCase } from "../api";
import { User } from "../types";

const DEMO_USER: User = {
  id: "u-fam",
  username: "fam_tester",
  role: "user",
  full_name: "Family Tester",
  district: "Chengalpattu",
};

beforeEach(() => {
  localStorage.clear();
  clearAuth();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("api auth & session handling", () => {
  it("keeps bearer tokens out of localStorage and cleans legacy token keys", () => {
    localStorage.setItem("vajah_token", "legacy-secret");
    saveAuth("short-lived-jwt", DEMO_USER);

    expect(localStorage.getItem("vajah_token")).toBeNull();
    expect(getStoredUser()?.username).toBe("fam_tester");

    clearAuth();
    expect(getStoredUser()).toBeNull();
  });

  it("refreshes an expired access token automatically on 401 and retries once", async () => {
    saveAuth("expired-jwt", DEMO_USER);

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ detail: "Expired" }), { status: 401 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ access_token: "fresh-jwt", user: DEMO_USER }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: "c-42", status: "in_progress", who_answers: [], turns: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
    vi.stubGlobal("fetch", fetchMock);

    const res = await getCase("c-42");
    expect(res.id).toBe("c-42");
    expect(fetchMock).toHaveBeenCalledTimes(3);

    const retryInit = fetchMock.mock.calls[2][1] as RequestInit;
    const retryHeaders = new Headers(retryInit.headers);
    expect(retryHeaders.get("Authorization")).toBe("Bearer fresh-jwt");
  });

  it("surfaces backend detail errors and sends share/unshare payloads cleanly", async () => {
    saveAuth("active-jwt", DEMO_USER);

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: "c-9", shared_with_username: "asha_rohtak" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: "c-9", shared_with_username: null }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Consent withdrawn for this case" }), {
          status: 409,
          headers: { "Content-Type": "application/json" },
        })
      );
    vi.stubGlobal("fetch", fetchMock);

    const shared = await shareCase("c-9", "asha_rohtak");
    expect(shared.shared_with_username).toBe("asha_rohtak");
    expect(fetchMock.mock.calls[0][1]?.method).toBe("POST");
    expect(fetchMock.mock.calls[0][1]?.body).toBe(JSON.stringify({ username: "asha_rohtak" }));

    const revoked = await unshareCase("c-9");
    expect(revoked.shared_with_username).toBeNull();
    expect(fetchMock.mock.calls[1][1]?.method).toBe("DELETE");

    await expect(getCase("c-9")).rejects.toThrow("Consent withdrawn for this case");
  });
});
