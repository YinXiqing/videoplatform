import { fireEvent, render, screen } from "@testing-library/react";
import type { AnchorHTMLAttributes, ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ForgotPassword from "@/app/forgot-password/page";
import Login from "@/app/login/page";
import Register from "@/app/register/page";

const mocks = vi.hoisted(() => ({
	login: vi.fn(),
	register: vi.fn(),
	replace: vi.fn(),
	push: vi.fn(),
}));

vi.mock("@/contexts/AuthContext", () => ({
	useAuth: () => ({
		login: mocks.login,
		register: mocks.register,
		isAuthenticated: false,
	}),
}));

vi.mock("next/navigation", () => ({
	useRouter: () => ({ replace: mocks.replace, push: mocks.push }),
	useSearchParams: () => new URLSearchParams(),
}));

vi.mock("next/link", () => ({
	default: ({
		href,
		children,
		...props
	}: AnchorHTMLAttributes<HTMLAnchorElement> & {
		href: string;
		children: ReactNode;
	}) => (
		<a href={href} {...props}>
			{children}
		</a>
	),
}));

describe("authentication forms", () => {
	beforeEach(() => {
		vi.clearAllMocks();
		mocks.login.mockResolvedValue({ success: false, error: "账号或密码错误" });
		mocks.register.mockResolvedValue({ success: false, error: "注册失败" });
	});

	it("associates login labels and announces authentication errors", async () => {
		render(<Login />);
		fireEvent.change(screen.getByLabelText("用户名或邮箱"), {
			target: { value: "viewer" },
		});
		fireEvent.change(screen.getByLabelText("密码"), {
			target: { value: "invalid" },
		});
		fireEvent.click(screen.getByRole("button", { name: "登录" }));

		const alert = await screen.findByRole("alert");
		expect(alert.textContent).toContain("账号或密码错误");
	});

	it("associates registration and password recovery email labels", () => {
		const { unmount } = render(<Register />);
		expect(screen.getByLabelText("用户名")).toBeTruthy();
		expect(screen.getByLabelText("确认密码")).toBeTruthy();

		unmount();
		render(<ForgotPassword />);
		expect(screen.getByLabelText("邮箱地址")).toBeTruthy();
	});

	it("uses consistent card width, padding, and form spacing across auth pages", () => {
		const pages = [
			{ title: "欢迎回来", render: () => render(<Login />) },
			{ title: "创建账号", render: () => render(<Register />) },
			{ title: "忘记密码", render: () => render(<ForgotPassword />) },
		];

		for (const page of pages) {
			const { unmount } = page.render();
			const card = screen.getByRole("region", { name: page.title });
			expect(card.className).toContain("max-w-md");
			expect(card.className).toContain("p-6");
			expect(card.className).toContain("sm:p-8");
			expect(card.querySelector("form")?.className).toContain("space-y-4");
			unmount();
		}
	});
});
