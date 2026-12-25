import type { MetadataRoute } from "next";
import { serverFetchCached } from "@/lib/server-api";
import type { Category, Video } from "@/types";

const PAGE_SIZE = 100;

// 站点地图内容变化慢，缓存 1 小时（此前每次请求都全量重建，实测 0.8s+）
export const revalidate = 3600;

async function fetchVideos(): Promise<Video[]> {
	const all: Video[] = [];
	let page = 1;
	for (;;) {
		const res = await serverFetchCached(
			`/api/video/list?page=${page}&per_page=${PAGE_SIZE}&sort=newest`,
			3600,
		);
		if (!res.ok) break;
		const data = await res.json();
		all.push(...(data.videos || []));
		if (page >= (data.pages || 1)) break;
		page += 1;
		// 防御：后端异常时不无限循环
		if (page > 100) break;
	}
	return all;
}

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
	const base = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";
	const entries: MetadataRoute.Sitemap = [
		{
			url: base,
			lastModified: new Date(),
			changeFrequency: "daily",
			priority: 1,
		},
		{ url: `${base}/search`, changeFrequency: "always", priority: 0.8 },
		{ url: `${base}/categories`, changeFrequency: "weekly", priority: 0.6 },
	];

	try {
		const [videos, catRes] = await Promise.all([
			fetchVideos(),
			serverFetchCached("/api/video/categories", 3600),
		]);
		if (catRes.ok) {
			const cats: Category[] = (await catRes.json()).categories || [];
			for (const c of cats) {
				entries.push({
					url: `${base}/category/${c.slug}`,
					changeFrequency: "daily",
					priority: 0.7,
				});
			}
		}
		for (const v of videos) {
			entries.push({
				url: `${base}/video/${v.id}`,
				lastModified: v.created_at ? new Date(v.created_at) : new Date(),
				changeFrequency: "weekly" as const,
				priority: 0.8,
			});
		}
	} catch {
		// 后端不可用（如 CI 构建）时仅输出基础站点地图
	}

	return entries;
}
