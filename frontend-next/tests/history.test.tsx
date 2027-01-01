import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ComponentProps, ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import HistoryPage from "@/app/history/page";

const mocks = vi.hoisted(() => ({
	get: vi.fn(),
	delete: vi.fn(),
	post: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
	default: { get: mocks.get, delete: mocks.delete, post: mocks.post },
}));

vi.mock("@/components/AuthGuard", () => ({
	RequireAuth: ({ children }: { children: ReactNode }) => children,
}));

vi.mock("@/components/ConfirmDialog", () => ({
	default: ({
		isOpen,
		onConfirm,
		title,
		message,
	}: {
		isOpen: boolean;
		onConfirm?: () => void | Promise<void>;
		title?: string;
		message?: string;
	}) =>
		isOpen ? (
			<div role="dialog">
				<h2>{title}</h2>
				<p>{message}</p>
				<button type="button" onClick={() => onConfirm?.()}>
					确认
				</button>
			</div>
		) : null,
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

const unfinished = {
	watched_at: "2027-01-01T10:00:00",
	video: {
		id: 1,
		title: "未看完视频",
		author: "测试作者",
		cover_image: null,
		duration: 120,
	},
	progress_seconds: 30,
};

const finished = {
	watched_at: "2027-01-01T09:00:00",
	video: {
		id: 2,
		title: "已看视频",
		author: "测试作者",
		cover_image: null,
		duration: 120,
	},
	progress_seconds: 0,
};

describe("history page", () => {
	beforeEach(() => {
		vi.clearAllMocks();
		mocks.delete.mockResolvedValue({});
		mocks.post.mockResolvedValue({ data: { deleted_count: 0 } });
		window.history.replaceState({}, "", "/history");
	});

	it("filters unfinished items and provides explicit playback links", async () => {
		mocks.get
			.mockResolvedValueOnce({
				data: { history: [unfinished, finished], total: 2, pages: 1 },
			})
			.mockResolvedValueOnce({
				data: { history: [unfinished], total: 1, pages: 1 },
			});

		render(<HistoryPage />);
		expect(await screen.findByText("未看完视频")).toBeTruthy();
		expect(
			screen.getByRole("link", { name: "继续观看" }).getAttribute("href"),
		).toBe("/video/1?resume=1");
		expect(
			screen.getByRole("link", { name: "重新观看" }).getAttribute("href"),
		).toBe("/video/2");

		fireEvent.click(screen.getByRole("button", { name: "未看完" }));
		await waitFor(() =>
			expect(mocks.get).toHaveBeenLastCalledWith("/video/history", {
				params: {
					page: 1,
					per_page: 20,
					unfinished: true,
					sort_by: "watched_at",
					sort_order: "desc",
				},
			}),
		);
		expect(await screen.findByText("未看完视频")).toBeTruthy();
		expect(screen.queryByText("已看视频")).toBeNull();
	});

	it("shows a retry action when history cannot be loaded", async () => {
		mocks.get
			.mockRejectedValueOnce(new Error("network unavailable"))
			.mockResolvedValueOnce({
				data: { history: [unfinished], total: 1, pages: 1 },
			});

		render(<HistoryPage />);
		expect(await screen.findByRole("alert")).toBeTruthy();
		fireEvent.click(screen.getByRole("button", { name: "重试加载" }));

		expect(await screen.findByText("未看完视频")).toBeTruthy();
		expect(mocks.get).toHaveBeenCalledTimes(2);
	});

	it("lets users leave the unfinished-only empty state", async () => {
		mocks.get.mockResolvedValue({
			data: { history: [], total: 0, pages: 0 },
		});

		render(<HistoryPage />);
		await screen.findByRole("heading", { name: "暂无观看记录" });
		fireEvent.click(screen.getByRole("button", { name: "未看完" }));
		expect(
			await screen.findByRole("heading", { name: "没有未看完的视频" }),
		).toBeTruthy();

		fireEvent.click(screen.getByRole("button", { name: "查看全部记录" }));
		await waitFor(() =>
			expect(mocks.get).toHaveBeenLastCalledWith("/video/history", {
				params: {
					page: 1,
					per_page: 20,
					unfinished: false,
					sort_by: "watched_at",
					sort_order: "desc",
				},
			}),
		);
	});

	it("sorts history by playback progress on the server", async () => {
		mocks.get
			.mockResolvedValueOnce({
				data: { history: [unfinished, finished], total: 2, pages: 1 },
			})
			.mockResolvedValueOnce({
				data: { history: [unfinished, finished], total: 2, pages: 1 },
			});

		render(<HistoryPage />);
		expect(await screen.findByText("未看完视频")).toBeTruthy();
		fireEvent.change(screen.getByRole("combobox", { name: "观看历史排序" }), {
			target: { value: "progress_desc" },
		});

		await waitFor(() =>
			expect(mocks.get).toHaveBeenLastCalledWith("/video/history", {
				params: {
					page: 1,
					per_page: 20,
					unfinished: false,
					sort_by: "progress_seconds",
					sort_order: "desc",
				},
			}),
		);
	});

	it("filters history by an inclusive local date range and can clear it", async () => {
		mocks.get.mockResolvedValue({
			data: { history: [unfinished], total: 1, pages: 1 },
		});

		render(<HistoryPage />);
		expect(await screen.findByText("未看完视频")).toBeTruthy();
		fireEvent.change(screen.getByLabelText("开始日期"), {
			target: { value: "2027-01-01" },
		});
		fireEvent.change(screen.getByLabelText("结束日期"), {
			target: { value: "2027-01-31" },
		});

		const startAt = new Date("2027-01-01T00:00:00").toISOString();
		const endDate = new Date("2027-01-31T00:00:00");
		endDate.setDate(endDate.getDate() + 1);
		await waitFor(() =>
			expect(mocks.get).toHaveBeenLastCalledWith("/video/history", {
				params: {
					page: 1,
					per_page: 20,
					unfinished: false,
					sort_by: "watched_at",
					sort_order: "desc",
					start_at: startAt,
					end_before: endDate.toISOString(),
				},
			}),
		);

		fireEvent.click(screen.getByRole("button", { name: "清除日期" }));
		await waitFor(() =>
			expect(mocks.get).toHaveBeenLastCalledWith("/video/history", {
				params: {
					page: 1,
					per_page: 20,
					unfinished: false,
					sort_by: "watched_at",
					sort_order: "desc",
				},
			}),
		);
	});

	it("restores filter state from the URL and updates it when sorting changes", async () => {
		window.history.replaceState(
			{},
			"",
			"/history?unfinished=true&sort=oldest&start_date=2027-01-01&end_date=2027-01-31",
		);
		mocks.get.mockResolvedValue({
			data: { history: [unfinished], total: 1, pages: 1 },
		});

		render(<HistoryPage />);
		expect(await screen.findByText("未看完视频")).toBeTruthy();
		expect(
			screen
				.getByRole("button", { name: "未看完" })
				.getAttribute("aria-pressed"),
		).toBe("true");
		expect(screen.getByLabelText("观看历史排序")).toHaveProperty(
			"value",
			"oldest",
		);
		expect(screen.getByLabelText("开始日期")).toHaveProperty(
			"value",
			"2027-01-01",
		);
		expect(screen.getByLabelText("结束日期")).toHaveProperty(
			"value",
			"2027-01-31",
		);

		const startAt = new Date("2027-01-01T00:00:00").toISOString();
		const endDate = new Date("2027-02-01T00:00:00").toISOString();
		await waitFor(() =>
			expect(mocks.get).toHaveBeenLastCalledWith("/video/history", {
				params: {
					page: 1,
					per_page: 20,
					unfinished: true,
					sort_by: "watched_at",
					sort_order: "asc",
					start_at: startAt,
					end_before: endDate,
				},
			}),
		);

		fireEvent.change(screen.getByLabelText("观看历史排序"), {
			target: { value: "progress_asc" },
		});
		await waitFor(() =>
			expect(new URLSearchParams(window.location.search).get("sort")).toBe(
				"progress_asc",
			),
		);
		expect(new URLSearchParams(window.location.search).get("unfinished")).toBe(
			"true",
		);
		expect(new URLSearchParams(window.location.search).get("start_date")).toBe(
			"2027-01-01",
		);
	});

	it("removes one history entry after confirmation", async () => {
		mocks.get
			.mockResolvedValueOnce({
				data: { history: [unfinished], total: 1, pages: 1 },
			})
			.mockResolvedValueOnce({
				data: { history: [], total: 0, pages: 0 },
			});

		render(<HistoryPage />);
		expect(await screen.findByText("未看完视频")).toBeTruthy();
		fireEvent.click(
			screen.getByRole("button", { name: "移除未看完视频观看记录" }),
		);
		expect(screen.getByRole("dialog").textContent).toContain("续播进度");
		fireEvent.click(screen.getByRole("button", { name: "确认" }));

		await waitFor(() =>
			expect(mocks.delete).toHaveBeenCalledWith("/video/history/1"),
		);
		expect(screen.queryByText("未看完视频")).toBeNull();
		expect(screen.getByText("暂无观看记录")).toBeTruthy();
	});

	it("bulk removes selected history entries after confirmation", async () => {
		mocks.get
			.mockResolvedValueOnce({
				data: { history: [unfinished, finished], total: 2, pages: 1 },
			})
			.mockResolvedValueOnce({
				data: { history: [], total: 0, pages: 0 },
			});
		mocks.post.mockResolvedValueOnce({ data: { deleted_count: 2 } });

		render(<HistoryPage />);
		expect(await screen.findByText("未看完视频")).toBeTruthy();
		fireEvent.click(screen.getByRole("checkbox", { name: "选择本页所有记录" }));
		fireEvent.click(screen.getByRole("button", { name: "批量移除" }));
		expect(screen.getByRole("dialog").textContent).toContain("2 条");
		fireEvent.click(screen.getByRole("button", { name: "确认" }));

		await waitFor(() =>
			expect(mocks.post).toHaveBeenCalledWith("/video/history/batch-delete", {
				video_ids: [1, 2],
			}),
		);
		expect(screen.queryByText("未看完视频")).toBeNull();
		expect(screen.queryByText("已看视频")).toBeNull();
		expect(screen.getByText("暂无观看记录")).toBeTruthy();
	});
});
