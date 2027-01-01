import type { Metadata } from "next";
import CategoryDirectory from "@/app/categories/CategoryDirectory";
import { serverFetch } from "@/lib/server-api";
import type { Category } from "@/types";

export const metadata: Metadata = {
	title: "全部分类 - 视频平台",
	description: "浏览视频平台的全部内容分类",
};

export const dynamic = "force-dynamic";

interface CategoriesResult {
	categories: Category[];
	loadError: boolean;
}

async function getCategories(): Promise<CategoriesResult> {
	try {
		const res = await serverFetch("/api/video/categories");
		if (!res.ok) {
			console.error(`Failed to load categories: HTTP ${res.status}`);
			return { categories: [], loadError: true };
		}
		return {
			categories: (await res.json()).categories || [],
			loadError: false,
		};
	} catch (error) {
		console.error("Failed to load categories:", error);
		return { categories: [], loadError: true };
	}
}

export default async function CategoriesPage() {
	const { categories, loadError } = await getCategories();

	return (
		<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f]">
			<div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 sm:py-8 lg:px-8 2xl:max-w-[96rem]">
				<header className="mb-6">
					<p className="mb-1 text-sm font-medium text-primary-600 dark:text-primary-400">
						内容导航
					</p>
					<h1 className="text-2xl font-bold text-gray-900 dark:text-gray-100 sm:text-3xl">
						全部分类
					</h1>
					<p className="mt-2 text-sm text-gray-500 dark:text-gray-400">
						按已审核视频数量排序，选择分类快速浏览内容。
					</p>
				</header>
				<CategoryDirectory categories={categories} loadError={loadError} />
			</div>
		</div>
	);
}
