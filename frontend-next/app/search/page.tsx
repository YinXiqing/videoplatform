import SearchResults from "@/components/SearchResults";
import { serverFetch } from "@/lib/server-api";
import type { Video } from "@/types";

async function searchVideos(query: string, sort: string, tag: string) {
	try {
		const params = new URLSearchParams({
			page: "1",
			per_page: "12",
			sort: sort || "newest",
		});
		if (query) params.set("search", query);
		if (tag) params.set("tag", tag);
		const res = await serverFetch(`/api/video/list?${params}`);
		if (!res.ok) {
			console.error(`Failed to load search results: HTTP ${res.status}`);
			return { videos: [], total: 0, pages: 1, tags: [], loadError: true };
		}
		const data = await res.json();
		const tagSet = new Set<string>();
		data.videos.forEach((v: Video) =>
			(v.tags || []).forEach((t: string) => t.trim() && tagSet.add(t.trim())),
		);
		return {
			videos: data.videos,
			total: data.total,
			pages: data.pages,
			tags: [...tagSet],
			loadError: false,
		};
	} catch (error) {
		console.error("Failed to load search results:", error);
		return { videos: [], total: 0, pages: 1, tags: [], loadError: true };
	}
}

export async function generateMetadata({
	searchParams,
}: {
	searchParams: Promise<{ search?: string }>;
}) {
	const { search: q = "" } = await searchParams;
	return { title: q ? `搜索"${q}" - 视频平台` : "搜索 - 视频平台" };
}

export default async function SearchPage({
	searchParams,
}: {
	searchParams: Promise<{ search?: string; sort?: string; tag?: string }>;
}) {
	const { search: query = "", sort = "newest", tag = "" } = await searchParams;
	const { videos, total, pages, tags, loadError } = await searchVideos(
		query,
		sort,
		tag,
	);

	return (
		<SearchResults
			initialVideos={videos}
			initialTotal={total}
			initialPages={pages}
			initialTags={tags}
			query={query}
			initialLoadError={loadError}
		/>
	);
}
