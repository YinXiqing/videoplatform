"use client";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, Filter, Search, X } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import api from "@/lib/api";

function useTags(enabled: boolean) {
	return useQuery({
		queryKey: ["tags"],
		queryFn: async () => {
			const res = await api.get("/video/list", {
				params: { page: 1, per_page: 50 },
			});
			const tagSet = new Set<string>();
			(res.data.videos || []).forEach((v: any) =>
				(v.tags || []).forEach((t: string) => t.trim() && tagSet.add(t.trim())),
			);
			return [...tagSet].sort((a, b) => a.localeCompare(b, "zh"));
		},
		staleTime: 5 * 60 * 1000,
		enabled,
	});
}

export default function TagBar() {
	const pathname = usePathname();
	const router = useRouter();
	const searchParams = useSearchParams();
	const activeTag = searchParams.get("tag") || "";
	const sortBy = searchParams.get("sort") || "newest";
	const [tagPanelOpen, setTagPanelOpen] = useState(false);
	const [tagQuery, setTagQuery] = useState("");
	const tagSearchInputRef = useRef<HTMLInputElement>(null);
	const tagFilterButtonRef = useRef<HTMLButtonElement>(null);
	const wasTagPanelOpen = useRef(false);

	// 仅在首页启用查询（TagBar 挂在全局 layout，其他页面不需要标签数据）
	const { data: tags = [] } = useTags(pathname === "/");

	useEffect(() => {
		if (tagPanelOpen) {
			tagSearchInputRef.current?.focus();
			wasTagPanelOpen.current = true;
		} else if (wasTagPanelOpen.current) {
			tagFilterButtonRef.current?.focus();
			wasTagPanelOpen.current = false;
		}
	}, [tagPanelOpen]);

	useEffect(() => {
		setTagPanelOpen(false);
	}, [pathname]);

	if (pathname !== "/") return null;

	const setParam = (key: string, value: string) => {
		const params = new URLSearchParams(searchParams.toString());
		if (value) params.set(key, value);
		else params.delete(key);
		router.push(`?${params.toString()}`);
	};

	const changeSort = (sort: string) => {
		if (sort === "newest") {
			router.push("/");
		} else if (sort === "popular") {
			setParam("sort", sort);
		} else if (sort === "hot") {
			// 热榜是全局排名，不兼容标签筛选。
			const params = new URLSearchParams(searchParams.toString());
			params.set("sort", sort);
			params.delete("tag");
			router.push(`?${params.toString()}`);
		}
	};

	const btn = (
		key: string,
		active: boolean,
		label: string,
		onClick: () => void,
		className = "",
	) => (
		<button
			key={key}
			type="button"
			onClick={onClick}
			aria-pressed={active}
			className={`inline-flex min-h-9 items-center justify-center rounded-full px-3 py-1.5 text-sm whitespace-nowrap transition-colors shrink-0 ${
				active
					? "bg-primary-600 text-white"
					: "bg-gray-100 dark:bg-[#2a2a2a] text-gray-600 dark:text-gray-400 hover:bg-gray-200 dark:hover:bg-gray-600"
			} ${className}`}
		>
			{label}
		</button>
	);
	const filteredTags = tags.filter((tag) =>
		tag.toLocaleLowerCase().includes(tagQuery.trim().toLocaleLowerCase()),
	);

	return (
		<>
			<div className="sticky top-14 z-20 border-b border-gray-200 bg-white shadow-sm dark:border-gray-800 dark:bg-[#0f0f0f]">
				<div className="px-4 sm:px-6 lg:px-4">
					<fieldset
						aria-label="视频筛选"
						className="m-0 flex min-w-0 items-center gap-2 overflow-x-auto border-0 p-0 py-1.5 scrollbar-none sm:gap-3 sm:py-2"
					>
						<div className="hidden shrink-0 items-center gap-3 sm:flex">
							{/* 排序 */}
							{btn(
								"sort-newest",
								activeTag === "" && sortBy === "newest",
								"最新",
								() => changeSort("newest"),
							)}
							{btn("sort-popular", sortBy === "popular", "最热", () =>
								changeSort("popular"),
							)}
							{btn("sort-hot", sortBy === "hot", "热榜", () =>
								changeSort("hot"),
							)}
						</div>
						<select
							aria-label="视频排序"
							value={sortBy}
							onChange={(event) => changeSort(event.target.value)}
							className="min-h-9 shrink-0 rounded-full border-0 bg-gray-100 px-3 text-sm text-gray-700 outline-none focus-visible:ring-2 focus-visible:ring-primary-500 dark:bg-[#2a2a2a] dark:text-gray-200 sm:hidden"
						>
							<option value="newest">最新</option>
							<option value="popular">最热</option>
							<option value="hot">热榜</option>
						</select>

						<div className="hidden h-5 w-px shrink-0 bg-gray-300 dark:bg-gray-700 sm:block" />

						<div className="hidden min-w-0 items-center gap-2 overflow-x-auto scrollbar-none sm:flex">
							{activeTag &&
								btn(
									activeTag,
									true,
									`${activeTag} ×`,
									() => setParam("tag", ""),
									"max-w-36 truncate",
								)}
							{btn("tag-all", !activeTag, "全部", () => setParam("tag", ""))}
							{tags
								.filter((tag) => tag !== activeTag)
								.map((tag) => btn(tag, false, tag, () => setParam("tag", tag)))}
						</div>

						<button
							ref={tagFilterButtonRef}
							type="button"
							aria-label={activeTag ? `标签筛选：${activeTag}` : "筛选标签"}
							aria-haspopup="dialog"
							aria-expanded={tagPanelOpen}
							onClick={() => {
								setTagQuery("");
								setTagPanelOpen(true);
							}}
							className={`inline-flex min-h-9 min-w-0 max-w-40 shrink-0 items-center gap-1.5 rounded-full px-3 text-sm sm:hidden ${
								activeTag
									? "bg-primary-600 text-white"
									: "bg-gray-100 text-gray-700 dark:bg-[#2a2a2a] dark:text-gray-200"
							}`}
						>
							<Filter className="h-4 w-4 shrink-0" />
							<span className="truncate">{activeTag || "标签"}</span>
							<ChevronDown className="h-4 w-4 shrink-0" />
						</button>
					</fieldset>
				</div>
			</div>

			{tagPanelOpen && (
				<div
					className="fixed inset-0 z-[60] flex items-end justify-center bg-black/50 sm:items-center sm:p-4"
					onClick={(event) => {
						if (event.target === event.currentTarget) setTagPanelOpen(false);
					}}
				>
					<section
						role="dialog"
						aria-modal="true"
						aria-labelledby="tag-filter-title"
						onKeyDown={(event) => {
							if (event.key === "Escape") {
								setTagPanelOpen(false);
								return;
							}
							if (event.key !== "Tab") return;
							const focusable =
								event.currentTarget.querySelectorAll<HTMLElement>(
									"button:not([disabled]), input:not([disabled])",
								);
							const first = focusable[0];
							const last = focusable[focusable.length - 1];
							if (event.shiftKey && document.activeElement === first) {
								event.preventDefault();
								last?.focus();
							} else if (!event.shiftKey && document.activeElement === last) {
								event.preventDefault();
								first?.focus();
							}
						}}
						className="w-full max-h-[85vh] overflow-hidden rounded-t-2xl bg-white p-4 pb-[calc(1rem+env(safe-area-inset-bottom))] shadow-xl dark:bg-[#1f1f1f] sm:max-w-lg sm:rounded-2xl sm:pb-4"
					>
						<div className="mb-4 flex items-center justify-between">
							<h2
								id="tag-filter-title"
								className="text-lg font-semibold text-gray-900 dark:text-gray-100"
							>
								筛选标签
							</h2>
							<button
								type="button"
								aria-label="关闭标签筛选"
								onClick={() => setTagPanelOpen(false)}
								className="flex h-9 w-9 items-center justify-center rounded-full text-gray-500 hover:bg-gray-100 dark:hover:bg-gray-700"
							>
								<X className="h-5 w-5" />
							</button>
						</div>
						<label htmlFor="tag-filter-search" className="sr-only">
							搜索标签
						</label>
						<div className="relative mb-3">
							<Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400" />
							<input
								ref={tagSearchInputRef}
								id="tag-filter-search"
								type="search"
								value={tagQuery}
								onChange={(event) => setTagQuery(event.target.value)}
								placeholder="搜索标签..."
								className="min-h-10 w-full rounded-lg border border-gray-300 bg-gray-50 pl-9 pr-3 text-sm text-gray-900 outline-none focus:border-primary-500 focus:ring-2 focus:ring-primary-500/20 dark:border-gray-700 dark:bg-[#2a2a2a] dark:text-gray-100"
							/>
						</div>
						<div className="mb-3 flex items-center justify-between">
							<p className="text-xs text-gray-500 dark:text-gray-400">
								{filteredTags.length} 个标签
							</p>
							{activeTag && (
								<button
									type="button"
									onClick={() => {
										setParam("tag", "");
										setTagPanelOpen(false);
									}}
									className="min-h-9 px-2 text-sm font-medium text-primary-600 hover:text-primary-700 dark:text-primary-400"
								>
									清除筛选
								</button>
							)}
						</div>
						<div className="grid max-h-[45vh] grid-cols-2 gap-2 overflow-y-auto pr-1 sm:grid-cols-3">
							{btn(
								"tag-all",
								!activeTag,
								"全部",
								() => {
									setParam("tag", "");
									setTagPanelOpen(false);
								},
								"w-full justify-start",
							)}
							{filteredTags.map((tag) =>
								btn(
									tag,
									activeTag === tag,
									tag,
									() => {
										setParam("tag", activeTag === tag ? "" : tag);
										setTagPanelOpen(false);
									},
									"w-full justify-start truncate",
								),
							)}
						</div>
						{filteredTags.length === 0 && (
							<p className="py-8 text-center text-sm text-gray-500 dark:text-gray-400">
								没有匹配的标签
							</p>
						)}
					</section>
				</div>
			)}
		</>
	);
}
