import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import CategoryPage from "@/app/category/[slug]/page";

const mocks = vi.hoisted(() => ({
	serverFetch: vi.fn(),
}));

vi.mock("@/lib/server-api", () => ({ serverFetch: mocks.serverFetch }));
vi.mock("next/navigation", () => ({
	notFound: () => {
		throw new Error("not found");
	},
}));
vi.mock("@/components/VideoList", () => ({
	default: (props: Record<string, unknown>) => (
		<pre data-testid="category-list-props">{JSON.stringify(props)}</pre>
	),
}));

describe("category page", () => {
	it("renders SSR videos matching URL filters and preserves category tags", async () => {
		mocks.serverFetch
			.mockResolvedValueOnce({
				ok: true,
				json: async () => ({
					category: {
						id: 1,
						name: "电影",
						slug: "film",
						description: "电影分类",
						created_at: "2027-01-01T00:00:00Z",
					},
				}),
			})
			.mockResolvedValueOnce({
				ok: true,
				json: async () => ({
					videos: [{ id: 1, tags: ["drama", "classic"] }],
					pages: 2,
				}),
			})
			.mockResolvedValueOnce({
				ok: true,
				json: async () => ({
					videos: [{ id: 2, tags: ["drama"] }],
					pages: 1,
				}),
			});

		const page = await CategoryPage({
			params: Promise.resolve({ slug: "film" }),
			searchParams: Promise.resolve({ sort: "popular", tag: "drama" }),
		});
		render(page);

		const props = JSON.parse(
			screen.getByTestId("category-list-props").textContent || "{}",
		);
		expect(props.initialVideos).toEqual([{ id: 2, tags: ["drama"] }]);
		expect(props.initialTags).toEqual(["drama", "classic"]);
		expect(props.categoryName).toBe("电影");
		expect(mocks.serverFetch).toHaveBeenNthCalledWith(
			2,
			"/api/video/list?page=1&per_page=12&sort=popular&category=film",
		);
		expect(mocks.serverFetch).toHaveBeenNthCalledWith(
			3,
			"/api/video/list?page=1&per_page=12&sort=popular&category=film&tag=drama",
		);
	});
});
