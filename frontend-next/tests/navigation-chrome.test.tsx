import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import MobileNavSpacer from "@/components/MobileNavSpacer";
import Sidebar from "@/components/Sidebar";

const mocks = vi.hoisted(() => ({
	pathname: "/",
	sidebarOpen: false,
	get: vi.fn(),
	post: vi.fn(),
}));

vi.mock("@/contexts/SidebarContext", () => ({
	useSidebar: () => ({
		open: mocks.sidebarOpen,
		setOpen: vi.fn(),
		toggle: vi.fn(),
		close: vi.fn(),
	}),
}));

vi.mock("next/navigation", () => ({
	usePathname: () => mocks.pathname,
}));

vi.mock("@/contexts/AuthContext", () => ({
	useAuth: () => ({ user: null, isAdmin: () => false }),
}));

vi.mock("@/lib/api", () => ({
	default: { get: mocks.get, post: mocks.post },
}));

const renderChrome = () => {
	const client = new QueryClient({
		defaultOptions: { queries: { retry: false } },
	});
	return render(
		<>
			<MobileNavSpacer />
			<QueryClientProvider client={client}>
				<Sidebar />
			</QueryClientProvider>
		</>,
	);
};

describe("authentication page navigation chrome", () => {
	beforeEach(() => {
		mocks.pathname = "/";
		mocks.sidebarOpen = false;
		mocks.get.mockClear();
		mocks.post.mockClear();
		mocks.get.mockImplementation(async (path: string) => {
			if (path === "/video/categories") {
				return {
					data: {
						categories: [
							{
								id: 1,
								name: "电影",
								slug: "movie",
								video_count: 1234,
							},
							{
								id: 2,
								name: "空分类",
								slug: "empty",
								video_count: 0,
							},
						],
					},
				};
			}
			if (path === "/follow/list") return { data: { users: [] } };
			if (path === "/follow/feed") return { data: { has_new: false } };
			return { data: {} };
		});
	});

	it.each([
		"/login",
		"/register",
		"/forgot-password",
		"/reset-password",
	])("hides the sidebar and mobile nav spacer on %s", (pathname) => {
		mocks.pathname = pathname;
		const { container } = renderChrome();

		expect(container.querySelector("#mobile-nav-spacer")).toBeNull();
		expect(screen.queryByRole("complementary")).toBeNull();
	});

	it("keeps navigation chrome on browsing pages", () => {
		mocks.pathname = "/";
		const { container } = renderChrome();

		expect(container.querySelector("#mobile-nav-spacer")).toBeTruthy();
		expect(screen.getByRole("complementary")).toBeTruthy();
	});

	it("shows populated category shortcuts with counts in the collapsed sidebar", async () => {
		renderChrome();

		const categoryLink = await screen.findByRole("link", { name: /电影/ });
		expect(categoryLink.getAttribute("href")).toBe("/category/movie");
		expect(categoryLink.getAttribute("title")).toBe("电影，1,234 个视频");
		expect(screen.queryByRole("link", { name: /空分类/ })).toBeNull();
	});

	it("shows video counts beside category names when the sidebar is expanded", async () => {
		mocks.sidebarOpen = true;
		renderChrome();

		const categoryLink = await screen.findByRole("link", { name: /电影/ });
		const compactCount = new Intl.NumberFormat("zh-CN", {
			notation: "compact",
			maximumFractionDigits: 1,
		}).format(1234);
		expect(categoryLink.textContent).toContain(compactCount);
	});
});
