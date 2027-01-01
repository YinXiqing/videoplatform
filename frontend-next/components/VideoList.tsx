"use client";
import { Video as VideoIcon } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import ContentLoadingOverlay, {
	LoadingStatus,
} from "@/components/ContentLoadingOverlay";
import EmptyState from "@/components/EmptyState";
import RequestErrorState from "@/components/RequestErrorState";
import VideoCard from "@/components/VideoCard";
import { VideoGridSkeleton } from "@/components/VideoSkeletons";
import {
	VIDEO_GRID_COLUMNS,
	VIDEO_GRID_GAPS,
	WIDE_VIDEO_GRID_COLUMNS,
} from "@/components/video-grid-layout";
import api from "@/lib/api";
import type { Video } from "@/types";

const PER_PAGE = 12;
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

interface VideoListProps {
	initialVideos: Video[];
	initialTags: string[];
	initialHasMore: boolean;
	initialLoadError?: boolean;
	category?: string;
	categoryName?: string;
	categoryDescription?: string | null;
}

export default function VideoList({
	initialVideos,
	initialTags,
	initialHasMore,
	initialLoadError = false,
	category = "",
	categoryName,
	categoryDescription,
}: VideoListProps) {
	const [videos, setVideos] = useState<Video[]>(initialVideos);
	const [allTags, setAllTags] = useState<string[]>(initialTags);
	const searchParams = useSearchParams();
	const router = useRouter();
	const pathname = usePathname();
	const activeTag = searchParams.get("tag") || "";
	const requestedSort = searchParams.get("sort") || "newest";
	const sortBy =
		category && requestedSort !== "popular" ? "newest" : requestedSort;
	const [page, setPage] = useState(1);
	const [hasMore, setHasMore] = useState(initialHasMore);
	const [loadingMore, setLoadingMore] = useState(false);
	const [refreshing, setRefreshing] = useState(false);
	const [loadError, setLoadError] = useState(initialLoadError);
	const [showBackTop, setShowBackTop] = useState(false);
	const sentinelRef = useRef<HTMLDivElement>(null);
	const requestIdRef = useRef(0);
	const activeRequestRef = useRef<{
		id: number;
		controller: AbortController;
	} | null>(null);
	const stateRef = useRef({
		page,
		activeTag,
		sortBy,
		category,
		hasMore,
		loadingMore,
		loadError,
	});
	stateRef.current = {
		page,
		activeTag,
		sortBy,
		category,
		hasMore,
		loadingMore,
		loadError,
	};

	const fetchVideos = useCallback(
		async (p: number, tag: string, sort: string, replace: boolean) => {
			if (!replace && activeRequestRef.current) return;
			activeRequestRef.current?.controller.abort();
			const requestId = ++requestIdRef.current;
			const controller = new AbortController();
			activeRequestRef.current = { id: requestId, controller };

			setLoadingMore(true);
			setRefreshing(replace);
			setLoadError(false);
			try {
				const params: Record<string, any> = {
					page: p,
					per_page: PER_PAGE,
					sort,
				};
				if (tag) params.tag = tag;
				if (category) params.category = category;
				const res =
					sort === "hot"
						? await api.get("/video/hot", {
								params: { page: p, per_page: PER_PAGE, window: "24h" },
								signal: controller.signal,
							})
						: await api.get("/video/list", {
								params,
								signal: controller.signal,
							});
				if (activeRequestRef.current?.id !== requestId) return;
				const { videos: newVids, pages } = res.data;
				setVideos((prev) => (replace ? newVids : [...prev, ...newVids]));
				setHasMore(p < pages);
				const tagSet = new Set<string>();
				newVids.forEach((v: Video) =>
					(v.tags || []).forEach(
						(t: string) => t.trim() && tagSet.add(t.trim()),
					),
				);
				if (tagSet.size > 0)
					setAllTags((prev) => [...new Set([...prev, ...tagSet])]);
				setLoadError(false);
			} catch {
				if (
					activeRequestRef.current?.id === requestId &&
					!controller.signal.aborted
				) {
					setLoadError(true);
				}
			} finally {
				if (activeRequestRef.current?.id === requestId) {
					activeRequestRef.current = null;
					setLoadingMore(false);
					setRefreshing(false);
				}
			}
		},
		[category],
	);

	useEffect(
		() => () => {
			activeRequestRef.current?.controller.abort();
			activeRequestRef.current = null;
		},
		[],
	);

	// 首次挂载跳过重拉（SSR 已提供第一页数据）；之后切换筛选时重新拉取并回顶
	const firstRenderRef = useRef(true);
	useEffect(() => {
		if (firstRenderRef.current) {
			firstRenderRef.current = false;
			return;
		}
		setPage(1);
		fetchVideos(1, activeTag, sortBy, true);
		window.scrollTo({ top: 0 });
	}, [activeTag, sortBy, category, fetchVideos]);

	// 无限滚动
	useEffect(() => {
		const sentinel = sentinelRef.current;
		if (!sentinel) return;
		const obs = new IntersectionObserver(
			(entries) => {
				if (!entries[0].isIntersecting) return;
				const { page, activeTag, sortBy, hasMore, loadingMore, loadError } =
					stateRef.current;
				if (!hasMore || loadingMore || loadError || activeRequestRef.current)
					return;
				const next = page + 1;
				setPage(next);
				fetchVideos(next, activeTag, sortBy, false);
			},
			{ threshold: 0.1 },
		);
		obs.observe(sentinel);
		return () => obs.disconnect();
	}, [fetchVideos]);

	// 回到顶部：监听滚动位置
	useEffect(() => {
		const onScroll = () => {
			setShowBackTop(window.scrollY > 800);
		};
		window.addEventListener("scroll", onScroll, { passive: true });
		return () => window.removeEventListener("scroll", onScroll);
	}, []);

	const scrollToTop = () => {
		window.scrollTo({ top: 0, behavior: "smooth" });
	};
	const retryFromFirstPage = () => {
		setPage(1);
		fetchVideos(1, activeTag, sortBy, true);
	};
	const clearTagFilter = () => {
		const params = new URLSearchParams(searchParams.toString());
		params.delete("tag");
		const query = params.toString();
		router.push(query ? `${pathname}?${query}` : pathname);
	};
	const setCategoryFilter = (key: string, value: string) => {
		const params = new URLSearchParams(searchParams.toString());
		if (value) params.set(key, value);
		else params.delete(key);
		const query = params.toString();
		router.push(query ? `${pathname}?${query}` : pathname);
	};
	const videoGrid = (
		<div
			className={`grid ${category ? VIDEO_GRID_COLUMNS : WIDE_VIDEO_GRID_COLUMNS} ${VIDEO_GRID_GAPS}`}
		>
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
	);

	return (
		<>
			{category && categoryName && (
				<section
					aria-label="分类信息与筛选"
					className="mb-5 rounded-xl border border-gray-200 bg-white p-4 shadow-sm dark:border-gray-800 dark:bg-[#1f1f1f] sm:p-5"
				>
					<div className="mb-4 flex items-start justify-between gap-4">
						<div className="min-w-0">
							<p className="mb-1 text-xs font-medium tracking-wide text-primary-600 dark:text-primary-400">
								视频分类
							</p>
							<h1 className="break-words text-2xl font-bold text-gray-900 dark:text-gray-100 sm:text-3xl">
								{categoryName}
							</h1>
							{categoryDescription && (
								<p className="mt-1.5 max-w-3xl text-sm leading-6 text-gray-500 dark:text-gray-400">
									{categoryDescription}
								</p>
							)}
						</div>
						<Link
							href="/categories"
							className="inline-flex min-h-9 shrink-0 items-center rounded-lg border border-gray-300 px-3 text-xs font-medium text-gray-600 transition-colors hover:bg-gray-100 dark:border-gray-700 dark:text-gray-300 dark:hover:bg-[#2a2a2a] sm:text-sm"
						>
							全部分类
						</Link>
					</div>
					<div className="flex flex-col gap-3 border-t border-gray-200 pt-3 dark:border-gray-800 sm:gap-2">
						<fieldset
							aria-label="分类排序方式"
							className="m-0 flex min-w-0 items-center gap-2 overflow-x-auto border-0 p-0 scrollbar-none"
						>
							<legend className="sr-only">排序</legend>
							<span className="shrink-0 text-sm text-gray-500 dark:text-gray-400">
								排序
							</span>
							{[
								{ value: "newest", label: "最新" },
								{ value: "popular", label: "最热" },
							].map((option) => (
								<button
									key={option.value}
									type="button"
									aria-pressed={sortBy === option.value}
									onClick={() =>
										setCategoryFilter(
											"sort",
											option.value === "newest" ? "" : option.value,
										)
									}
									className={`inline-flex min-h-9 shrink-0 items-center rounded-full px-3 text-sm transition-colors ${
										sortBy === option.value
											? "bg-primary-600 text-white"
											: "bg-gray-100 text-gray-600 hover:bg-gray-200 dark:bg-[#2a2a2a] dark:text-gray-400 dark:hover:bg-[#333]"
									}`}
								>
									{option.label}
								</button>
							))}
						</fieldset>
						{allTags.length > 0 && (
							<fieldset
								aria-label="按标签筛选"
								className="m-0 flex min-w-0 flex-col gap-2 border-0 p-0 sm:flex-row sm:items-center"
							>
								<legend className="sr-only">按标签筛选</legend>
								<span className="shrink-0 text-sm text-gray-500 dark:text-gray-400">
									标签
								</span>
								<div className="flex min-w-0 items-center gap-2 overflow-x-auto py-1 scrollbar-none sm:flex-1">
									<button
										type="button"
										aria-pressed={!activeTag}
										onClick={() => setCategoryFilter("tag", "")}
										className={`inline-flex min-h-9 shrink-0 items-center rounded-full px-3 text-xs transition-colors ${
											!activeTag
												? "bg-primary-100 text-primary-700 dark:bg-primary-900/30 dark:text-primary-300"
												: "bg-gray-100 text-gray-500 hover:bg-gray-200 dark:bg-[#2a2a2a] dark:text-gray-400 dark:hover:bg-[#333]"
										}`}
									>
										全部
									</button>
									{allTags.map((tag) => (
										<button
											key={tag}
											type="button"
											aria-pressed={activeTag === tag}
											onClick={() =>
												setCategoryFilter("tag", activeTag === tag ? "" : tag)
											}
											className={`inline-flex min-h-9 shrink-0 items-center rounded-full px-3 text-xs transition-colors ${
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
					</div>
				</section>
			)}
			{videos.length === 0 && loadingMore ? (
				<VideoGridSkeleton count={4} columns={category ? "adaptive" : "wide"} />
			) : videos.length === 0 && loadError ? (
				<RequestErrorState
					title="视频加载失败"
					description="请检查网络连接后重试。"
					onRetry={retryFromFirstPage}
					retryLabel="重试加载"
				/>
			) : videos.length > 0 ? (
				<>
					<ContentLoadingOverlay active={refreshing} label="正在更新视频">
						{videoGrid}
					</ContentLoadingOverlay>
					<div
						ref={sentinelRef}
						className="mt-6 flex min-h-10 flex-col items-center justify-center"
					>
						{loadingMore && !refreshing && (
							<LoadingStatus
								label="正在加载更多视频"
								className="text-gray-500 dark:text-gray-400"
							/>
						)}
						{loadError && (
							<RequestErrorState
								title="视频加载失败"
								description="请检查网络连接后重试。"
								onRetry={retryFromFirstPage}
								retryLabel="重试加载"
							/>
						)}
						{!hasMore && !loadError && (
							<p className="text-gray-400 dark:text-gray-500 text-sm">
								已加载全部视频
							</p>
						)}
					</div>
				</>
			) : (
				<EmptyState
					icon={VideoIcon}
					title={
						activeTag
							? `没有找到标签「${activeTag}」的视频`
							: category
								? "该分类暂时没有视频"
								: "暂时没有视频"
					}
					description={
						activeTag
							? "清除标签筛选，继续浏览视频。"
							: category
								? "可以浏览其他分类，或稍后再来看看。"
								: "平台暂时没有可浏览的视频，可以先去看看分类。"
					}
				>
					{activeTag ? (
						<button
							type="button"
							onClick={clearTagFilter}
							className="inline-flex min-h-10 items-center rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-700"
						>
							清除标签筛选
						</button>
					) : (
						<Link
							href="/categories"
							className="inline-flex min-h-10 items-center rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-700"
						>
							浏览分类
						</Link>
					)}
				</EmptyState>
			)}

			{/* 回到顶部 */}
			{showBackTop && (
				<button
					onClick={scrollToTop}
					className="fixed bottom-20 md:bottom-6 right-6 z-40 w-10 h-10 bg-white dark:bg-[#2a2a2a] border border-gray-200 dark:border-gray-700 rounded-full shadow-lg flex items-center justify-center hover:shadow-xl hover:scale-110 transition-all"
					aria-label="回到顶部"
				>
					<svg
						className="w-5 h-5 text-gray-600 dark:text-gray-400"
						fill="none"
						stroke="currentColor"
						viewBox="0 0 24 24"
					>
						<path
							strokeLinecap="round"
							strokeLinejoin="round"
							strokeWidth={2}
							d="M5 10l7-7m0 0l7 7m-7-7v18"
						/>
					</svg>
				</button>
			)}
		</>
	);
}
