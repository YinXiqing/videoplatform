import { fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps, ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import MyVideos from "@/app/my-videos/page";

const mocks = vi.hoisted(() => ({ get: vi.fn() }));

vi.mock("@/lib/api", () => ({
	default: { get: mocks.get, post: vi.fn(), delete: vi.fn(), put: vi.fn() },
}));

vi.mock("@/components/AuthGuard", () => ({
	RequireAuth: ({ children }: { children: ReactNode }) => children,
}));

vi.mock("@/components/ConfirmDialog", () => ({ default: () => null }));
vi.mock("@/components/VideoPreviewModal", () => ({ default: () => null }));
vi.mock("@/hooks/useModalDismiss", () => ({
	useModalDismiss: () => ({ onBackdropClick: vi.fn() }),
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

describe("my videos empty state", () => {
	beforeEach(() => {
		vi.clearAllMocks();
		mocks.get.mockResolvedValue({ data: { videos: [], pages: 1 } });
	});

	it("offers upload and a way back from an empty status filter", async () => {
		render(<MyVideos />);

		expect(
			await screen.findByRole("heading", { name: "还没有上传视频" }),
		).toBeTruthy();
		expect(
			screen.getByRole("link", { name: "上传视频" }).getAttribute("href"),
		).toBe("/upload");

		fireEvent.click(screen.getByRole("button", { name: "已通过" }));
		expect(
			await screen.findByRole("heading", { name: "暂无已通过的视频" }),
		).toBeTruthy();
		fireEvent.click(screen.getByRole("button", { name: "查看全部视频" }));
		expect(
			await screen.findByRole("heading", { name: "还没有上传视频" }),
		).toBeTruthy();
	});

	it("announces the shared row skeleton while the list is loading", () => {
		mocks.get.mockReturnValue(new Promise(() => {}));

		render(<MyVideos />);

		expect(screen.getByRole("status", { name: "正在加载视频" })).toBeTruthy();
	});
});
