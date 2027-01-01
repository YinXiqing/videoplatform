import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import MobileNavSpacer from "@/components/MobileNavSpacer";
import Sidebar from "@/components/Sidebar";

const mocks = vi.hoisted(() => ({ pathname: "/" }));

vi.mock("next/navigation", () => ({
	usePathname: () => mocks.pathname,
}));

vi.mock("@/contexts/AuthContext", () => ({
	useAuth: () => ({ user: null, isAdmin: () => false }),
}));

vi.mock("@/lib/api", () => ({
	default: { get: vi.fn(), post: vi.fn() },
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
});
