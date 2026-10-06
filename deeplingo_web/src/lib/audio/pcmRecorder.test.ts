import { afterEach, describe, expect, it, vi } from "vitest";
import { MicrophoneError, startPcmRecorder } from "./pcmRecorder";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("startPcmRecorder", () => {
  it("releases the microphone when capture setup fails after permission", async () => {
    const stopTrack = vi.fn();
    const close = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", {
      mediaDevices: { getUserMedia: vi.fn().mockResolvedValue({ getTracks: () => [{ stop: stopTrack }] }) },
    });
    class FailingContext {
      sampleRate = 48_000;
      state = "running";
      destination = {};
      audioWorklet = { addModule: vi.fn().mockRejectedValue(new Error("blocked by CSP")) };
      createMediaStreamSource() { return { connect: vi.fn(), disconnect: vi.fn() }; }
      createGain() { return { gain: { value: 1 }, connect: vi.fn() }; }
      close = close;
    }
    vi.stubGlobal("AudioContext", FailingContext);
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: vi.fn(() => "blob:worklet"), revokeObjectURL: vi.fn() }));

    await expect(startPcmRecorder()).rejects.toEqual(new MicrophoneError("unavailable"));
    expect(stopTrack).toHaveBeenCalled();
    expect(close).toHaveBeenCalled();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:worklet");
  });
});
