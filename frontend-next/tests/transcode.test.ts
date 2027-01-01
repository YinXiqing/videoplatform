import { describe, expect, it } from "vitest";
import { getTranscodeLabel } from "@/lib/transcode";

describe("getTranscodeLabel", () => {
	it("distinguishes queued, running, failed, and completed transcodes", () => {
		expect(getTranscodeLabel("queued", 0)).toBe("等待转码");
		expect(getTranscodeLabel("processing", 0)).toBe("正在转码");
		expect(getTranscodeLabel("processing", 42)).toBe("转码中 42%");
		expect(getTranscodeLabel("failed", 0)).toBe("转码失败");
		expect(getTranscodeLabel("ready", 100)).toBeNull();
		expect(getTranscodeLabel("not_required", 0)).toBeNull();
	});
});
