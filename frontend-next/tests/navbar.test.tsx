import { render, screen } from "@testing-library/react";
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

vi.mock("@/components/ThemeToggle", () => ({ default: () => null }));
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
});
