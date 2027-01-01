import { fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { describe, expect, it, vi } from "vitest";
import CategoryDirectory from "@/app/categories/CategoryDirectory";
import type { Category } from "@/types";

const mocks = vi.hoisted(() => ({ refresh: vi.fn() }));

vi.mock("next/navigation", () => ({
	useRouter: () => ({ refresh: mocks.refresh }),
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

const categories: Category[] = [
	{
		id: 1,
		name: "电影",
		slug: "film",
		description: "电影与纪录片",
		video_count: 1234,
		created_at: "2027-01-01T00:00:00Z",
	},
	{
		id: 2,
		name: "喜剧",
		slug: "comedy",
		description: "轻松有趣的内容",
		video_count: 0,
		created_at: "2027-01-01T00:00:00Z",
	},
];

describe("category directory", () => {
	it("shows video counts and links directly to category pages", () => {
		render(<CategoryDirectory categories={categories} loadError={false} />);

		expect(screen.getByText("1,234 个视频")).toBeTruthy();
		expect(screen.getByText("0 个视频")).toBeTruthy();
		expect(
			screen.getByRole("link", { name: /电影.*浏览分类/ }).getAttribute("href"),
		).toBe("/category/film");
	});

	it("filters categories by name and description", () => {
		render(<CategoryDirectory categories={categories} loadError={false} />);

		fireEvent.change(screen.getByRole("searchbox", { name: "搜索分类" }), {
			target: { value: "轻松" },
		});

		expect(screen.getByRole("link", { name: /喜剧.*浏览分类/ })).toBeTruthy();
		expect(screen.queryByRole("link", { name: /电影.*浏览分类/ })).toBeNull();
		expect(screen.getByText("找到 1 个分类")).toBeTruthy();

		fireEvent.change(screen.getByRole("searchbox", { name: "搜索分类" }), {
			target: { value: "no matching category" },
		});
		expect(
			screen.getByRole("heading", { name: "没有找到匹配的分类" }),
		).toBeTruthy();
	});

	it("offers retry when the category request fails", () => {
		render(<CategoryDirectory categories={[]} loadError />);

		expect(screen.getByRole("alert").textContent).toContain("分类加载失败");
		fireEvent.click(screen.getByRole("button", { name: "重试加载" }));
		expect(mocks.refresh).toHaveBeenCalledOnce();
	});
});
