"use client";
import { Menu, Search, Upload } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/contexts/AuthContext";
import { useSidebar } from "@/contexts/SidebarContext";
import api from "@/lib/api";
import { hasMobileNavigation, isAuthPath } from "@/lib/navigation";
import NotificationBell from "./NotificationBell";
import ThemeToggle from "./ThemeToggle";

const mobileAccountPaths = new Set([
	"/profile",
	"/my-videos",
	"/history",
	"/favorites",
	"/subscriptions",
	"/my-reports",
]);

export default function Navbar() {
	const { user, logout } = useAuth();
	const { toggle } = useSidebar();
	const pathname = usePathname();
	const router = useRouter();
	const searchParams = useSearchParams();
	const uploadHref = user ? "/upload" : "/login?returnTo=%2Fupload";
	const authPage = isAuthPath(pathname);
	const showSearch = !authPage;
	const activeMobileNavKey =
		pathname === "/"
			? "home"
			: pathname === "/categories" || pathname.startsWith("/category/")
				? "categories"
				: pathname === "/search"
					? "search"
					: pathname === "/upload"
						? "upload"
						: pathname === `/user/${user?.id}` ||
								mobileAccountPaths.has(pathname)
							? "account"
							: null;
	const [q, setQ] = useState("");
	const [showHistory, setShowHistory] = useState(false);
	const [searchHistory, setSearchHistory] = useState<string[]>([]);
	const [suggestions, setSuggestions] = useState<string[]>([]);
	const [activeSuggestion, setActiveSuggestion] = useState(-1);
	const dropdownItems = q.trim() ? suggestions : searchHistory;
	const dropdownVisible = showHistory && dropdownItems.length > 0;

	useEffect(() => {
		if (pathname === "/search") setQ(searchParams.get("search") || "");
	}, [pathname, searchParams]);

	useEffect(() => {
		const h = localStorage.getItem("search_history");
		if (h) setSearchHistory(JSON.parse(h));
	}, []);

	const saveHistory = (term: string) => {
		if (!term.trim()) return;
		const updated = [term, ...searchHistory.filter((h) => h !== term)].slice(
			0,
			8,
		);
		setSearchHistory(updated);
		localStorage.setItem("search_history", JSON.stringify(updated));
	};

	useEffect(() => {
		if (!showSearch || !q.trim()) {
			setSuggestions([]);
			return;
		}
		const controller = new AbortController();
		const timer = setTimeout(async () => {
			try {
				const res = await api.get("/video/suggest", {
					params: { q },
					signal: controller.signal,
				});
				setSuggestions(res.data.suggestions);
			} catch (err: any) {
				if (err?.name !== "CanceledError" && err?.code !== "ERR_CANCELED")
					setSuggestions([]);
			}
		}, 200);
		return () => {
			clearTimeout(timer);
			controller.abort();
		};
	}, [q, showSearch]);

	const handleSearch = (e: React.FormEvent) => {
		e.preventDefault();
		if (!q.trim()) return;
		saveHistory(q.trim());
		setShowHistory(false);
		router.push(`/search?search=${encodeURIComponent(q.trim())}`);
	};

	const handleHistoryClick = (term: string) => {
		setQ(term);
		setShowHistory(false);
		saveHistory(term);
		router.push(`/search?search=${encodeURIComponent(term)}`);
	};

	const handleSearchKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
		if (!dropdownVisible) return;
		if (e.key === "ArrowDown") {
			e.preventDefault();
			setActiveSuggestion((index) =>
				Math.min(index + 1, dropdownItems.length - 1),
			);
		} else if (e.key === "ArrowUp") {
			e.preventDefault();
			setActiveSuggestion((index) => Math.max(index - 1, 0));
		} else if (e.key === "Enter" && activeSuggestion >= 0) {
			e.preventDefault();
			handleHistoryClick(dropdownItems[activeSuggestion]);
		} else if (e.key === "Escape") {
			setShowHistory(false);
		}
	};

	useEffect(() => {
		setActiveSuggestion(-1);
	}, [q, showHistory]);

	const removeHistory = (term: string, e: React.MouseEvent) => {
		e.stopPropagation();
		setSearchHistory((prev) => prev.filter((h) => h !== term));
		localStorage.setItem(
			"search_history",
			JSON.stringify(searchHistory.filter((h) => h !== term)),
		);
	};

	const handleLogout = () => {
		logout();
		router.push("/");
	};

	// Search suggestions are available even before the user has search history.
	const searchDropdown = dropdownVisible ? (
		<ul
			aria-label={q.trim() ? "搜索建议" : "搜索历史"}
			className="absolute top-full left-0 right-0 mt-1 bg-white dark:bg-[#2a2a2a] rounded-xl shadow-lg border border-gray-100 dark:border-gray-700 py-1 z-50"
		>
			{dropdownItems.map((term, index) => (
				<li
					key={term}
					className={`flex items-center justify-between px-2 py-1 text-sm text-gray-700 dark:text-gray-300 ${
						activeSuggestion === index
							? "bg-gray-100 dark:bg-gray-700"
							: "hover:bg-gray-50 dark:hover:bg-gray-700"
					}`}
				>
					<button
						type="button"
						onMouseDown={(e) => e.preventDefault()}
						onClick={() => handleHistoryClick(term)}
						className="flex-1 text-left px-2 py-1.5"
					>
						{term}
					</button>
					{!q.trim() && (
						<button
							type="button"
							aria-label={`删除搜索记录：${term}`}
							onMouseDown={(e) => e.preventDefault()}
							onClick={(e) => removeHistory(term, e)}
							className="px-2 py-1.5 text-gray-400 hover:text-gray-700 dark:hover:text-gray-200"
						>
							×
						</button>
					)}
				</li>
			))}
		</ul>
	) : null;

	return (
		<>
			<header className="bg-white dark:bg-[#0f0f0f] sticky top-0 z-30">
				<div className="flex items-center h-14">
					{!authPage && (
						<div className="hidden md:flex flex-shrink-0 items-center justify-center w-16">
							<button
								onClick={toggle}
								className="p-2 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
								aria-label="菜单"
							>
								<Menu className="w-5 h-5 text-gray-600 dark:text-gray-400" />
							</button>
						</div>
					)}
					<Link
						href="/"
						aria-label="首页"
						className={`flex flex-shrink-0 items-center ${
							authPage ? "ml-3 sm:ml-4" : "ml-3 md:ml-0"
						}`}
					>
						<div className="w-7 h-7 bg-primary-600 rounded-lg flex items-center justify-center">
							<svg
								className="w-4 h-4 text-white"
								fill="currentColor"
								viewBox="0 0 20 20"
							>
								<path d="M10 18a8 8 0 100-16 8 8 0 000 16zM9.555 7.168A1 1 0 008 8v4a1 1 0 001.555.832l3-2a1 1 0 000-1.664l-3-2z" />
							</svg>
						</div>
					</Link>
					<div className="hidden md:flex flex-1 justify-center px-4">
						{showSearch && (
							<form onSubmit={handleSearch} className="w-full max-w-lg">
								<div className="relative">
									<input
										type="text"
										value={q}
										onChange={(e) => setQ(e.target.value)}
										onFocus={() => setShowHistory(true)}
										onBlur={() => setTimeout(() => setShowHistory(false), 150)}
										onKeyDown={handleSearchKeyDown}
										role="combobox"
										aria-autocomplete="list"
										aria-expanded={dropdownVisible}
										placeholder="搜索视频..."
										className="w-full pl-4 pr-9 py-1.5 rounded-full border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-[#2a2a2a] dark:text-gray-100 dark:placeholder-gray-500 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-primary-400 focus:bg-white dark:focus:bg-[#333] transition-all"
									/>
									<button
										type="submit"
										className="absolute right-2.5 top-1/2 -translate-y-1/2 text-gray-400 hover:text-primary-600 transition-colors"
									>
										<Search className="w-3.5 h-3.5" />
									</button>
									{searchDropdown}
								</div>
							</form>
						)}
					</div>
					<div className="flex flex-shrink-0 items-center gap-1 pr-3 sm:gap-2 sm:pr-4">
						{!authPage && (
							<Link
								href={uploadHref}
								className="hidden items-center gap-1 rounded-lg px-2 py-1 text-sm font-medium text-gray-600 transition-colors hover:bg-gray-50 hover:text-primary-600 dark:text-gray-300 dark:hover:bg-gray-800 dark:hover:text-primary-400 md:flex"
							>
								<Upload className="w-4 h-4" />
								<span className="hidden md:block">上传</span>
							</Link>
						)}
						{user && !authPage ? (
							<>
								<ThemeToggle />
								<NotificationBell />
								<Link
									href="/profile"
									className="w-8 h-8 rounded-full overflow-hidden bg-primary-100 dark:bg-primary-900/30 flex items-center justify-center hover:ring-2 hover:ring-primary-300 transition-all"
									title="个人设置"
								>
									{user.avatar ? (
										<img
											src={`/uploads/${user.avatar}`}
											alt=""
											className="w-full h-full object-cover"
											loading="lazy"
										/>
									) : (
										<span className="text-sm font-semibold text-primary-700">
											{user.username.charAt(0).toUpperCase()}
										</span>
									)}
								</Link>
								<button
									onClick={handleLogout}
									className="px-3 py-1.5 text-sm text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 rounded-lg transition-colors"
									title="退出登录"
								>
									退出
								</button>
							</>
						) : (
							<>
								<ThemeToggle />
								{!user && (
									<>
										<Link
											href="/login"
											className="inline-flex min-h-9 items-center rounded-lg border border-gray-200 px-3 text-sm font-medium text-gray-700 hover:bg-gray-100 hover:text-primary-600 dark:border-gray-700 dark:text-gray-200 dark:hover:bg-gray-800 dark:hover:text-primary-400"
										>
											登录
										</Link>
										<Link
											href="/register"
											className="inline-flex min-h-9 items-center whitespace-nowrap rounded-lg bg-primary-600 px-3 py-1.5 text-sm font-medium text-white transition-colors hover:bg-primary-700"
										>
											注册
										</Link>
									</>
								)}
							</>
						)}
					</div>
				</div>
				{showSearch && (
					<div className="md:hidden px-4 pb-2">
						<form onSubmit={handleSearch} className="relative">
							<input
								type="text"
								value={q}
								onChange={(e) => setQ(e.target.value)}
								onFocus={() => setShowHistory(true)}
								onBlur={() => setTimeout(() => setShowHistory(false), 150)}
								onKeyDown={handleSearchKeyDown}
								role="combobox"
								aria-autocomplete="list"
								aria-expanded={dropdownVisible}
								placeholder="搜索视频..."
								className="w-full pl-4 pr-9 py-1.5 rounded-full border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-[#2a2a2a] dark:text-gray-100 dark:placeholder-gray-500 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 transition-all"
							/>
							<button
								type="submit"
								className="absolute right-2.5 top-1/2 -translate-y-1/2 text-gray-400 hover:text-primary-600"
							>
								<Search className="w-3.5 h-3.5" />
							</button>
							{searchDropdown}
						</form>
					</div>
				)}
			</header>

			{hasMobileNavigation(pathname) && (
				<nav
					aria-label="移动端主导航"
					className="fixed bottom-0 left-0 right-0 z-50 flex border-t border-gray-200 bg-white pb-[env(safe-area-inset-bottom)] dark:border-gray-800 dark:bg-[#0f0f0f] md:hidden"
				>
					{[
						{
							key: "home",
							href: "/",
							label: "首页",
							d: "M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6",
						},
						{
							key: "categories",
							href: "/categories",
							label: "分类",
							d: "M3 3h7v7H3zM14 3h7v7h-7zM14 14h7v7h-7zM3 14h7v7H3z",
						},
						{
							key: "search",
							href: "/search",
							label: "搜索",
							d: "M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z",
						},
						{
							key: "upload",
							href: uploadHref,
							label: "上传",
							d: "M12 4v16m8-8H4",
						},
						...(user
							? [
									{
										key: "account",
										href: "/profile",
										label: "我的",
										d: "M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z",
									},
								]
							: []),
					].map((item) => (
						<Link
							key={item.label}
							href={item.href}
							aria-current={
								item.key === activeMobileNavKey ? "page" : undefined
							}
							className={`flex min-h-16 flex-1 flex-col items-center justify-center py-1.5 text-xs transition-colors ${
								item.key === activeMobileNavKey
									? "font-medium text-primary-600"
									: "text-gray-500"
							}`}
						>
							<span
								className={`mb-0.5 flex h-8 w-8 items-center justify-center rounded-full ${
									item.key === "upload"
										? "bg-primary-600 text-white shadow-sm"
										: ""
								}`}
							>
								<svg
									className="h-5 w-5"
									fill="none"
									stroke="currentColor"
									viewBox="0 0 24 24"
								>
									<path
										strokeLinecap="round"
										strokeLinejoin="round"
										strokeWidth={2}
										d={item.d}
									/>
								</svg>
							</span>
							<span className="leading-4">{item.label}</span>
						</Link>
					))}
				</nav>
			)}
		</>
	);
}
