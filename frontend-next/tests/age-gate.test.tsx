import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import AgeGate from "@/components/AgeGate";

function clearCookies() {
	document.cookie.split(";").forEach((c) => {
		const name = c.split("=")[0].trim();
		// biome-ignore lint/suspicious/noDocumentCookie: 测试清理 cookie
		document.cookie = `${name}=; max-age=0; path=/`;
	});
}

describe("AgeGate", () => {
	beforeEach(() => {
		clearCookies();
	});

	it("无 cookie 时显示年龄确认门", async () => {
		render(<AgeGate />);
		expect(await screen.findByText("年龄确认")).toBeTruthy();
	});

	it("点击进入后种 cookie 并关闭", async () => {
		render(<AgeGate />);
		const btn = await screen.findByText("我已满 18 岁，进入");
		fireEvent.click(btn);

		expect(document.cookie).toContain("age_ok=1");
		expect(screen.queryByText("年龄确认")).toBeNull();
	});

	it("已有 cookie 时不显示", () => {
		// biome-ignore lint/suspicious/noDocumentCookie: 测试预置 cookie
		document.cookie = "age_ok=1; path=/";
		const { container } = render(<AgeGate />);
		expect(container.innerHTML).toBe("");
	});
});
