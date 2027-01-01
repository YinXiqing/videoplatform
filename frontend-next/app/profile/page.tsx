"use client";
import {
	Flag,
	Heart,
	History,
	Rss,
	Shield,
	UserRound,
	Video,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { RequireAuth } from "@/components/AuthGuard";
import Toast from "@/components/Toast";
import { useAuth } from "@/contexts/AuthContext";
import { validatePassword } from "@/lib/password";

export default function Profile() {
	const { user, updateProfile } = useAuth();
	const [email, setEmail] = useState(user?.email ?? "");
	const [newPassword, setNewPassword] = useState("");
	const [confirmPassword, setConfirmPassword] = useState("");
	const [loading, setLoading] = useState(false);
	const [toast, setToast] = useState<{
		msg: string;
		type: "success" | "error";
	} | null>(null);
	const shortcuts = user
		? [
				{
					href: `/user/${user.id}`,
					label: "我的频道",
					icon: UserRound,
				},
				{ href: "/subscriptions", label: "订阅动态", icon: Rss },
				{ href: "/history", label: "历史记录", icon: History },
				{ href: "/favorites", label: "我的收藏", icon: Heart },
				{ href: "/my-videos", label: "我的视频", icon: Video },
				{ href: "/my-reports", label: "我的举报", icon: Flag },
				...(user.role === "admin"
					? [{ href: "/admin", label: "管理后台", icon: Shield }]
					: []),
			]
		: [];

	const showToast = (msg: string, type: "success" | "error" = "success") =>
		setToast({ msg, type });

	const handleEmail = async (e: React.FormEvent) => {
		e.preventDefault();
		setLoading(true);
		const res = await updateProfile({ email });
		if (res.success) showToast("邮箱已更新");
		else showToast(res.error ?? "更新失败", "error");
		setLoading(false);
	};

	const handlePassword = async (e: React.FormEvent) => {
		e.preventDefault();
		if (newPassword !== confirmPassword)
			return showToast("两次密码不一致", "error");
		const passwordError = validatePassword(newPassword);
		if (passwordError) return showToast(passwordError, "error");
		setLoading(true);
		const res = await updateProfile({ password: newPassword });
		if (res.success) {
			setNewPassword("");
			setConfirmPassword("");
			showToast("密码已更新");
		} else showToast(res.error ?? "更新失败", "error");
		setLoading(false);
	};

	return (
		<RequireAuth>
			<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f] py-8">
				<div className="max-w-lg mx-auto px-4">
					<h1 className="mb-6 text-2xl font-bold text-gray-900 dark:text-gray-100">
						个人中心
					</h1>
					<nav
						aria-label="个人中心快捷入口"
						className="mb-6 grid grid-cols-2 gap-3 md:hidden"
					>
						{shortcuts.map(({ href, label, icon: Icon }) => (
							<Link
								key={href}
								href={href}
								className="flex min-h-16 items-center gap-3 rounded-xl border border-gray-200 bg-white p-3 text-sm font-medium text-gray-700 shadow-sm transition-colors hover:border-primary-300 hover:text-primary-700 dark:border-gray-800 dark:bg-[#1f1f1f] dark:text-gray-200 dark:hover:border-primary-700 dark:hover:text-primary-300"
							>
								<Icon className="h-5 w-5 shrink-0 text-primary-600 dark:text-primary-400" />
								{label}
							</Link>
						))}
					</nav>
					<div className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm p-6 mb-6">
						<div className="flex items-center space-x-4 mb-6">
							<div className="w-16 h-16 bg-primary-100 rounded-full flex items-center justify-center">
								<span className="text-2xl font-bold text-primary-700">
									{user?.username?.charAt(0).toUpperCase() ?? "U"}
								</span>
							</div>
							<div>
								<p className="text-lg font-semibold text-gray-900 dark:text-gray-100">
									{user?.username}
								</p>
								<p className="text-sm text-gray-500 dark:text-gray-400">
									{user?.role === "admin" ? "管理员" : "普通用户"}
								</p>
							</div>
						</div>
						<form onSubmit={handleEmail} className="space-y-4">
							<h2 className="font-medium text-gray-900 dark:text-gray-100">
								修改邮箱
							</h2>
							<input
								type="email"
								value={email}
								onChange={(e) => setEmail(e.target.value)}
								required
								className="w-full border border-gray-300 dark:border-gray-600 rounded-lg px-4 py-2.5 focus:outline-none focus:ring-2 focus:ring-primary-500 dark:bg-[#2a2a2a] dark:text-gray-100 dark:focus:ring-primary-400 text-sm"
							/>
							<button
								type="submit"
								disabled={loading}
								className="w-full bg-primary-600 text-white py-2.5 rounded-lg hover:bg-primary-700 disabled:opacity-50 text-sm font-medium"
							>
								{loading ? "更新中..." : "更新邮箱"}
							</button>
						</form>
					</div>
					<div className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm p-6">
						<form onSubmit={handlePassword} className="space-y-4">
							<h2 className="font-medium text-gray-900 dark:text-gray-100">
								修改密码
							</h2>
							<input
								type="password"
								value={newPassword}
								onChange={(e) => setNewPassword(e.target.value)}
								placeholder="新密码（至少8位，包含字母和数字）"
								required
								className="w-full border border-gray-300 dark:border-gray-600 rounded-lg px-4 py-2.5 focus:outline-none focus:ring-2 focus:ring-primary-500 dark:bg-[#2a2a2a] dark:text-gray-100 dark:focus:ring-primary-400 text-sm"
							/>
							<input
								type="password"
								value={confirmPassword}
								onChange={(e) => setConfirmPassword(e.target.value)}
								placeholder="确认新密码"
								required
								className="w-full border border-gray-300 dark:border-gray-600 rounded-lg px-4 py-2.5 focus:outline-none focus:ring-2 focus:ring-primary-500 dark:bg-[#2a2a2a] dark:text-gray-100 dark:focus:ring-primary-400 text-sm"
							/>
							<button
								type="submit"
								disabled={loading}
								className="w-full bg-primary-600 text-white py-2.5 rounded-lg hover:bg-primary-700 disabled:opacity-50 text-sm font-medium"
							>
								{loading ? "更新中..." : "更新密码"}
							</button>
						</form>
					</div>
				</div>
				{toast && (
					<Toast
						message={toast.msg}
						type={toast.type}
						onClose={() => setToast(null)}
					/>
				)}
			</div>
		</RequireAuth>
	);
}
