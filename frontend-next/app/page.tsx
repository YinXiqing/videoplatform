import VideoList from "@/components/VideoList";
import { serverFetch } from "@/lib/server-api";
import type { Video } from "@/types";

async function getInitialVideos(sort: string) {
	try {
		const res = await serverFetch(
			sort === "hot"
				? "/api/video/hot?page=1&per_page=12&window=24h"
				: `/api/video/list?page=1&per_page=12&sort=${sort === "popular" ? "popular" : "newest"}`,
		);
		if (!res.ok) {
			console.error(`Failed to load home videos: HTTP ${res.status}`);
			return { videos: [], tags: [], hasMore: false, loadError: true };
		}
		const data = await res.json();
		const tagSet = new Set<string>();
		data.videos.forEach((v: Video) =>
			(v.tags || []).forEach((t: string) => t.trim() && tagSet.add(t.trim())),
		);
		return {
			videos: data.videos,
			tags: [...tagSet],
			hasMore: data.pages > 1,
			loadError: false,
		};
	} catch (error) {
		console.error("Failed to load home videos:", error);
		return { videos: [], tags: [], hasMore: false, loadError: true };
	}
}

export const metadata = { title: "首页 - 视频平台" };

export default async function Home({
	searchParams,
}: {
	searchParams: Promise<{ sort?: string }>;
}) {
	const { sort } = await searchParams;
	const { videos, tags, hasMore, loadError } = await getInitialVideos(
		sort || "newest",
	);

	return (
		<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f]">
			<section className="mx-auto px-4 sm:px-6 lg:px-4 py-4">
				<VideoList
					initialVideos={videos}
					initialTags={tags}
					initialHasMore={hasMore}
					initialLoadError={loadError}
				/>
			</section>
		</div>
	);
}
