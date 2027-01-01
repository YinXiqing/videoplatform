"use client";
import { Search, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import ContentLoadingOverlay from "@/components/ContentLoadingOverlay";
import EmptyState from "@/components/EmptyState";
import RequestErrorState from "@/components/RequestErrorState";
import VideoCard from "@/components/VideoCard";
import { VideoGridSkeleton } from "@/components/VideoSkeletons";
import {
	VIDEO_GRID_COLUMNS,
	VIDEO_GRID_GAPS,
} from "@/components/video-grid-layout";
import api from "@/lib/api";
import type { Video } from "@/types";

const fmt = (s: number) =>
	s >= 1e6
		? `${(s / 1e6).toFixed(1)}M`
		: s >= 1e3
			? `${(s / 1e3).toFixed(1)}K`
			: String(s);
const dur = (s: number) =>
	s
		? `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`
		: "00:00";

const SORTS = [
	{ key: "newest", label: "最新" },
	{ key: "popular", label: "最热" },
];

interface SearchResultsProps {
	initialVideos: Video[];
	initialTotal: number;
	initialPages: number;
	initialTags: string[];
	query: string;
	initialLoadError?: boolean;
}

function SearchResultsInner({
	initialVideos,
	initialTotal,
	initialPages,
	initialTags,
	query,
	initialLoadError = false,
}: SearchResultsProps) {
	const [videos, setVideos] = useState<Video[]>(initialVideos);
	const [total, setTotal] = useState(initialTotal);
	const [totalPages, setTotalPages] = useState(initialPages);
	const [allTags, setAllTags] = useState<string[]>(initialTags);
	const searchUrlParams = useSearchParams();
	const router = useRouter();
	const sortBy = searchUrlParams.get("sort") || "newest";
	// 标签筛选与 URL 同步（刷新/分享不丢失），SSR 已按 tag 过滤首屏数据
	const activeTag = searchUrlParams.get("tag") || "";
	const hasSearchConditions = Boolean(
		query.trim() || activeTag || sortBy !== "newest",
	);
	const [page, setPage] = useState(1);
	const [loading, setLoading] = useState(false);
	const [loadError, setLoadError] = useState(initialLoadError);
	const firstRenderRef = useRef(true);
	const lastQueryRef = useRef(query);

	const search = useCallback(
		async (p: number, sort: string, tag: string) => {
			setLoading(true);
			setLoadError(false);
			try {
				const params: Record<string, any> = {
					search: query,
					sort,
					page: p,
					per_page: 12,
				};
				if (tag) params.tag = tag;
				const res = await api.get("/video/list", { params });
				setVideos(res.data.videos);
				setTotal(res.data.total);
				setTotalPages(res.data.pages);
				const tagSet = new Set<string>();
				res.data.videos.forEach((v: Video) =>
					(v.tags || []).forEach(
						(t: string) => t.trim() && tagSet.add(t.trim()),
					),
				);
				if (tagSet.size > 0)
					setAllTags((prev) => [...new Set([...prev, ...tagSet])]);
			} catch {
				setLoadError(true);
			} finally {
				setLoading(false);
			}
		},
		[query],
	);

	// 单一请求入口：query 变化时重置并搜索；筛选/翻页变化时按需搜索；首帧用 SSR 数据跳过
	useEffect(() => {
		const queryChanged = lastQueryRef.current !== query;
		lastQueryRef.current = query;
		if (queryChanged) {
			setPage(1);
			search(1, sortBy, "");
			return;
		}
		if (firstRenderRef.current) {
			firstRenderRef.current = false;
			return;
		}
		search(page, sortBy, activeTag);
	}, [page, sortBy, activeTag, search, query]);

	const setSort = (key: string) => {
		const params = new URLSearchParams(searchUrlParams.toString());
		if (key === "newest") params.delete("sort");
		else params.set("sort", key);
		router.push(`?${params.toString()}`);
	};

	const scrollTop = () => window.scrollTo({ top: 0 });
	const clearSearchConditions = () => router.push("/search");
	const searchErrorState = (
		<RequestErrorState
			title="搜索失败"
			description="请检查网络连接后重试。"
			onRetry={() => search(page, sortBy, activeTag)}
		/>
	);

	return (
		<div className="min-h-screen bg-gray-50 py-6 dark:bg-[#0f0f0f] sm:py-8">
			<div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 2xl:max-w-[96rem]">
				<div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
					<div className="min-w-0">
						<h1 className="break-words text-2xl font-bold text-gray-900 dark:text-gray-100 sm:text-3xl">
							{query.trim() ? (
								<>
									搜索「
									<span className="text-primary-600 dark:text-primary-400">
										{query}
									</span>
									」
								</>
							) : (
								"全部视频"
							)}
						</h1>
						<p
							aria-live="polite"
							className="mt-1.5 text-sm text-gray-500 dark:text-gray-400"
						>
							共{" "}
							<strong className="font-semibold text-gray-900 dark:text-gray-100">
								{total}
							</strong>{" "}
							个结果
							{activeTag && <span className="ml-2">· 标签「{activeTag}」</span>}
						</p>
					</div>
					{hasSearchConditions && (
						<button
							type="button"
							onClick={clearSearchConditions}
							className="inline-flex min-h-10 shrink-0 items-center gap-1.5 self-start rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm font-medium text-gray-600 transition-colors hover:bg-gray-100 dark:border-gray-700 dark:bg-[#1f1f1f] dark:text-gray-300 dark:hover:bg-[#2a2a2a] sm:self-auto"
						>
							<X className="h-4 w-4" aria-hidden="true" />
							清除搜索条件
						</button>
					)}
				</div>

				<section
					aria-label="搜索筛选条件"
					className="mb-5 flex flex-col gap-3 rounded-xl border border-gray-200 bg-white p-3 shadow-sm dark:border-gray-800 dark:bg-[#1f1f1f] sm:p-4 md:sticky md:top-14 md:z-20 md:shadow-md lg:flex-row lg:items-center lg:justify-between"
				>
					<fieldset
						aria-label="排序方式"
						className="m-0 flex shrink-0 items-center gap-2 border-0 p-0"
					>
						<span className="mr-1 text-sm text-gray-500 dark:text-gray-400">
							排序
						</span>
						{SORTS.map((s) => (
							<button
								key={s.key}
								type="button"
								aria-pressed={sortBy === s.key}
								onClick={() => setSort(s.key)}
								disabled={loading}
								className={`inline-flex min-h-9 items-center rounded-full px-3 text-sm transition-colors disabled:cursor-wait disabled:opacity-60 ${
									sortBy === s.key
										? "bg-primary-600 text-white"
										: "bg-gray-100 text-gray-600 hover:bg-gray-200 dark:bg-[#2a2a2a] dark:text-gray-400 dark:hover:bg-[#333]"
								}`}
							>
								{s.label}
							</button>
						))}
					</fieldset>
					{allTags.length > 0 && (
						<fieldset
							aria-label="按标签筛选"
							className="m-0 flex min-w-0 flex-col gap-2 border-0 p-0 sm:flex-row sm:items-center lg:flex-1 lg:justify-end"
						>
							<span className="shrink-0 text-sm text-gray-500 dark:text-gray-400">
								标签
							</span>
							<div className="flex min-w-0 items-center gap-2 overflow-x-auto py-1 sm:flex-1 lg:max-w-full">
								{allTags.map((tag) => (
									<button
										key={tag}
										type="button"
										aria-pressed={activeTag === tag}
										disabled={loading}
										onClick={() => {
											const params = new URLSearchParams(
												searchUrlParams.toString(),
											);
											if (activeTag === tag) params.delete("tag");
											else params.set("tag", tag);
											router.push(`?${params.toString()}`);
										}}
										className={`inline-flex min-h-9 shrink-0 items-center rounded-full px-3 text-xs transition-colors disabled:cursor-wait disabled:opacity-60 ${
											activeTag === tag
												? "bg-primary-100 text-primary-700 dark:bg-primary-900/30 dark:text-primary-300"
												: "bg-gray-100 text-gray-500 hover:bg-gray-200 dark:bg-[#2a2a2a] dark:text-gray-400 dark:hover:bg-[#333]"
										}`}
									>
										{tag}
									</button>
								))}
							</div>
						</fieldset>
					)}
				</section>

				{loading && videos.length === 0 ? (
					<VideoGridSkeleton columns="adaptive" />
				) : loadError && videos.length === 0 ? (
					searchErrorState
				) : videos.length > 0 ? (
					<>
						<ContentLoadingOverlay active={loading} label="正在更新搜索结果">
							<div className={`grid ${VIDEO_GRID_COLUMNS} ${VIDEO_GRID_GAPS}`}>
								{videos.map((v, i) => (
									<VideoCard
										key={v.id}
										video={v}
										formatViews={fmt}
										formatDuration={dur}
										priority={i < 4}
									/>
								))}
							</div>
						</ContentLoadingOverlay>
						{loadError && searchErrorState}
						{totalPages > 1 && (
							<div className="flex justify-center mt-8 items-center gap-1">
								<button
									onClick={() => {
										setPage((p) => Math.max(1, p - 1));
										scrollTop();
									}}
									disabled={loading || page === 1}
									className="px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg disabled:opacity-50 hover:bg-gray-50 dark:hover:bg-gray-800 text-sm"
								>
									上一页
								</button>
								{(() => {
									const pages: (number | "...")[] = [];
									if (totalPages <= 7) {
										for (let i = 1; i <= totalPages; i++) pages.push(i);
									} else {
										pages.push(1);
										if (page > 3) pages.push("...");
										for (
											let i = Math.max(2, page - 1);
											i <= Math.min(totalPages - 1, page + 1);
											i++
										)
											pages.push(i);
										if (page < totalPages - 2) pages.push("...");
										pages.push(totalPages);
									}
									return pages.map((p, i) =>
										p === "..." ? (
											<span
												key={`e${i}`}
												className="w-10 h-10 flex items-center justify-center text-gray-400"
											>
												…
											</span>
										) : (
											<button
												key={p}
												onClick={() => {
													setPage(p);
													scrollTop();
												}}
												disabled={loading}
												className={`w-10 h-10 rounded-lg text-sm ${page === p ? "bg-primary-600 text-white" : "border border-gray-300 dark:border-gray-600 hover:bg-gray-50 dark:hover:bg-gray-800"}`}
											>
												{p}
											</button>
										),
									);
								})()}
								<button
									onClick={() => {
										setPage((p) => Math.min(totalPages, p + 1));
										scrollTop();
									}}
									disabled={loading || page === totalPages}
									className="px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg disabled:opacity-50 hover:bg-gray-50 dark:hover:bg-gray-800 text-sm"
								>
									下一页
								</button>
							</div>
						)}
					</>
				) : (
					<EmptyState
						icon={Search}
						title={
							query.trim()
								? `没有找到与「${query}」相关的视频`
								: activeTag
									? `没有找到标签「${activeTag}」下的视频`
									: "暂时没有视频"
						}
						description={
							query.trim()
								? "试试更短的关键词，或清除条件查看全部视频。"
								: hasSearchConditions
									? "可以清除筛选条件，或稍后再来看看。"
									: "稍后再来看看，或去首页发现视频。"
						}
					>
						{hasSearchConditions && (
							<button
								type="button"
								onClick={clearSearchConditions}
								className="inline-flex min-h-10 items-center rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-700"
							>
								清除全部条件
							</button>
						)}
						<Link
							href="/"
							className="inline-flex min-h-10 items-center rounded-lg border border-gray-300 px-4 py-2 text-sm font-medium text-gray-700 hover:bg-gray-100 dark:border-gray-700 dark:text-gray-300 dark:hover:bg-[#2a2a2a]"
						>
							返回首页
						</Link>
					</EmptyState>
				)}
			</div>
		</div>
	);
}

export default function SearchResults(props: SearchResultsProps) {
	return (
		<Suspense>
			<SearchResultsInner {...props} />
		</Suspense>
	);
}
