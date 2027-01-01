import { render, screen, within } from "@testing-library/react";
import type { ComponentProps, ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Profile from "@/app/profile/page";

const mocks = vi.hoisted(() => ({
	user: {
		id: 7,
		username: "viewer",
		email: "viewer@example.com",
		role: "user",
	},
	updateProfile: vi.fn(),
}));

vi.mock("@/contexts/AuthContext", () => ({
	useAuth: () => ({ user: mocks.user, updateProfile: mocks.updateProfile }),
}));

vi.mock("@/components/AuthGuard", () => ({
	RequireAuth: ({ children }: { children: ReactNode }) => <>{children}</>,
}));

vi.mock("@/components/Toast", () => ({ default: () => null }));

vi.mock("next/link", () => ({
	default: ({
		href,
		children,
		...props
	}: ComponentProps<"a"> & { href: string }) => (
		<a href={href} {...props}>
			{children}
		</a>
	),
}));

describe("mobile personal center", () => {
	beforeEach(() => {
		vi.clearAllMocks();
		mocks.user.role = "user";
	});

	it("provides shortcuts to the user's main destinations", () => {
		render(<Profile />);

		const shortcuts = screen.getByRole("navigation", {
			name: "个人中心快捷入口",
		});
		for (const [label, href] of [
			["我的频道", "/user/7"],
			["订阅动态", "/subscriptions"],
			["历史记录", "/history"],
			["我的收藏", "/favorites"],
			["我的视频", "/my-videos"],
			["我的举报", "/my-reports"],
		]) {
			expect(
				within(shortcuts)
					.getByRole("link", { name: label })
					.getAttribute("href"),
			).toBe(href);
		}
	});

	it("shows the admin destination only for administrators", () => {
		mocks.user.role = "admin";
		render(<Profile />);

		expect(
			within(screen.getByRole("navigation", { name: "个人中心快捷入口" }))
				.getByRole("link", { name: "管理后台" })
				.getAttribute("href"),
		).toBe("/admin");
	});
});
