import type { Metadata } from "next";
import { notFound } from "next/navigation";
import VideoList from "@/components/VideoList";
import { serverFetch } from "@/lib/server-api";
import type { Category, Video } from "@/types";

interface CategoryPageData {
	category: Category;
	videos: Video[];
	tags: string[];
	hasMore: boolean;
	loadError: boolean;
}

async function getCategory(slug: string): Promise<Category | null> {
	try {
		const catRes = await serverFetch(`/api/video/category/${slug}`);
		if (!catRes.ok) {
			if (catRes.status !== 404) {
				console.error(`Failed to load category: HTTP ${catRes.status}`);
			}
			return null;
		}
		return (await catRes.json()).category as Category;
	} catch (error) {
		console.error("Failed to load category:", error);
		return null;
	}
}

async function getCategoryData(
	slug: string,
	sort = "newest",
	tag = "",
): Promise<CategoryPageData | null> {
	const category = await getCategory(slug);
	if (!category) return null;

	try {
		const params = new URLSearchParams({
			page: "1",
			per_page: "12",
			sort,
			category: slug,
		});
		const listRes = await serverFetch(`/api/video/list?${params}`);
		if (!listRes.ok) {
			console.error(`Failed to load category videos: HTTP ${listRes.status}`);
			return {
				category,
				videos: [],
				tags: [],
				hasMore: false,
				loadError: true,
			};
		}
		const data = await listRes.json();
		const tagSet = new Set<string>();
		data.videos.forEach((v: Video) =>
			(v.tags || []).forEach((t: string) => t.trim() && tagSet.add(t.trim())),
		);
		if (tag) tagSet.add(tag);
		let videosData = data;
		if (tag) {
			params.set("tag", tag);
			const filteredRes = await serverFetch(`/api/video/list?${params}`);
			if (!filteredRes.ok) {
				console.error(
					`Failed to load filtered category videos: HTTP ${filteredRes.status}`,
				);
				return {
					category,
					videos: [],
					tags: [...tagSet],
					hasMore: false,
					loadError: true,
				};
			}
			videosData = await filteredRes.json();
		}
		return {
			category,
			videos: videosData.videos as Video[],
			tags: [...tagSet],
			hasMore: videosData.pages > 1,
			loadError: false,
		};
	} catch (error) {
		console.error("Failed to load category videos:", error);
		return { category, videos: [], tags: [], hasMore: false, loadError: true };
	}
}

export async function generateMetadata({
	params,
}: {
	params: Promise<{ slug: string }>;
}): Promise<Metadata> {
	const { slug } = await params;
	const category = await getCategory(slug);
	if (!category) return { title: "分类 - 视频平台" };
	return {
		title: `${category.name} - 视频平台`,
		description: category.description || `浏览${category.name}分类下的所有视频`,
		openGraph: {
			type: "website",
			title: `${category.name} - 视频平台`,
			description: category.description || undefined,
		},
	};
}

export default async function CategoryPage({
	params,
	searchParams,
}: {
	params: Promise<{ slug: string }>;
	searchParams: Promise<{ sort?: string; tag?: string }>;
}) {
	const { slug } = await params;
	const { sort: requestedSort = "newest", tag = "" } = await searchParams;
	const sort = requestedSort === "popular" ? "popular" : "newest";
	const data = await getCategoryData(slug, sort, tag);
	if (!data) notFound();

	return (
		<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f]">
			<div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 sm:py-8 lg:px-8 2xl:max-w-[96rem]">
				<VideoList
					initialVideos={data.videos}
					initialTags={data.tags}
					initialHasMore={data.hasMore}
					initialLoadError={data.loadError}
					category={slug}
					categoryName={data.category.name}
					categoryDescription={data.category.description}
				/>
			</div>
		</div>
	);
}
