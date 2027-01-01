import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import TagBar from "@/components/TagBar";

const mocks = vi.hoisted(() => ({
	pathname: "/",
	searchParams: "",
	push: vi.fn(),
}));

vi.mock("@tanstack/react-query", () => ({
	useQuery: () => ({ data: ["comedy", "drama"] }),
}));

vi.mock("next/navigation", () => ({
	usePathname: () => mocks.pathname,
	useRouter: () => ({ push: mocks.push }),
	useSearchParams: () => new URLSearchParams(mocks.searchParams),
}));

describe("tag bar", () => {
	beforeEach(() => {
		vi.clearAllMocks();
		mocks.pathname = "/";
		mocks.searchParams = "";
	});

	it("keeps the active tag visible first and allows clearing it", () => {
		mocks.searchParams = "tag=drama&sort=popular";
		render(<TagBar />);

		const activeTag = screen.getByRole("button", { name: "drama ×" });
		expect(activeTag.getAttribute("aria-pressed")).toBe("true");
		expect(
			activeTag.compareDocumentPosition(
				screen.getByRole("button", { name: "comedy" }),
			) & Node.DOCUMENT_POSITION_FOLLOWING,
		).toBeTruthy();

		fireEvent.click(activeTag);
		expect(mocks.push).toHaveBeenCalledWith("?sort=popular");
	});

	it("changes sort from the mobile selector and clears incompatible tag filters", () => {
		mocks.searchParams = "tag=drama&sort=popular";
		render(<TagBar />);

		fireEvent.change(screen.getByRole("combobox", { name: "视频排序" }), {
			target: { value: "hot" },
		});

		expect(mocks.push).toHaveBeenCalledWith("?sort=hot");
	});

	it("filters the tag list in the mobile panel and applies a selection", () => {
		render(<TagBar />);

		fireEvent.click(screen.getByRole("button", { name: "筛选标签" }));
		const dialog = screen.getByRole("dialog", { name: "筛选标签" });
		fireEvent.change(
			within(dialog).getByRole("searchbox", { name: "搜索标签" }),
			{
				target: { value: "com" },
			},
		);

		expect(within(dialog).getByRole("button", { name: "comedy" })).toBeTruthy();
		expect(within(dialog).queryByRole("button", { name: "drama" })).toBeNull();
		fireEvent.click(within(dialog).getByRole("button", { name: "comedy" }));

		expect(mocks.push).toHaveBeenCalledWith("?tag=comedy");
		expect(screen.queryByRole("dialog")).toBeNull();
	});

	it("focuses the search field and restores focus when the panel closes", () => {
		render(<TagBar />);
		const trigger = screen.getByRole("button", { name: "筛选标签" });

		fireEvent.click(trigger);
		const dialog = screen.getByRole("dialog", { name: "筛选标签" });
		const search = within(dialog).getByRole("searchbox", { name: "搜索标签" });
		expect(document.activeElement).toBe(search);

		fireEvent.keyDown(dialog, { key: "Escape" });
		expect(screen.queryByRole("dialog")).toBeNull();
		expect(document.activeElement).toBe(trigger);
	});
});
