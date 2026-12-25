import { describe, expect, it } from "vitest";
import { dur, fmt } from "@/lib/utils";

describe("dur", () => {
	it("空值返回 00:00", () => {
		expect(dur(null)).toBe("00:00");
		expect(dur(0)).toBe("00:00");
	});

	it("格式化为 MM:SS", () => {
		expect(dur(5)).toBe("00:05");
		expect(dur(65)).toBe("01:05");
		expect(dur(3599)).toBe("59:59");
		expect(dur(3600)).toBe("60:00");
	});
});

describe("fmt", () => {
	it("千以下原样返回", () => {
		expect(fmt(0)).toBe("0");
		expect(fmt(999)).toBe("999");
	});

	it("千以上显示 K", () => {
		expect(fmt(1000)).toBe("1.0K");
		expect(fmt(1250)).toBe("1.3K");
		expect(fmt(999999)).toBe("1000.0K");
	});

	it("百万以上显示 M", () => {
		expect(fmt(1_000_000)).toBe("1.0M");
		expect(fmt(2_500_000)).toBe("2.5M");
	});
});
