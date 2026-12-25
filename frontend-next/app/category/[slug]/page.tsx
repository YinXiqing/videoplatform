import type { Metadata } from "next";
import { notFound } from "next/navigation";
import VideoList from "@/components/VideoList";
import { serverFetch } from "@/lib/server-api";
import type { Category, Video } from "@/types";

async function getCategoryData(slug: string) {
	try {
		const catRes = await serverFetch(`/api/video/category/${slug}`);
		if (!catRes.ok) return null;
		const category = (await catRes.json()).category as Category;
		const listRes = await serverFetch(
			`/api/video/list?page=1&per_page=12&sort=newest&category=${encodeURIComponent(slug)}`,
		);
		if (!listRes.ok) return { category, videos: [], tags: [], hasMore: false };
		const data = await listRes.json();
		const tagSet = new Set<string>();
		data.videos.forEach((v: Video) =>
			(v.tags || []).forEach((t: string) => t.trim() && tagSet.add(t.trim())),
		);
		return {
			category,
			videos: data.videos as Video[],
			tags: [...tagSet],
			hasMore: data.pages > 1,
		};
	} catch {
		return null;
	}
}

export async function generateMetadata({
	params,
}: {
	params: Promise<{ slug: string }>;
}): Promise<Metadata> {
	const { slug } = await params;
	const data = await getCategoryData(slug);
	if (!data) return { title: "分类 - 视频平台" };
	return {
		title: `${data.category.name} - 视频平台`,
		description:
			data.category.description || `浏览${data.category.name}分类下的所有视频`,
		openGraph: {
			type: "website",
			title: `${data.category.name} - 视频平台`,
			description: data.category.description || undefined,
		},
	};
}

export default async function CategoryPage({
	params,
}: {
	params: Promise<{ slug: string }>;
}) {
	const { slug } = await params;
	const data = await getCategoryData(slug);
	if (!data) notFound();

	return (
		<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f]">
			<section className="mx-auto px-4 sm:px-6 lg:px-4 py-4">
				<div className="mb-4 flex items-end gap-3">
					<h1 className="text-2xl font-bold text-gray-900 dark:text-gray-100">
						{data.category.name}
					</h1>
					{data.category.description && (
						<p className="text-sm text-gray-500 dark:text-gray-400 pb-0.5">
							{data.category.description}
						</p>
					)}
				</div>
				<VideoList
					initialVideos={data.videos}
					initialTags={data.tags}
					initialHasMore={data.hasMore}
					category={slug}
				/>
			</section>
		</div>
	);
}
