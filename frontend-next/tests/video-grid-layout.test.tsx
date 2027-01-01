import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { VideoGridSkeleton } from "@/components/VideoSkeletons";

describe("video grid layout", () => {
	it("keeps adaptive card columns stable across sidebar widths", () => {
		render(<VideoGridSkeleton columns="adaptive" />);
		const grid = screen
			.getByRole("status", { name: "正在加载视频" })
			.querySelector('[aria-hidden="true"]');

		expect(grid?.className).toContain(
			"grid-cols-[repeat(auto-fill,minmax(min(100%,15.5rem),1fr))]",
		);
		expect(grid?.className).toContain("min-[768px]:grid-cols-1");
		expect(grid?.className).toContain("min-[800px]:grid-cols-2");
		expect(grid?.className).toContain("min-[1080px]:grid-cols-3");
		expect(grid?.className).toContain("min-[1360px]:grid-cols-4");
		expect(grid?.className).toContain("min-[1640px]:grid-cols-5");
	});

	it("adds a sixth column only on wide home layouts", () => {
		render(<VideoGridSkeleton columns="wide" />);
		const grid = screen
			.getByRole("status", { name: "正在加载视频" })
			.querySelector('[aria-hidden="true"]');

		expect(grid?.className).toContain("min-[1880px]:grid-cols-6");
	});
});
