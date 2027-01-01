"use client";
import { useQuery } from "@tanstack/react-query";
import {
	ChevronDown,
	Flag,
	Heart,
	History,
	LayoutGrid,
	Rss,
	Shield,
	User,
	Video,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/contexts/AuthContext";
import { useSidebar } from "@/contexts/SidebarContext";
import api from "@/lib/api";
import { isAuthPath } from "@/lib/navigation";

export default function Sidebar() {
	const { user, isAdmin } = useAuth();
	const pathname = usePathname();
	const authPage = isAuthPath(pathname);
	const { open } = useSidebar();
	const [meOpen, setMeOpen] = useState(true);
	const [hasNew, setHasNew] = useState(false);

	// 订阅列表：react-query 缓存（key 带 user.id 防止串用户），5 分钟内复用
	const { data: subscriptions = [] } = useQuery({
		queryKey: ["follow-list", user?.id],
		queryFn: async () => {
			const r = await api.get("/follow/list");
			return r.data.users as {
				id: number;
				username: string;
				avatar: string | null;
			}[];
		},
		enabled: !!user && !authPage,
		staleTime: 5 * 60 * 1000,
	});

	// 订阅动态红点：查最新内容，进入页面后标记已读
	useEffect(() => {
		if (authPage || !user) {
			setHasNew(false);
			return;
		}
		if (pathname.startsWith("/subscriptions")) {
			setHasNew(false);
			api.post("/follow/feed/seen").catch(() => {});
			return;
		}
		api
			.get("/follow/feed", { params: { per_page: 1 } })
			.then((r) => setHasNew(!!r.data.has_new))
			.catch(() => {});
	}, [authPage, user, pathname]);

	const isActive = (href: string) =>
		pathname === href || pathname.startsWith(`${href}/`);

	// 文字标签：始终渲染（配合 nav 固定宽度，不引发重排），开合时淡入淡出
	const labelCls = `truncate whitespace-nowrap transition-opacity duration-200 ${
		open ? "opacity-100 delay-100" : "opacity-0"
	}`;
	// 分组区块（标题/列表容器）：展开渐显、收起渐隐并收起高度
	const sectionCls = `overflow-hidden transition-all duration-300 ease-in-out ${
		open ? "max-h-96 opacity-100" : "max-h-0 opacity-0"
	}`;

	const navItem = (
		href: string,
		icon: React.ReactNode,
		label: string,
		badge = false,
	) => {
		return (
			<Link
				href={href}
				title={open ? undefined : label}
				className={`flex items-center gap-3 rounded-lg text-sm transition-colors px-0 py-2 ${
					isActive(href)
						? "bg-primary-50 dark:bg-primary-900/20 text-primary-600 dark:text-primary-400 font-medium"
						: "text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800"
				}`}
			>
				{/* 固定 48px 图标槽：开合状态图标位置不变，消除跳变 */}
				<span className="relative w-12 flex justify-center shrink-0">
					<span className="relative">
						{icon}
						{badge && (
							<span className="absolute -top-0.5 -right-0.5 w-2.5 h-2.5 bg-red-500 rounded-full border-2 border-white dark:border-[#0f0f0f]" />
						)}
					</span>
				</span>
				<span className={`${labelCls} flex-1`}>{label}</span>
			</Link>
		);
	};

	if (authPage) return null;

	return (
		<aside
			className={`hidden md:flex flex-col h-[calc(100vh-3.5rem)] sticky top-14 bg-white dark:bg-[#0f0f0f] overflow-hidden shrink-0 transition-[width] duration-300 ease-in-out ${
				open ? "w-60" : "w-16"
			}`}
		>
			{/* nav 恒为 w-60：宽度动画期间文字不重排，由 aside 裁剪 */}
			<nav className="flex-1 overflow-y-auto overflow-x-hidden px-2 py-2 space-y-1 w-60 scrollbar-thin">
				{navItem("/", <HomeIcon />, "首页")}

				{user &&
					navItem(
						"/subscriptions",
						<Rss className="w-5 h-5" />,
						"订阅动态",
						hasNew,
					)}

				{/* 分类不逐一列出：统一入口到 /categories 索引页 */}
				{navItem("/categories", <LayoutGrid className="w-5 h-5" />, "分类")}

				{user && (
					<div className={sectionCls}>
						<div className="pt-3 pb-1">
							<p className="text-xs font-medium text-gray-400 dark:text-gray-500 px-3 uppercase tracking-wider">
								已订阅作者
							</p>
						</div>
						{subscriptions.length > 0 ? (
							subscriptions.slice(0, 10).map((s) => (
								<Link
									key={s.id}
									href={`/user/${s.id}`}
									title={s.username}
									className="flex items-center gap-3 px-3 py-1.5 rounded-lg text-sm text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors"
								>
									<div className="w-6 h-6 rounded-full bg-primary-100 dark:bg-primary-900/30 flex items-center justify-center shrink-0 overflow-hidden">
										{s.avatar ? (
											<img
												src={`/uploads/${s.avatar}`}
												alt=""
												className="w-full h-full object-cover"
												loading="lazy"
											/>
										) : (
											<span className="text-xs font-semibold text-primary-700 dark:text-primary-400">
												{s.username.charAt(0).toUpperCase()}
											</span>
										)}
									</div>
									<span className="truncate whitespace-nowrap">
										{s.username}
									</span>
								</Link>
							))
						) : (
							<p className="px-3 py-1.5 text-xs text-gray-400 dark:text-gray-500">
								暂无订阅
							</p>
						)}
					</div>
				)}

				{user && (
					<>
						<div
							className={`overflow-hidden transition-all duration-300 ease-in-out ${
								open ? "max-h-10 pt-3 pb-1 opacity-100" : "max-h-0 opacity-0"
							}`}
						>
							<div className="flex items-center justify-between px-3">
								<p className="text-xs font-medium text-gray-400 dark:text-gray-500 uppercase tracking-wider">
									我
								</p>
								<button
									onClick={() => setMeOpen(!meOpen)}
									className="text-gray-400 hover:text-gray-600"
								>
									<ChevronDown
										className={`w-4 h-4 transition-transform ${
											meOpen ? "" : "-rotate-90"
										}`}
									/>
								</button>
							</div>
						</div>
						{(open ? meOpen : true) && (
							<>
								{navItem(
									`/user/${user.id}`,
									<User className="w-5 h-5" />,
									"我的频道",
								)}
								{navItem(
									"/history",
									<History className="w-5 h-5" />,
									"历史记录",
								)}
								{navItem(
									"/favorites",
									<Heart className="w-5 h-5" />,
									"我的收藏",
								)}
								{navItem(
									"/my-videos",
									<Video className="w-5 h-5" />,
									"我的视频",
								)}
								{navItem(
									"/my-reports",
									<Flag className="w-5 h-5" />,
									"我的举报",
								)}
								{isAdmin() &&
									navItem("/admin", <Shield className="w-5 h-5" />, "管理后台")}
							</>
						)}
					</>
				)}
			</nav>
		</aside>
	);
}

function HomeIcon() {
	return (
		<svg
			className="w-5 h-5 shrink-0"
			fill="none"
			stroke="currentColor"
			viewBox="0 0 24 24"
		>
			<path
				strokeLinecap="round"
				strokeLinejoin="round"
				strokeWidth={2}
				d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6"
			/>
		</svg>
	);
}
