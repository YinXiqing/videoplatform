"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { useAuth } from "@/contexts/AuthContext";

function LoginInner() {
	const [form, setForm] = useState({ username: "", password: "" });
	const [error, setError] = useState("");
	const [loading, setLoading] = useState(false);
	const [showPwd, setShowPwd] = useState(false);
	const { login, isAuthenticated } = useAuth();
	const router = useRouter();
	const searchParams = useSearchParams();
	// 登录后回到来源页（如评论/收藏入口带来的 returnTo）
	const requestedReturnTo = searchParams.get("returnTo") || "/";
	const returnTo =
		requestedReturnTo.startsWith("/") &&
		!requestedReturnTo.startsWith("//") &&
		!requestedReturnTo.startsWith("/\\")
			? requestedReturnTo
			: "/";

	useEffect(() => {
		if (isAuthenticated) router.replace(returnTo);
	}, [isAuthenticated, returnTo, router]);

	const handleSubmit = async (e: React.FormEvent) => {
		e.preventDefault();
		setError("");
		setLoading(true);
		const res = await login(form.username, form.password);
		if (res.success) router.replace(returnTo);
		else {
			setError(res.error ?? "登录失败");
			setLoading(false);
		}
	};

	return (
		<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f] flex items-center justify-center py-12 px-4">
			<div className="max-w-sm w-full">
				<div className="text-center mb-8">
					<div className="w-12 h-12 bg-primary-600 rounded-xl flex items-center justify-center mx-auto mb-4">
						<svg
							className="w-6 h-6 text-white"
							fill="currentColor"
							viewBox="0 0 20 20"
						>
							<path d="M10 18a8 8 0 100-16 8 8 0 000 16zM9.555 7.168A1 1 0 008 8v4a1 1 0 001.555.832l3-2a1 1 0 000-1.664l-3-2z" />
						</svg>
					</div>
					<h1 className="text-2xl font-extrabold text-gray-900 dark:text-gray-100">
						欢迎回来
					</h1>
					<p className="mt-2 text-sm text-gray-600 dark:text-gray-400">
						还没有账号？
						<Link
							href="/register"
							className="font-medium text-primary-600 hover:text-primary-500"
						>
							立即注册
						</Link>
					</p>
				</div>
				<form onSubmit={handleSubmit} className="space-y-5" aria-busy={loading}>
					{error && (
						<div
							id="login-error"
							role="alert"
							className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 text-red-700 dark:text-red-400 px-4 py-3 rounded-lg text-sm"
						>
							{error}
						</div>
					)}
					<div>
						<label
							htmlFor="login-username"
							className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
						>
							用户名或邮箱
						</label>
						<input
							id="login-username"
							type="text"
							required
							autoComplete="username"
							value={form.username}
							onChange={(e) => {
								setForm({ ...form, username: e.target.value });
								setError("");
							}}
							className="w-full px-3 py-2.5 border border-gray-300 dark:border-gray-600 rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 dark:bg-[#2a2a2a] dark:text-gray-100 dark:focus:ring-primary-400 dark:placeholder-gray-500"
							placeholder="请输入用户名或邮箱"
						/>
					</div>
					<div>
						<label
							htmlFor="login-password"
							className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1"
						>
							密码
						</label>
						<div className="relative">
							<input
								id="login-password"
								type={showPwd ? "text" : "password"}
								required
								autoComplete="current-password"
								value={form.password}
								onChange={(e) => {
									setForm({ ...form, password: e.target.value });
									setError("");
								}}
								className="w-full px-3 py-2.5 pr-12 border border-gray-300 dark:border-gray-600 rounded-md text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 dark:bg-[#2a2a2a] dark:text-gray-100 dark:focus:ring-primary-400 dark:placeholder-gray-500"
								placeholder="请输入密码"
							/>
							<button
								type="button"
								onClick={() => setShowPwd((v) => !v)}
								aria-label={showPwd ? "隐藏密码" : "显示密码"}
								aria-pressed={showPwd}
								className="absolute right-3 top-1/2 -translate-y-1/2 text-xs text-gray-400 hover:text-gray-600 dark:hover:text-gray-300"
							>
								{showPwd ? "隐藏" : "显示"}
							</button>
						</div>
					</div>
					<button
						type="submit"
						disabled={loading}
						aria-busy={loading}
						className="w-full py-2.5 bg-primary-600 text-white text-sm font-medium rounded-md hover:bg-primary-700 disabled:opacity-50 transition-colors"
					>
						{loading ? "登录中..." : "登录"}
					</button>
					<p className="text-center text-sm">
						<Link
							href="/forgot-password"
							className="text-gray-500 dark:text-gray-400 hover:text-primary-600 dark:hover:text-primary-400"
						>
							忘记密码？
						</Link>
					</p>
				</form>
			</div>
		</div>
	);
}

export default function Login() {
	return (
		<Suspense>
			<LoginInner />
		</Suspense>
	);
}
