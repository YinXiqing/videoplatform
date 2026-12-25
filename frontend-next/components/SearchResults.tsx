"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import VideoCard from "@/components/VideoCard";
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
}

function SearchResultsInner({
	initialVideos,
	initialTotal,
	initialPages,
	initialTags,
	query,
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
	const [page, setPage] = useState(1);
	const [loading, setLoading] = useState(false);
	const [loadError, setLoadError] = useState(false);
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

	return (
		<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f] py-8">
			<div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
				{/* 排序 + 标签筛选 */}
				<div className="flex flex-wrap items-center gap-2 mb-6">
					{SORTS.map((s) => (
						<button
							key={s.key}
							type="button"
							onClick={() => setSort(s.key)}
							className={`px-3 py-1 rounded-full text-sm transition-colors ${
								sortBy === s.key
									? "bg-primary-600 text-white"
									: "bg-white dark:bg-[#1f1f1f] text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-[#2a2a2a]"
							}`}
						>
							{s.label}
						</button>
					))}
					<span className="text-sm text-gray-400 dark:text-gray-500 ml-2">
						「{query}」共 {total} 个结果
					</span>
				</div>
				{allTags.length > 0 && (
					<div className="flex flex-wrap items-center gap-2 mb-4">
						{allTags.map((tag) => (
							<button
								key={tag}
								type="button"
								onClick={() => {
									const params = new URLSearchParams(
										searchUrlParams.toString(),
									);
									if (activeTag === tag) params.delete("tag");
									else params.set("tag", tag);
									router.push(`?${params.toString()}`);
								}}
								className={`px-2.5 py-0.5 rounded-full text-xs transition-colors ${
									activeTag === tag
										? "bg-primary-100 dark:bg-primary-900/30 text-primary-700 dark:text-primary-300"
										: "bg-gray-100 dark:bg-[#2a2a2a] text-gray-500 dark:text-gray-400 hover:bg-gray-200 dark:hover:bg-[#333]"
								}`}
							>
								{tag}
							</button>
						))}
					</div>
				)}

				{loading ? (
					<div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-6">
						{[...Array(8)].map((_, i) => (
							<div
								key={i}
								className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm overflow-hidden animate-pulse"
							>
								<div className="aspect-video bg-gray-200 dark:bg-[#333]" />
								<div className="p-4">
									<div className="h-4 bg-gray-200 dark:bg-[#333] rounded w-3/4 mb-2" />
									<div className="h-3 bg-gray-200 dark:bg-[#333] rounded w-1/2" />
								</div>
							</div>
						))}
					</div>
				) : loadError ? (
					<div className="text-center py-16">
						<h3 className="text-lg font-medium text-gray-900 dark:text-gray-100 mb-2">
							搜索失败
						</h3>
						<button
							onClick={() => search(page, sortBy, activeTag)}
							className="bg-primary-600 text-white px-6 py-2 rounded-lg hover:bg-primary-700"
						>
							重试
						</button>
					</div>
				) : videos.length > 0 ? (
					<>
						<div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-6">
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
						{totalPages > 1 && (
							<div className="flex justify-center mt-8 items-center gap-1">
								<button
									onClick={() => {
										setPage((p) => Math.max(1, p - 1));
										scrollTop();
									}}
									disabled={page === 1}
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
									disabled={page === totalPages}
									className="px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg disabled:opacity-50 hover:bg-gray-50 dark:hover:bg-gray-800 text-sm"
								>
									下一页
								</button>
							</div>
						)}
					</>
				) : (
					<div className="text-center py-16">
						<h3 className="text-lg font-medium text-gray-900 dark:text-gray-100 mb-2">
							未找到与「{query}」相关的视频
						</h3>
						<Link
							href="/"
							className="bg-primary-600 text-white px-6 py-2 rounded-lg hover:bg-primary-700"
						>
							返回首页
						</Link>
					</div>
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
