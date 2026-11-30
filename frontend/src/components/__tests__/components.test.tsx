import "@testing-library/jest-dom/vitest";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import WhoFieldTracker from "../WhoFieldTracker";
import MicButton from "../MicButton";
import HandOffWorkerPanel from "../HandOffWorkerPanel";
import { clearAuth, saveAuth } from "@/lib/api";
import { WhoAnswer } from "@/lib/types";

afterEach(() => {
  cleanup();
  clearAuth();
  vi.restoreAllMocks();
});

beforeEach(() => {
  localStorage.clear();
});

describe("WhoFieldTracker", () => {
  it("renders filled progress count and normalized value pills", () => {
    const answers: WhoAnswer[] = [
      {
        who_question_id: "Id10147",
        question_label: "Did they have fever?",
        normalized_value: "yes",
        confidence: 0.9,
        followup_count: 0,
        status: "answered",
      },
      {
        who_question_id: "Id10154",
        question_label: "Did they have cough?",
        normalized_value: null,
        confidence: 0,
        followup_count: 0,
        status: "pending",
      },
    ];

    render(<WhoFieldTracker answers={answers} />);

    expect(screen.getByText("1 / 2 filled")).toBeInTheDocument();
    expect(screen.getByText(/Id10147 · Did they have fever\?/)).toBeInTheDocument();
    expect(screen.getByText("yes")).toBeInTheDocument();
    expect(screen.getByText(/Id10154 · Did they have cough\?/)).toBeInTheDocument();
  });
});

describe("MicButton", () => {
  it("submits trimmed fallback text and resets input", () => {
    const onTextSubmit = vi.fn();
    const onAudioCaptured = vi.fn();

    render(<MicButton onAudioCaptured={onAudioCaptured} onTextSubmit={onTextSubmit} />);

    const input = screen.getByPlaceholderText(/Or type here in Tamil \/ English \/ Tanglish/i) as HTMLInputElement;
    const sendBtn = screen.getByRole("button", { name: "Send text" });
    expect(sendBtn).toBeDisabled();

    fireEvent.change(input, { target: { value: "  avangalukku kaichal  " } });
    expect(sendBtn).not.toBeDisabled();
    fireEvent.click(sendBtn);

    expect(onTextSubmit).toHaveBeenCalledWith("avangalukku kaichal");
    expect(input.value).toBe("");
  });

  it("blocks mic capture and text submission when disabled", () => {
    const onTextSubmit = vi.fn();
    render(<MicButton disabled onAudioCaptured={vi.fn()} onTextSubmit={onTextSubmit} />);

    expect(screen.getByRole("button", { name: "Start recording" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Send text" })).toBeDisabled();
    const form = screen.getByPlaceholderText(/Or type here/i).closest("form")!;
    fireEvent.submit(form);
    expect(onTextSubmit).not.toHaveBeenCalled();
  });
});

describe("HandOffWorkerPanel", () => {
  it("shares a case with a health worker and revokes access cleanly", async () => {
    saveAuth("mem-token", {
      id: "u1",
      username: "fam_one",
      role: "user",
      full_name: "Family One",
      district: "Chengalpattu",
    });

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: "case-1", shared_with_username: "asha_rohtak" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: "case-1", shared_with_username: null }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
    vi.stubGlobal("fetch", fetchMock);

    render(<HandOffWorkerPanel caseId="case-1" />);

    const input = screen.getByLabelText("Health worker username");
    fireEvent.change(input, { target: { value: "asha_rohtak" } });
    fireEvent.click(screen.getByRole("button", { name: "Hand off" }));

    await waitFor(() => {
      expect(screen.getByText(/Shared with/i)).toBeInTheDocument();
      expect(screen.getByText("asha_rohtak")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Revoke" }));

    await waitFor(() => {
      expect(screen.queryByText(/Shared with/i)).not.toBeInTheDocument();
      expect(screen.getByText("Health worker handoff revoked.")).toBeInTheDocument();
    });
  });
});
