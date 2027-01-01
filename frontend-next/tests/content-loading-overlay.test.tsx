import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import ContentLoadingOverlay from "@/components/ContentLoadingOverlay";

describe("content loading overlay", () => {
	it("keeps previous content mounted and announces refresh progress", () => {
		const { rerender } = render(
			<ContentLoadingOverlay active label="正在更新列表">
				<p>上一页内容</p>
			</ContentLoadingOverlay>,
		);

		expect(screen.getByText("上一页内容")).toBeTruthy();
		expect(screen.getByRole("status").textContent).toContain("正在更新列表");
		expect(document.querySelector('[aria-busy="true"]')).toBeTruthy();

		rerender(
			<ContentLoadingOverlay active={false} label="正在更新列表">
				<p>上一页内容</p>
			</ContentLoadingOverlay>,
		);

		expect(screen.getByText("上一页内容")).toBeTruthy();
		expect(screen.queryByRole("status")).toBeNull();
	});
});
