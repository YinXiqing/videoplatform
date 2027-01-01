import {
	act,
	fireEvent,
	render,
	screen,
	waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import VideoList from "@/components/VideoList";
import type { Video } from "@/types";

const mocks = vi.hoisted(() => ({
	pathname: "/",
	searchParams: "",
	push: vi.fn(),
	get: vi.fn(),
}));

vi.mock("next/navigation", () => ({
	usePathname: () => mocks.pathname,
	useRouter: () => ({ push: mocks.push }),
	useSearchParams: () => new URLSearchParams(mocks.searchParams),
}));

vi.mock("@/lib/api", () => ({ default: { get: mocks.get } }));
vi.mock("@/components/VideoCard", () => ({ default: () => null }));

const video: Video = {
	id: 1,
	title: "Video",
	description: null,
	tags: [],
	filename: "video.mp4",
	cover_image: null,
	file_size: null,
	duration: 60,
	status: "approved",
	view_count: 0,
	user_id: 1,
	author: null,
	category_id: null,
	category: null,
	category_name: null,
	source_url: null,
	video_url: null,
	page_url: null,
	hls_ready: false,
	transcode_progress: 0,
	transcode_status: "not_required",
	transcode_error: null,
	created_at: "2024-01-01T00:00:00Z",
};

describe("video list empty state", () => {
	beforeEach(() => {
		vi.clearAllMocks();
		mocks.pathname = "/";
		mocks.searchParams = "";
		mocks.get.mockResolvedValue({ data: { videos: [], pages: 1 } });
	});

	afterEach(() => {
		vi.unstubAllGlobals();
	});

	it("suggests browsing categories when the home feed is empty", () => {
		render(
			<VideoList initialVideos={[]} initialTags={[]} initialHasMore={false} />,
		);

		expect(screen.getByRole("heading", { name: "暂时没有视频" })).toBeTruthy();
		expect(
			screen.getByRole("link", { name: "浏览分类" }).getAttribute("href"),
		).toBe("/categories");
	});

	it("clears the active tag while preserving other filters on category pages", () => {
		mocks.pathname = "/category/film";
		mocks.searchParams = "tag=drama&sort=popular";
		render(
			<VideoList
				initialVideos={[]}
				initialTags={[]}
				initialHasMore={false}
				category="film"
			/>,
		);

		expect(
			screen.getByRole("heading", { name: "没有找到标签「drama」的视频" }),
		).toBeTruthy();
		fireEvent.click(screen.getByRole("button", { name: "清除标签筛选" }));

		expect(mocks.push).toHaveBeenCalledWith("/category/film?sort=popular");
	});

	it("shows category details and updates sort and tag filters in the URL", () => {
		mocks.pathname = "/category/film";
		mocks.searchParams = "sort=popular&tag=drama";
		render(
			<VideoList
				initialVideos={[]}
				initialTags={["drama", "film"]}
				initialHasMore={false}
				category="film"
				categoryName="电影"
				categoryDescription="电影分类介绍"
			/>,
		);

		expect(screen.getByRole("region", { name: "分类信息与筛选" })).toBeTruthy();
		expect(screen.getByRole("heading", { name: "电影" })).toBeTruthy();
		expect(
			screen
				.getByRole("group", { name: "分类排序方式" })
				.querySelector('button[aria-pressed="true"]')
				?.textContent?.trim(),
		).toBe("最热");
		expect(
			screen
				.getByRole("group", { name: "按标签筛选" })
				.querySelector('button[aria-pressed="true"]')
				?.textContent?.trim(),
		).toBe("drama");

		fireEvent.click(screen.getByRole("button", { name: "film" }));
		expect(mocks.push).toHaveBeenCalledWith(
			"/category/film?sort=popular&tag=film",
		);
		fireEvent.click(screen.getByRole("button", { name: "最新" }));
		expect(mocks.push).toHaveBeenLastCalledWith("/category/film?tag=drama");
	});

	it("retries an initial feed error instead of showing it as an empty list", async () => {
		mocks.get.mockResolvedValue({ data: { videos: [], pages: 1 } });
		render(
			<VideoList
				initialVideos={[]}
				initialTags={[]}
				initialHasMore={false}
				initialLoadError
			/>,
		);

		expect(screen.getByRole("alert").textContent).toContain("视频加载失败");
		fireEvent.click(screen.getByRole("button", { name: "重试加载" }));

		expect(
			await screen.findByRole("heading", { name: "暂时没有视频" }),
		).toBeTruthy();
		expect(mocks.get).toHaveBeenCalledWith(
			"/video/list",
			expect.objectContaining({
				params: { page: 1, per_page: 12, sort: "newest" },
				signal: expect.any(AbortSignal),
			}),
		);
	});

	it("announces the shared video skeleton while retrying", () => {
		mocks.get.mockReturnValue(new Promise(() => {}));
		render(
			<VideoList
				initialVideos={[]}
				initialTags={[]}
				initialHasMore={false}
				initialLoadError
			/>,
		);

		fireEvent.click(screen.getByRole("button", { name: "重试加载" }));

		const skeleton = screen.getByRole("status", { name: "正在加载视频" });
		expect(skeleton).toBeTruthy();
		expect(skeleton.querySelector('[aria-hidden="true"]')?.className).toContain(
			"min-[1880px]:grid-cols-6",
		);
	});

	it("uses the stable category grid thresholds while retrying", () => {
		mocks.get.mockReturnValue(new Promise(() => {}));
		render(
			<VideoList
				initialVideos={[]}
				initialTags={[]}
				initialHasMore={false}
				initialLoadError
				category="film"
			/>,
		);

		fireEvent.click(screen.getByRole("button", { name: "重试加载" }));

		const skeleton = screen.getByRole("status", { name: "正在加载视频" });
		expect(skeleton.querySelector('[aria-hidden="true"]')?.className).toContain(
			"min-[1640px]:grid-cols-5",
		);
		expect(
			skeleton.querySelector('[aria-hidden="true"]')?.className,
		).not.toContain("min-[1880px]:grid-cols-6");
	});

	it("sends only one request when the pagination observer fires repeatedly", async () => {
		let observerCallback: IntersectionObserverCallback | undefined;
		class TestIntersectionObserver {
			constructor(callback: IntersectionObserverCallback) {
				observerCallback = callback;
			}
			observe() {}
			disconnect() {}
		}
		vi.stubGlobal("IntersectionObserver", TestIntersectionObserver);
		mocks.get.mockReturnValue(new Promise(() => {}));
		render(
			<VideoList initialVideos={[video]} initialTags={[]} initialHasMore />,
		);

		await act(async () => {
			const entries = [{ isIntersecting: true } as IntersectionObserverEntry];
			observerCallback?.(entries, {} as IntersectionObserver);
			observerCallback?.(entries, {} as IntersectionObserver);
		});

		expect(mocks.get).toHaveBeenCalledTimes(1);
		expect(mocks.get).toHaveBeenCalledWith(
			"/video/list",
			expect.objectContaining({
				params: { page: 2, per_page: 12, sort: "newest" },
			}),
		);
	});

	it("resumes pagination from page two after retrying a failed page", async () => {
		let observerCallback: IntersectionObserverCallback | undefined;
		class TestIntersectionObserver {
			constructor(callback: IntersectionObserverCallback) {
				observerCallback = callback;
			}
			observe() {}
			disconnect() {}
		}
		vi.stubGlobal("IntersectionObserver", TestIntersectionObserver);

		let resolveRetry:
			| ((response: { data: { videos: Video[]; pages: number } }) => void)
			| undefined;
		const retryResponse = new Promise<{
			data: { videos: Video[]; pages: number };
		}>((resolve) => {
			resolveRetry = resolve;
		});
		mocks.get
			.mockRejectedValueOnce(new Error("temporary failure"))
			.mockReturnValueOnce(retryResponse)
			.mockResolvedValueOnce({ data: { videos: [video], pages: 2 } });
		render(
			<VideoList initialVideos={[video]} initialTags={[]} initialHasMore />,
		);

		const intersect = () =>
			observerCallback?.(
				[{ isIntersecting: true } as IntersectionObserverEntry],
				{} as IntersectionObserver,
			);
		await act(async () => intersect());
		await screen.findByRole("alert");
		expect(mocks.get.mock.calls[0][1].params.page).toBe(2);

		fireEvent.click(screen.getByRole("button", { name: "重试加载" }));
		await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(2));
		expect(mocks.get.mock.calls[1][1].params.page).toBe(1);
		await act(async () => {
			resolveRetry?.({ data: { videos: [video], pages: 2 } });
		});

		await act(async () => intersect());
		await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(3));
		expect(mocks.get.mock.calls[2][1].params.page).toBe(2);
	});

	it("aborts an in-flight request when the list unmounts", () => {
		mocks.get.mockReturnValue(new Promise(() => {}));
		const { unmount } = render(
			<VideoList
				initialVideos={[]}
				initialTags={[]}
				initialHasMore={false}
				initialLoadError
			/>,
		);

		fireEvent.click(screen.getByRole("button", { name: "重试加载" }));
		const signal = mocks.get.mock.calls[0][1].signal as AbortSignal;
		unmount();

		expect(signal.aborted).toBe(true);
	});

	it("ignores an older filter response after a newer request completes", async () => {
		let resolveOutdated:
			| ((response: { data: { videos: Video[]; pages: number } }) => void)
			| undefined;
		const outdatedResponse = new Promise<{
			data: { videos: Video[]; pages: number };
		}>((resolve) => {
			resolveOutdated = resolve;
		});
		mocks.get
			.mockReturnValueOnce(outdatedResponse)
			.mockResolvedValueOnce({ data: { videos: [], pages: 1 } });
		const props = {
			initialVideos: [],
			initialTags: [],
			initialHasMore: false,
		};
		const { rerender } = render(<VideoList {...props} />);

		mocks.searchParams = "tag=older";
		rerender(<VideoList {...props} />);
		await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(1));
		const outdatedSignal = mocks.get.mock.calls[0][1].signal as AbortSignal;

		mocks.searchParams = "tag=newer";
		rerender(<VideoList {...props} />);
		await waitFor(() => expect(mocks.get).toHaveBeenCalledTimes(2));
		expect(outdatedSignal.aborted).toBe(true);

		await screen.findByRole("heading", {
			name: "没有找到标签「newer」的视频",
		});
		await act(async () => {
			resolveOutdated?.({ data: { videos: [video], pages: 1 } });
		});

		expect(
			screen.getByRole("heading", {
				name: "没有找到标签「newer」的视频",
			}),
		).toBeTruthy();
		expect(screen.queryByText("已加载全部视频")).toBeNull();
	});
});
