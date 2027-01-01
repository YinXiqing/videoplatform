"use client";
import { Users } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { RequireAuth } from "@/components/AuthGuard";
import ContentLoadingOverlay from "@/components/ContentLoadingOverlay";
import EmptyState from "@/components/EmptyState";
import RequestErrorState from "@/components/RequestErrorState";
import VideoCard from "@/components/VideoCard";
import { VideoGridSkeleton } from "@/components/VideoSkeletons";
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

export default function SubscriptionsPage() {
	const [videos, setVideos] = useState<Video[]>([]);
	const [loading, setLoading] = useState(true);
	const [page, setPage] = useState(1);
	const [totalPages, setTotalPages] = useState(1);
	const [loadError, setLoadError] = useState(false);

	const fetchVideos = useCallback(async (p: number) => {
		setLoading(true);
		setLoadError(false);
		try {
			const res = await api.get("/follow/feed", {
				params: { page: p, per_page: 12 },
			});
			setVideos(res.data.videos);
			setTotalPages(res.data.pages);
		} catch (error) {
			console.error("Failed to load subscription feed:", error);
			setLoadError(true);
		} finally {
			setLoading(false);
		}
	}, []);

	useEffect(() => {
		fetchVideos(page);
	}, [fetchVideos, page]);

	const videoGrid = (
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
	);
	const errorState = (
		<RequestErrorState
			title="订阅内容加载失败"
			description="请检查网络连接后重试。"
			onRetry={() => fetchVideos(page)}
		/>
	);

	return (
		<RequireAuth>
			<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f] py-8">
				<div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
					<h1 className="text-2xl font-bold text-gray-900 dark:text-gray-100 mb-6">
						订阅内容
					</h1>

					{loading && videos.length === 0 ? (
						<VideoGridSkeleton />
					) : loadError && videos.length === 0 ? (
						errorState
					) : videos.length === 0 ? (
						<EmptyState
							icon={Users}
							title="订阅动态暂时为空"
							description="关注的作者发布新视频后，会显示在这里。"
						>
							<Link
								href="/"
								className="inline-flex min-h-10 items-center rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-700"
							>
								去发现视频
							</Link>
						</EmptyState>
					) : (
						<>
							<ContentLoadingOverlay active={loading} label="正在更新订阅内容">
								{videoGrid}
							</ContentLoadingOverlay>
							{loadError && errorState}
							{totalPages > 1 && (
								<div className="flex justify-center items-center gap-2 mt-8">
									<button
										type="button"
										onClick={() => setPage((p) => Math.max(1, p - 1))}
										disabled={loading || page === 1}
										className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-600 rounded-lg disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-800"
									>
										上一页
									</button>
									<span className="text-sm text-gray-500 dark:text-gray-400">
										{page} / {totalPages}
									</span>
									<button
										type="button"
										onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
										disabled={loading || page === totalPages}
										className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-600 rounded-lg disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-800"
									>
										下一页
									</button>
								</div>
							)}
						</>
					)}
				</div>
			</div>
		</RequireAuth>
	);
}
