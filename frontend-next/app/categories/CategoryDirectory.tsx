"use client";

import { ArrowRight, Search, Tags } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import EmptyState from "@/components/EmptyState";
import RequestErrorState from "@/components/RequestErrorState";
import type { Category } from "@/types";

interface CategoryDirectoryProps {
	categories: Category[];
	loadError: boolean;
}

const formatCount = (count: number) =>
	new Intl.NumberFormat("zh-CN").format(count);

export default function CategoryDirectory({
	categories,
	loadError,
}: CategoryDirectoryProps) {
	const router = useRouter();
	const [query, setQuery] = useState("");
	const filteredCategories = useMemo(() => {
		const normalizedQuery = query.trim().toLocaleLowerCase();
		if (!normalizedQuery) return categories;
		return categories.filter((category) =>
			`${category.name} ${category.description || ""}`
				.toLocaleLowerCase()
				.includes(normalizedQuery),
		);
	}, [categories, query]);

	if (loadError) {
		return (
			<RequestErrorState
				title="分类加载失败"
				description="请检查网络连接后重试。"
				onRetry={() => router.refresh()}
				retryLabel="重试加载"
			/>
		);
	}

	if (categories.length === 0) {
		return (
			<EmptyState
				icon={Tags}
				title="暂无分类"
				description="目前还没有可浏览的分类。"
			/>
		);
	}

	return (
		<>
			<div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
				<label className="relative block w-full sm:max-w-sm">
					<Search
						className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400"
						aria-hidden="true"
					/>
					<input
						type="search"
						value={query}
						onChange={(event) => setQuery(event.target.value)}
						placeholder="搜索分类名称或说明"
						aria-label="搜索分类"
						className="min-h-11 w-full rounded-xl border border-gray-300 bg-white pl-10 pr-3 text-sm text-gray-900 shadow-sm outline-none transition-colors placeholder:text-gray-400 focus:border-primary-500 focus:ring-2 focus:ring-primary-500/20 dark:border-gray-700 dark:bg-[#1f1f1f] dark:text-gray-100"
					/>
				</label>
				<p
					aria-live="polite"
					className="shrink-0 text-sm text-gray-500 dark:text-gray-400"
				>
					{query.trim()
						? `找到 ${filteredCategories.length} 个分类`
						: `共 ${filteredCategories.length} 个分类`}
				</p>
			</div>

			{filteredCategories.length > 0 ? (
				<div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,16rem),1fr))] gap-4 xl:gap-5 2xl:gap-6">
					{filteredCategories.map((category) => (
						<Link
							key={category.id}
							href={`/category/${category.slug}`}
							className="group flex min-h-48 flex-col rounded-xl border border-gray-200 bg-white p-5 shadow-sm transition-all hover:-translate-y-0.5 hover:border-primary-300 hover:shadow-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 dark:border-gray-800 dark:bg-[#1f1f1f] dark:hover:border-primary-700"
						>
							<div className="mb-4 flex items-center justify-between gap-3">
								<span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-primary-50 text-lg font-bold text-primary-600 dark:bg-primary-900/30 dark:text-primary-400">
									{category.name.charAt(0)}
								</span>
								<span className="rounded-full bg-gray-100 px-3 py-1.5 text-xs font-medium text-gray-600 dark:bg-[#2a2a2a] dark:text-gray-300">
									{formatCount(category.video_count ?? 0)} 个视频
								</span>
							</div>
							<h2 className="text-lg font-semibold text-gray-900 transition-colors group-hover:text-primary-700 dark:text-gray-100 dark:group-hover:text-primary-300">
								{category.name}
							</h2>
							<p className="mt-1.5 line-clamp-2 min-h-10 text-sm leading-5 text-gray-500 dark:text-gray-400">
								{category.description || "浏览此分类下的视频内容"}
							</p>
							<span className="mt-auto flex items-center justify-between pt-4 text-sm font-medium text-primary-600 dark:text-primary-400">
								浏览分类
								<ArrowRight
									className="h-4 w-4 transition-transform group-hover:translate-x-1"
									aria-hidden="true"
								/>
							</span>
						</Link>
					))}
				</div>
			) : (
				<EmptyState
					icon={Search}
					title="没有找到匹配的分类"
					description="试试更短的关键词，或清空搜索条件。"
				>
					<button
						type="button"
						onClick={() => setQuery("")}
						className="inline-flex min-h-10 items-center rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-700"
					>
						清空搜索
					</button>
				</EmptyState>
			)}
		</>
	);
}
