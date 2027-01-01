import { fireEvent, render, screen, within } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import SearchResults from "@/components/SearchResults";
import type { Video } from "@/types";

const mocks = vi.hoisted(() => ({
	searchParams: "",
	push: vi.fn(),
	get: vi.fn(),
}));

vi.mock("next/navigation", () => ({
	useRouter: () => ({ push: mocks.push }),
	useSearchParams: () => new URLSearchParams(mocks.searchParams),
}));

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

vi.mock("@/lib/api", () => ({ default: { get: mocks.get } }));
vi.mock("@/components/VideoCard", () => ({
	default: ({ video }: { video: { title: string } }) => (
		<div>{video.title}</div>
	),
}));

const existingVideo: Video = {
	id: 1,
	title: "Existing video",
	description: null,
	tags: [],
	filename: "existing.mp4",
	cover_image: null,
	file_size: null,
	duration: 60,
	status: "approved",
	view_count: 3,
	user_id: 1,
	author: "author",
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
	created_at: "2027-01-01T00:00:00Z",
};

describe("search results", () => {
	afterEach(() => {
		vi.restoreAllMocks();
	});

	beforeEach(() => {
		vi.clearAllMocks();
		mocks.searchParams = "";
		mocks.get.mockResolvedValue({
			data: { videos: [], total: 0, pages: 1 },
		});
	});

	it("shows the search term and total count in the page heading", () => {
		render(
			<SearchResults
				initialVideos={[]}
				initialTotal={12}
				initialPages={1}
				initialTags={[]}
				query="documentary"
			/>,
		);

		expect(
			screen.getByRole("heading", { name: "搜索「documentary」" }),
		).toBeTruthy();
		expect(screen.getByText("12", { selector: "strong" })).toBeTruthy();
		expect(screen.getByText(/共.*个结果/)).toBeTruthy();
	});

	it("clears the query, sorting, and tag filters together", () => {
		mocks.searchParams = "sort=popular&tag=music";
		render(
			<SearchResults
				initialVideos={[]}
				initialTotal={0}
				initialPages={1}
				initialTags={[]}
				query="documentary"
			/>,
		);

		fireEvent.click(screen.getByRole("button", { name: "清除搜索条件" }));

		expect(mocks.push).toHaveBeenCalledWith("/search");
		expect(
			screen.getByRole("heading", {
				name: "没有找到与「documentary」相关的视频",
			}),
		).toBeTruthy();
	});

	it("groups search filters and marks the active sort and tag", () => {
		mocks.searchParams = "sort=popular&tag=music";
		render(
			<SearchResults
				initialVideos={[existingVideo]}
				initialTotal={1}
				initialPages={1}
				initialTags={["music", "film"]}
				query="documentary"
			/>,
		);

		const sortGroup = screen.getByRole("group", { name: "排序方式" });
		const tagGroup = screen.getByRole("group", { name: "按标签筛选" });
		const filterRegion = screen.getByRole("region", {
			name: "搜索筛选条件",
		});
		expect(filterRegion.className).toContain("md:sticky");
		expect(filterRegion.className).toContain("md:top-14");
		expect(
			sortGroup
				.querySelector('button[aria-pressed="true"]')
				?.textContent?.trim(),
		).toBe("最热");
		expect(
			tagGroup
				.querySelector('button[aria-pressed="true"]')
				?.textContent?.trim(),
		).toBe("music");
		expect(
			screen.getByText("Existing video").parentElement?.className,
		).toContain("min-[1640px]:grid-cols-5");

		fireEvent.click(within(tagGroup).getByRole("button", { name: "film" }));
		expect(mocks.push).toHaveBeenCalledWith("?sort=popular&tag=film");
	});

	it("shows a useful empty state for an unfiltered video list", () => {
		render(
			<SearchResults
				initialVideos={[]}
				initialTotal={0}
				initialPages={1}
				initialTags={[]}
				query=""
			/>,
		);

		expect(screen.getByRole("heading", { name: "全部视频" })).toBeTruthy();
		expect(screen.getByRole("heading", { name: "暂时没有视频" })).toBeTruthy();
		expect(screen.queryByText(/与「」相关/)).toBeNull();
		expect(screen.queryByRole("button", { name: "清除搜索条件" })).toBeNull();
	});

	it("shows a retry state instead of empty results after the initial request fails", async () => {
		render(
			<SearchResults
				initialVideos={[]}
				initialTotal={0}
				initialPages={1}
				initialTags={[]}
				query="documentary"
				initialLoadError
			/>,
		);

		expect(screen.getByRole("alert").textContent).toContain("搜索失败");
		fireEvent.click(screen.getByRole("button", { name: "重试" }));

		expect(
			await screen.findByRole("heading", {
				name: "没有找到与「documentary」相关的视频",
			}),
		).toBeTruthy();
		expect(mocks.get).toHaveBeenCalledWith("/video/list", {
			params: {
				search: "documentary",
				sort: "newest",
				page: 1,
				per_page: 12,
			},
		});
	});

	it("keeps the current page visible while loading another page", async () => {
		mocks.get.mockReturnValue(new Promise(() => {}));
		vi.spyOn(window, "scrollTo").mockImplementation(() => {});
		render(
			<SearchResults
				initialVideos={[existingVideo]}
				initialTotal={20}
				initialPages={2}
				initialTags={[]}
				query="documentary"
			/>,
		);

		fireEvent.click(screen.getByRole("button", { name: "下一页" }));

		expect(
			await screen.findByRole("status", { name: "正在更新搜索结果" }),
		).toBeTruthy();
		expect(screen.getByText("Existing video")).toBeTruthy();
	});
});
