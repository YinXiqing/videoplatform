import { fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps, ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import UserPage from "@/app/user/[id]/page";

const mocks = vi.hoisted(() => ({
	get: vi.fn(),
	videoFails: true,
}));

vi.mock("@/lib/api", () => ({ default: { get: mocks.get } }));
vi.mock("@/contexts/AuthContext", () => ({
	useAuth: () => ({ user: { id: 1, username: "viewer", avatar: null } }),
}));
vi.mock("next/navigation", () => ({
	useParams: () => ({ id: "1" }),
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
vi.mock("next/image", () => ({
	default: ({
		fill: _fill,
		sizes: _sizes,
		alt,
		...props
	}: ComponentProps<"img"> & { fill?: boolean; sizes?: string }) => (
		<img {...props} alt={alt ?? ""} />
	),
}));
vi.mock("@/components/VideoCard", () => ({ default: () => null }));
vi.mock("@/components/Toast", () => ({ default: () => null }));

describe("user profile list errors", () => {
	beforeEach(() => {
		vi.clearAllMocks();
		mocks.videoFails = true;
		mocks.get.mockImplementation((path: string) => {
			if (path === "/user/1/videos" && mocks.videoFails) {
				return Promise.reject(new Error("network unavailable"));
			}
			if (path === "/user/1") {
				return Promise.resolve({
					data: {
						user: {
							id: 1,
							username: "viewer",
							avatar: null,
							bio: null,
							created_at: "2027-01-01T00:00:00Z",
						},
						video_count: 0,
						follower_count: 0,
						following_count: 0,
						is_following: false,
					},
				});
			}
			return Promise.resolve({
				data: { videos: [], users: [], favorites: [] },
			});
		});
		vi.spyOn(console, "error").mockImplementation(() => {});
	});

	afterEach(() => {
		vi.restoreAllMocks();
	});

	it("shows a retry state instead of claiming the profile has no works", async () => {
		render(<UserPage />);
		expect(
			await screen.findByRole("heading", { name: "作品加载失败" }),
		).toBeTruthy();

		mocks.videoFails = false;
		fireEvent.click(screen.getByRole("button", { name: "重试" }));

		expect(
			await screen.findByRole("heading", { name: "还没有发布作品" }),
		).toBeTruthy();
		expect(
			screen.getByRole("link", { name: "上传视频" }).getAttribute("href"),
		).toBe("/upload");
	});
});
