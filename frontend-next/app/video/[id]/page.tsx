import type { Metadata } from "next";
import { unstable_cache } from "next/cache";
import { cache } from "react";
import { serverFetch } from "@/lib/server-api";
import type { Video } from "@/types";
import VideoDetailClient from "./client";

async function getVideoRaw(id: string): Promise<Video | null> {
	try {
		const res = await serverFetch(`/api/video/detail/${id}`);
		if (!res.ok) return null;
		return (await res.json()).video;
	} catch {
		return null;
	}
}

// 视频内容发布后基本不变：unstable_cache 跨请求缓存 60s（动态路由下同样生效），
// 降低每次 SSR 打后端的开销、SEO 抓取更快；浏览量最多滞后 60s，可接受。
// cache() 保证同一请求内 generateMetadata 与页面渲染共用一次取数。
const getVideo = cache((id: string) =>
	unstable_cache(() => getVideoRaw(id), ["video-detail", id], {
		revalidate: 60,
	})(),
);

export async function generateMetadata({
	params,
}: {
	params: Promise<{ id: string }>;
}): Promise<Metadata> {
	const { id } = await params;
	const video = await getVideo(id);
	if (!video) return { title: "视频详情 - 视频平台" };
	const base = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";
	const cover = video.cover_image
		? `${base}/api/video/cover/${video.id}`
		: undefined;
	return {
		title: video.title,
		description:
			video.description || `观看 ${video.author || "用户"} 发布的视频`,
		openGraph: {
			type: "video.other",
			title: video.title,
			description: video.description || undefined,
			images: cover ? [{ url: cover, width: 1280, height: 720 }] : undefined,
		},
		twitter: {
			card: "summary_large_image",
			title: video.title,
			description: video.description || undefined,
			images: cover ? [cover] : undefined,
		},
	};
}

export default async function VideoDetail({
	params,
}: {
	params: Promise<{ id: string }>;
}) {
	const { id } = await params;
	const video = await getVideo(id);
	const base = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";
	const jsonLd = video
		? {
				"@context": "https://schema.org",
				"@type": "VideoObject",
				name: video.title,
				description: video.description || "",
				thumbnailUrl: video.cover_image
					? `${base}/api/video/cover/${video.id}`
					: undefined,
				uploadDate: video.created_at,
				duration: video.duration ? `PT${video.duration}S` : undefined,
				embedUrl: `${base}/video/${video.id}`,
				interactionStatistic: {
					"@type": "InteractionCounter",
					interactionType: { "@type": "WatchAction" },
					userInteractionCount: video.view_count,
				},
			}
		: null;
	// SSR 获取不到（pending/rejected 需要鉴权）时降级为客户端渲染
	return (
		<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f] py-4 sm:py-8">
			{jsonLd && (
				<script
					type="application/ld+json"
					dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
				/>
			)}
			<div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 2xl:max-w-[96rem]">
				<VideoDetailClient id={id} initialVideo={video} />
			</div>
		</div>
	);
}
