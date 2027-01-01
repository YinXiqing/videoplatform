import { render, screen, within } from "@testing-library/react";
import type { ComponentProps } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Navbar from "@/components/Navbar";

const mocks = vi.hoisted(() => ({
	user: null as null | { id: number; username: string; avatar: string | null },
	pathname: "/",
	logout: vi.fn(),
	router: { push: vi.fn(), replace: vi.fn() },
}));

vi.mock("@/contexts/AuthContext", () => ({
	useAuth: () => ({ user: mocks.user, logout: mocks.logout }),
}));

vi.mock("next/navigation", () => ({
	usePathname: () => mocks.pathname,
	useRouter: () => mocks.router,
	useSearchParams: () => new URLSearchParams(),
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

vi.mock("@/components/ThemeToggle", () => ({
	default: () => <button aria-label="跟随系统">主题</button>,
}));
vi.mock("@/components/NotificationBell", () => ({ default: () => null }));

describe("navbar upload links", () => {
	beforeEach(() => {
		vi.clearAllMocks();
		mocks.user = null;
		mocks.pathname = "/";
	});

	it("shows guest upload links that lead to login and return to upload", () => {
		render(<Navbar />);

		const uploadLinks = screen.getAllByRole("link", { name: "上传" });
		expect(uploadLinks).toHaveLength(2);
		expect(screen.getAllByPlaceholderText("搜索视频...")).toHaveLength(2);
		for (const link of uploadLinks) {
			expect(link.getAttribute("href")).toBe("/login?returnTo=%2Fupload");
		}
	});

	it("uses the bottom bar for mobile destinations instead of a menu toggle", () => {
		render(<Navbar />);

		const mobileNav = screen.getByRole("navigation", { name: "移动端主导航" });
		expect(within(mobileNav).getAllByRole("link")).toHaveLength(4);
		expect(
			within(mobileNav)
				.getByRole("link", { name: "分类" })
				.getAttribute("href"),
		).toBe("/categories");
		expect(within(mobileNav).queryByRole("link", { name: "登录" })).toBeNull();
		expect(screen.getAllByRole("button", { name: "菜单" })).toHaveLength(1);
	});

	it("keeps compact branding and places guest actions in the header", () => {
		render(<Navbar />);

		const header = screen.getByRole("banner");
		expect(within(header).getByRole("link", { name: "首页" })).toBeTruthy();
		expect(within(header).queryByText("视频平台")).toBeNull();
		expect(within(header).getByRole("link", { name: "登录" })).toBeTruthy();
		expect(within(header).getByRole("link", { name: "注册" })).toBeTruthy();
		expect(
			within(header).getByRole("button", { name: "跟随系统" }),
		).toBeTruthy();
	});

	it("aligns the auth-page logo with the right header gutter", () => {
		mocks.pathname = "/login";
		render(<Navbar />);

		const logo = screen.getByRole("link", { name: "首页" });
		expect(logo.className).toContain("ml-3 sm:ml-4");
		expect(logo.className).not.toContain("md:ml-0");
	});

	it.each([
		"/login",
		"/register",
		"/forgot-password",
		"/reset-password",
	])("hides the global search box on %s", (pathname) => {
		mocks.pathname = pathname;
		render(<Navbar />);

		expect(screen.queryByPlaceholderText("搜索视频...")).toBeNull();
		expect(screen.queryByRole("button", { name: "菜单" })).toBeNull();
		expect(screen.queryByRole("link", { name: "上传" })).toBeNull();
		expect(screen.queryByRole("navigation")).toBeNull();
		expect(screen.getByRole("link", { name: "登录" })).toBeTruthy();
		expect(screen.getByRole("link", { name: "注册" })).toBeTruthy();
	});

	it.each([
		"/upload",
		"/profile",
		"/my-videos",
		"/history",
		"/favorites",
		"/subscriptions",
		"/my-reports",
		"/admin/users",
		"/video/42",
	])("shows the full search box on %s", (pathname) => {
		mocks.pathname = pathname;
		render(<Navbar />);

		expect(screen.getAllByPlaceholderText("搜索视频...")).toHaveLength(2);
		expect(screen.queryByRole("link", { name: "搜索视频" })).toBeNull();
	});

	it("keeps upload links pointed at the upload page for signed-in users", () => {
		mocks.user = { id: 1, username: "viewer", avatar: null };
		render(<Navbar />);

		const uploadLinks = screen.getAllByRole("link", { name: "上传" });
		expect(uploadLinks).toHaveLength(2);
		for (const link of uploadLinks) {
			expect(link.getAttribute("href")).toBe("/upload");
		}
	});

	it.each([
		["/", "首页"],
		["/categories", "分类"],
		["/category/comedy", "分类"],
		["/search", "搜索"],
		["/upload", "上传"],
		["/user/1", "我的"],
		["/profile", "我的"],
		["/my-videos", "我的"],
		["/history", "我的"],
		["/favorites", "我的"],
		["/subscriptions", "我的"],
		["/my-reports", "我的"],
	])("marks %s as the current mobile section", (pathname, label) => {
		mocks.user = { id: 1, username: "viewer", avatar: null };
		mocks.pathname = pathname;
		render(<Navbar />);

		const mobileNav = screen.getByRole("navigation");
		expect(
			within(mobileNav)
				.getByRole("link", { name: label })
				.getAttribute("aria-current"),
		).toBe("page");
	});
});
