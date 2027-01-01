import { fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps, ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import SubscriptionsPage from "@/app/subscriptions/page";

const mocks = vi.hoisted(() => ({ get: vi.fn() }));

vi.mock("@/lib/api", () => ({ default: { get: mocks.get } }));
vi.mock("@/components/AuthGuard", () => ({
	RequireAuth: ({ children }: { children: ReactNode }) => children,
}));

vi.mock("next/link", () => ({
	default: ({
		href,
		children,
		...props
	}: ComponentProps<"a"> & { href: string; children: ReactNode }) => (
		<a href={href} {...props}>
			{children}
		</a>
	),
}));
vi.mock("@/components/VideoCard", () => ({ default: () => null }));

describe("subscription feed errors", () => {
	afterEach(() => {
		vi.restoreAllMocks();
	});

	beforeEach(() => {
		vi.clearAllMocks();
		mocks.get.mockResolvedValue({ data: { videos: [], pages: 1 } });
		vi.spyOn(console, "error").mockImplementation(() => {});
	});

	it("shows retry instead of an empty state when loading fails", async () => {
		mocks.get
			.mockRejectedValueOnce(new Error("network unavailable"))
			.mockResolvedValueOnce({ data: { videos: [], pages: 1 } });

		render(<SubscriptionsPage />);
		expect(
			await screen.findByRole("heading", { name: "订阅内容加载失败" }),
		).toBeTruthy();

		fireEvent.click(screen.getByRole("button", { name: "重试" }));

		expect(
			await screen.findByRole("heading", { name: "订阅动态暂时为空" }),
		).toBeTruthy();
	});
});
