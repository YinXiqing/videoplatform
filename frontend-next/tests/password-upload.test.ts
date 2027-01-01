import { describe, expect, it } from "vitest";
import { validatePassword } from "@/lib/password";
import { isAllowedVideoFile } from "@/lib/upload";

describe("validatePassword", () => {
	it("requires at least eight characters with both letters and digits", () => {
		expect(validatePassword("short1")).toBeTruthy();
		expect(validatePassword("onlyletters")).toBeTruthy();
		expect(validatePassword("12345678")).toBeTruthy();
		expect(validatePassword("strong123")).toBeNull();
	});
});

describe("isAllowedVideoFile", () => {
	it("accepts the formats supported by the upload endpoint regardless of case", () => {
		for (const extension of ["mp4", "avi", "mkv", "mov", "wmv", "flv"]) {
			expect(
				isAllowedVideoFile(new File([], `clip.${extension.toUpperCase()}`)),
			).toBe(true);
		}
		expect(isAllowedVideoFile(new File([], "clip.webm"))).toBe(false);
	});
});
