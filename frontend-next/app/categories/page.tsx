import type { Metadata } from "next";
import Link from "next/link";
import { serverFetch } from "@/lib/server-api";
import type { Category } from "@/types";

export const metadata: Metadata = {
	title: "全部分类 - 视频平台",
	description: "浏览视频平台的全部内容分类",
};

async function getCategories(): Promise<Category[]> {
	try {
		const res = await serverFetch("/api/video/categories");
		if (!res.ok) return [];
		return (await res.json()).categories || [];
	} catch {
		return [];
	}
}

export default async function CategoriesPage() {
	const categories = await getCategories();

	return (
		<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f]">
			<section className="mx-auto px-4 sm:px-6 lg:px-4 py-4">
				<h1 className="text-2xl font-bold text-gray-900 dark:text-gray-100 mb-4">
					全部分类
				</h1>
				{categories.length > 0 ? (
					<div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
						{categories.map((c) => (
							<Link
								key={c.id}
								href={`/category/${c.slug}`}
								className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm p-5 hover:shadow-lg hover:scale-[1.01] transition-all"
							>
								<div className="flex items-center justify-between mb-2">
									<span className="w-10 h-10 rounded-lg bg-primary-50 dark:bg-primary-900/30 text-primary-600 dark:text-primary-400 flex items-center justify-center text-lg font-bold shrink-0">
										{c.name.charAt(0)}
									</span>
									<span className="text-xs text-gray-400 dark:text-gray-500">
										{c.video_count} 个视频
									</span>
								</div>
								<h2 className="font-semibold text-gray-900 dark:text-gray-100">
									{c.name}
								</h2>
								{c.description && (
									<p className="text-sm text-gray-500 dark:text-gray-400 mt-1 line-clamp-2">
										{c.description}
									</p>
								)}
							</Link>
						))}
					</div>
				) : (
					<p className="text-center py-16 text-gray-400 dark:text-gray-500">
						暂无分类
					</p>
				)}
			</section>
		</div>
	);
}
