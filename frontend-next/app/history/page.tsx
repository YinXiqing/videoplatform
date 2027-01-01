"use client";
import { Clock3 } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { RequireAuth } from "@/components/AuthGuard";
import ConfirmDialog from "@/components/ConfirmDialog";
import ContentLoadingOverlay from "@/components/ContentLoadingOverlay";
import EmptyState from "@/components/EmptyState";
import RequestErrorState from "@/components/RequestErrorState";
import { VideoRowsSkeleton } from "@/components/VideoSkeletons";
import api from "@/lib/api";
import type { Video } from "@/types";

const dur = (s: number | null) =>
	s
		? `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`
		: "";

const localDateBoundary = (value: string, nextDay = false) => {
	const boundary = new Date(`${value}T00:00:00`);
	if (nextDay) boundary.setDate(boundary.getDate() + 1);
	return boundary.toISOString();
};

const historySortOptions = [
	{
		value: "recent",
		label: "最近观看",
		sort_by: "watched_at",
		sort_order: "desc",
	},
	{
		value: "oldest",
		label: "最早观看",
		sort_by: "watched_at",
		sort_order: "asc",
	},
	{
		value: "progress_desc",
		label: "进度最高",
		sort_by: "progress_seconds",
		sort_order: "desc",
	},
	{
		value: "progress_asc",
		label: "进度最低",
		sort_by: "progress_seconds",
		sort_order: "asc",
	},
] as const;

type HistorySort = (typeof historySortOptions)[number]["value"];

const isHistorySort = (value: string | null): value is HistorySort =>
	historySortOptions.some((option) => option.value === value);

const isDateInputValue = (value: string | null): value is string => {
	if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
	const [year, month, day] = value.split("-").map(Number);
	const date = new Date(0);
	date.setUTCFullYear(year, month - 1, day);
	return (
		date.getUTCFullYear() === year &&
		date.getUTCMonth() === month - 1 &&
		date.getUTCDate() === day
	);
};

export default function HistoryPage() {
	const [filter, setFilter] = useState<"all" | "unfinished">("all");
	const [sort, setSort] = useState<HistorySort>("recent");
	const [startDate, setStartDate] = useState("");
	const [endDate, setEndDate] = useState("");
	const [urlInitialized, setUrlInitialized] = useState(false);
	const [history, setHistory] = useState<
		{ watched_at: string; video: Video; progress_seconds: number }[]
	>([]);
	const [loading, setLoading] = useState(true);
	const [error, setError] = useState("");
	const [confirmClear, setConfirmClear] = useState(false);
	const [confirmBulkRemove, setConfirmBulkRemove] = useState(false);
	const [removeTarget, setRemoveTarget] = useState<{
		id: number;
		title: string;
	} | null>(null);
	const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
	const [bulkLoading, setBulkLoading] = useState(false);
	const [page, setPage] = useState(1);
	const [totalPages, setTotalPages] = useState(1);
	const [total, setTotal] = useState(0);
	const requestRef = useRef(0);

	useEffect(() => {
		const params = new URLSearchParams(window.location.search);
		const startDateParam = params.get("start_date");
		const endDateParam = params.get("end_date");
		const sortParam = params.get("sort");
		const initialStartDate = isDateInputValue(startDateParam)
			? startDateParam
			: "";
		const initialEndDate = isDateInputValue(endDateParam) ? endDateParam : "";
		const validDateRange =
			!initialStartDate ||
			!initialEndDate ||
			initialStartDate <= initialEndDate;

		setFilter(params.get("unfinished") === "true" ? "unfinished" : "all");
		setSort(isHistorySort(sortParam) ? sortParam : "recent");
		setStartDate(validDateRange ? initialStartDate : "");
		setEndDate(validDateRange ? initialEndDate : "");
		setUrlInitialized(true);
	}, []);

	const fetchHistory = useCallback(
		async (p = 1) => {
			const requestId = ++requestRef.current;
			const sortOption =
				historySortOptions.find((option) => option.value === sort) ??
				historySortOptions[0];
			setLoading(true);
			setError("");
			try {
				const res = await api.get("/video/history", {
					params: {
						page: p,
						per_page: 20,
						unfinished: filter === "unfinished",
						sort_by: sortOption.sort_by,
						sort_order: sortOption.sort_order,
						...(startDate ? { start_at: localDateBoundary(startDate) } : {}),
						...(endDate
							? { end_before: localDateBoundary(endDate, true) }
							: {}),
					},
				});
				if (requestId !== requestRef.current) return;
				setHistory(res.data.history);
				setTotal(res.data.total || 0);
				setTotalPages(Math.max(1, res.data.pages || 1));
			} catch (e: any) {
				if (requestId === requestRef.current) {
					const detail = e.response?.data?.detail;
					setError(
						typeof detail === "string"
							? detail
							: "加载观看历史失败，请稍后重试",
					);
				}
			} finally {
				if (requestId === requestRef.current) setLoading(false);
			}
		},
		[endDate, filter, sort, startDate],
	);

	useEffect(() => {
		if (urlInitialized) fetchHistory(page);
	}, [fetchHistory, page, urlInitialized]);

	useEffect(() => {
		if (!urlInitialized) return;
		const url = new URL(window.location.href);
		if (filter === "unfinished") url.searchParams.set("unfinished", "true");
		else url.searchParams.delete("unfinished");
		if (sort !== "recent") url.searchParams.set("sort", sort);
		else url.searchParams.delete("sort");
		if (startDate) url.searchParams.set("start_date", startDate);
		else url.searchParams.delete("start_date");
		if (endDate) url.searchParams.set("end_date", endDate);
		else url.searchParams.delete("end_date");
		window.history.replaceState(
			window.history.state,
			"",
			`${url.pathname}${url.search}${url.hash}`,
		);
	}, [endDate, filter, sort, startDate, urlInitialized]);

	const clearHistory = async () => {
		try {
			await api.delete("/video/history");
			setHistory([]);
			setTotal(0);
			setPage(1);
			setTotalPages(1);
			setSelectedIds(new Set());
			setError("");
		} catch (e: any) {
			const detail = e.response?.data?.detail;
			setError(
				typeof detail === "string" ? detail : "清空观看历史失败，请重试",
			);
		} finally {
			setConfirmClear(false);
		}
	};

	const removeHistoryEntry = async () => {
		if (!removeTarget) return;
		try {
			await api.delete(`/video/history/${removeTarget.id}`);
			const nextTotal = Math.max(0, total - 1);
			const nextTotalPages = Math.max(1, Math.ceil(nextTotal / 20));
			setTotal(nextTotal);
			setTotalPages(nextTotalPages);
			setSelectedIds(new Set());
			if (page > nextTotalPages) setPage(nextTotalPages);
			else await fetchHistory(page);
		} catch (e: any) {
			const detail = e.response?.data?.detail;
			setError(
				typeof detail === "string" ? detail : "移除观看记录失败，请重试",
			);
		} finally {
			setRemoveTarget(null);
		}
	};

	const bulkRemoveHistory = async () => {
		const ids = [...selectedIds];
		if (ids.length === 0 || bulkLoading) return;
		setBulkLoading(true);
		try {
			const res = await api.post("/video/history/batch-delete", {
				video_ids: ids,
			});
			const deletedCount = Number(res.data.deleted_count) || 0;
			setSelectedIds(new Set());
			if (deletedCount !== ids.length) {
				await fetchHistory(page);
				return;
			}
			const nextTotal = Math.max(0, total - deletedCount);
			const nextTotalPages = Math.max(1, Math.ceil(nextTotal / 20));
			setTotal(nextTotal);
			setTotalPages(nextTotalPages);
			if (page > nextTotalPages) setPage(nextTotalPages);
			else await fetchHistory(page);
		} catch (e: any) {
			const detail = e.response?.data?.detail;
			setError(
				typeof detail === "string" ? detail : "批量移除观看记录失败，请重试",
			);
		} finally {
			setBulkLoading(false);
			setConfirmBulkRemove(false);
		}
	};

	const allPageSelected =
		history.length > 0 &&
		history.every(({ video }) => selectedIds.has(video.id));
	const onSortChange = (value: string) => {
		if (!isHistorySort(value)) return;
		setSort(value);
		setPage(1);
		setSelectedIds(new Set());
	};

	return (
		<RequireAuth>
			<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f] py-8">
				<div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8">
					<div className="flex justify-between items-center mb-6">
						<h1 className="text-2xl font-bold text-gray-900 dark:text-gray-100">
							观看历史
						</h1>
						{history.length > 0 && (
							<button
								type="button"
								onClick={() => setConfirmClear(true)}
								className="text-sm text-red-500 hover:text-red-700"
							>
								清空历史
							</button>
						)}
					</div>

					<div className="mb-5 flex flex-wrap items-center justify-between gap-3">
						<div className="flex gap-2">
							{(
								[
									["all", "全部"],
									["unfinished", "未看完"],
								] as const
							).map(([key, label]) => (
								<button
									key={key}
									type="button"
									aria-pressed={filter === key}
									onClick={() => {
										setFilter(key);
										setPage(1);
										setSelectedIds(new Set());
									}}
									className={`rounded-lg px-4 py-2 text-sm transition-colors ${
										filter === key
											? "bg-primary-600 text-white"
											: "bg-white text-gray-600 hover:bg-gray-100 dark:bg-[#1f1f1f] dark:text-gray-300 dark:hover:bg-[#2a2a2a]"
									}`}
								>
									{label}
								</button>
							))}
						</div>
						<div className="flex items-center gap-4">
							<label className="flex items-center gap-2 text-sm text-gray-600 dark:text-gray-300">
								排序
								<select
									aria-label="观看历史排序"
									value={sort}
									onChange={(event) => onSortChange(event.target.value)}
									className="rounded-lg border border-gray-200 bg-white px-2 py-2 text-sm dark:border-gray-700 dark:bg-[#1f1f1f] dark:text-gray-300"
								>
									{historySortOptions.map((option) => (
										<option key={option.value} value={option.value}>
											{option.label}
										</option>
									))}
								</select>
							</label>
							<span className="text-sm text-gray-500 dark:text-gray-400">
								共 {total} 条
							</span>
						</div>
					</div>

					<div className="mb-5 flex flex-wrap items-end gap-3 rounded-xl bg-white px-4 py-3 dark:bg-[#1f1f1f]">
						<label className="flex flex-col gap-1 text-sm text-gray-600 dark:text-gray-300">
							开始日期
							<input
								type="date"
								aria-label="开始日期"
								value={startDate}
								max={endDate || undefined}
								onChange={(event) => {
									setStartDate(event.target.value);
									setPage(1);
									setSelectedIds(new Set());
								}}
								className="rounded-lg border border-gray-200 bg-white px-2 py-2 dark:border-gray-700 dark:bg-[#1f1f1f] dark:text-gray-300"
							/>
						</label>
						<label className="flex flex-col gap-1 text-sm text-gray-600 dark:text-gray-300">
							结束日期
							<input
								type="date"
								aria-label="结束日期"
								value={endDate}
								min={startDate || undefined}
								onChange={(event) => {
									setEndDate(event.target.value);
									setPage(1);
									setSelectedIds(new Set());
								}}
								className="rounded-lg border border-gray-200 bg-white px-2 py-2 dark:border-gray-700 dark:bg-[#1f1f1f] dark:text-gray-300"
							/>
						</label>
						{(startDate || endDate) && (
							<button
								type="button"
								onClick={() => {
									setStartDate("");
									setEndDate("");
									setPage(1);
									setSelectedIds(new Set());
								}}
								className="rounded-lg border border-gray-200 px-3 py-2 text-sm text-gray-600 hover:bg-gray-50 dark:border-gray-700 dark:text-gray-300 dark:hover:bg-[#2a2a2a]"
							>
								清除日期
							</button>
						)}
					</div>

					{history.length > 0 && (
						<div className="mb-4 flex flex-wrap items-center gap-3 rounded-xl bg-white px-4 py-3 dark:bg-[#1f1f1f]">
							<label className="flex items-center gap-2 text-sm text-gray-600 dark:text-gray-300">
								<input
									type="checkbox"
									aria-label="选择本页所有记录"
									checked={allPageSelected}
									disabled={loading || !!error}
									onChange={() =>
										setSelectedIds((prev) => {
											const next = new Set(prev);
											if (allPageSelected) {
												history.forEach(({ video }) => next.delete(video.id));
											} else {
												history.forEach(({ video }) => next.add(video.id));
											}
											return next;
										})
									}
								/>
								全选本页
							</label>
							{selectedIds.size > 0 && (
								<>
									<span className="flex-1 text-xs text-gray-500 dark:text-gray-400">
										已选 {selectedIds.size} 条
									</span>
									<button
										type="button"
										disabled={bulkLoading || loading || !!error}
										onClick={() => setConfirmBulkRemove(true)}
										className="rounded-lg bg-red-600 px-3 py-1.5 text-sm text-white hover:bg-red-700 disabled:opacity-50"
									>
										{bulkLoading ? "处理中..." : "批量移除"}
									</button>
								</>
							)}
						</div>
					)}

					{loading && history.length === 0 ? (
						<VideoRowsSkeleton />
					) : error && history.length === 0 ? (
						<RequestErrorState
							title="观看历史加载失败"
							description={error}
							onRetry={() => fetchHistory(page)}
							retryLabel="重试加载"
						/>
					) : history.length === 0 ? (
						<EmptyState
							icon={Clock3}
							title={
								startDate || endDate
									? "没有符合筛选条件的观看记录"
									: filter === "unfinished"
										? "没有未看完的视频"
										: "暂无观看记录"
							}
							description={
								startDate || endDate
									? "调整日期范围，或清除日期筛选后再试。"
									: filter === "unfinished"
										? "继续观看有进度的视频后，它们会显示在这里。"
										: "播放视频后，观看记录会显示在这里。"
							}
						>
							{!startDate && !endDate && filter === "unfinished" ? (
								<button
									type="button"
									onClick={() => {
										setFilter("all");
										setPage(1);
										setSelectedIds(new Set());
									}}
									className="inline-flex min-h-10 items-center rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-700"
								>
									查看全部记录
								</button>
							) : !startDate && !endDate ? (
								<Link
									href="/"
									className="inline-flex min-h-10 items-center rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-700"
								>
									去发现视频
								</Link>
							) : null}
						</EmptyState>
					) : (
						<>
							<ContentLoadingOverlay active={loading} label="正在更新观看历史">
								<div className="space-y-3">
									{history.map(({ watched_at, video, progress_seconds }) => (
										<article
											key={`${video.id}-${watched_at}`}
											className="flex flex-col gap-3 rounded-xl bg-white p-4 transition-shadow hover:shadow-md dark:bg-[#1f1f1f] sm:flex-row sm:gap-4"
										>
											<div className="relative w-full shrink-0 sm:w-40">
												<Link
													href={`/video/${video.id}`}
													aria-label={`播放 ${video.title}`}
													className="relative block aspect-video w-full overflow-hidden rounded-lg bg-gray-900 sm:aspect-auto sm:h-24 sm:w-40"
												>
													{video.cover_image ? (
														<Image
															src={`/api/video/cover/${video.id}`}
															alt=""
															fill
															className="object-cover"
															sizes="160px"
														/>
													) : (
														<div className="h-full w-full bg-gradient-to-br from-primary-400 to-primary-600" />
													)}
													{video.duration && (
														<div className="absolute bottom-1 right-1 rounded bg-black/70 px-1.5 py-0.5 text-xs text-white">
															{dur(video.duration)}
														</div>
													)}
													{progress_seconds > 0 && video.duration && (
														<div className="absolute bottom-0 left-0 right-0 h-1 bg-white/20">
															<div
																className="h-full bg-primary-500"
																style={{
																	width: `${Math.min(100, (progress_seconds / video.duration) * 100)}%`,
																}}
															/>
														</div>
													)}
												</Link>
												<input
													type="checkbox"
													aria-label={`选择${video.title}`}
													checked={selectedIds.has(video.id)}
													onChange={() =>
														setSelectedIds((prev) => {
															const next = new Set(prev);
															next.has(video.id)
																? next.delete(video.id)
																: next.add(video.id);
															return next;
														})
													}
													className="absolute left-2 top-2 z-10 h-4 w-4 rounded accent-primary-600"
												/>
											</div>
											<div className="flex min-w-0 flex-1 flex-col justify-between gap-3 sm:flex-row sm:items-center">
												<div className="min-w-0">
													<h3 className="mb-1 line-clamp-2 font-medium text-gray-900 dark:text-gray-100">
														<Link
															href={`/video/${video.id}`}
															className="hover:text-primary-600 dark:hover:text-primary-400"
														>
															{video.title}
														</Link>
													</h3>
													<p className="text-sm text-gray-500 dark:text-gray-400">
														{video.author}
													</p>
													<p className="mt-1 text-xs text-gray-400 dark:text-gray-500">
														{new Date(watched_at).toLocaleString()}
														{progress_seconds > 0 && video.duration && (
															<span className="ml-2 text-primary-600 dark:text-primary-400">
																已看{" "}
																{Math.min(
																	100,
																	Math.round(
																		(progress_seconds / video.duration) * 100,
																	),
																)}
																%
															</span>
														)}
													</p>
												</div>
												<div className="flex shrink-0 items-center gap-2 self-end sm:self-auto">
													<button
														type="button"
														aria-label={`移除${video.title}观看记录`}
														onClick={() =>
															setRemoveTarget({
																id: video.id,
																title: video.title,
															})
														}
														className="rounded-lg border border-gray-200 px-3 py-2 text-sm text-gray-600 transition-colors hover:border-red-300 hover:text-red-600 dark:border-gray-700 dark:text-gray-300 dark:hover:border-red-800 dark:hover:text-red-400"
													>
														移除
													</button>
													<Link
														href={
															progress_seconds > 0
																? `/video/${video.id}?resume=1`
																: `/video/${video.id}`
														}
														className="whitespace-nowrap rounded-lg bg-primary-600 px-3 py-2 text-sm font-medium text-white transition-colors hover:bg-primary-700"
													>
														{progress_seconds > 0 ? "继续观看" : "重新观看"}
													</Link>
												</div>
											</div>
										</article>
									))}
								</div>
								{totalPages > 1 && (
									<div className="flex justify-center items-center gap-2 mt-4">
										<button
											type="button"
											onClick={() => {
												setSelectedIds(new Set());
												setPage((p) => Math.max(1, p - 1));
											}}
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
											onClick={() => {
												setSelectedIds(new Set());
												setPage((p) => Math.min(totalPages, p + 1));
											}}
											disabled={loading || page === totalPages}
											className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-600 rounded-lg disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-800"
										>
											下一页
										</button>
									</div>
								)}
							</ContentLoadingOverlay>
							{error && (
								<RequestErrorState
									title="观看历史加载失败"
									description={error}
									onRetry={() => fetchHistory(page)}
									retryLabel="重试加载"
								/>
							)}
						</>
					)}
				</div>

				<ConfirmDialog
					isOpen={confirmClear}
					onClose={() => setConfirmClear(false)}
					onConfirm={clearHistory}
					title="清空观看历史"
					message="确定要清空所有观看记录吗？"
					type="danger"
					confirmText="清空"
					cancelText="取消"
				/>
				<ConfirmDialog
					isOpen={removeTarget !== null}
					onClose={() => setRemoveTarget(null)}
					onConfirm={removeHistoryEntry}
					title="移除观看记录"
					message={`确定移除「${removeTarget?.title ?? ""}」的观看记录和续播进度？`}
					type="danger"
					confirmText="移除"
					cancelText="取消"
				/>
				<ConfirmDialog
					isOpen={confirmBulkRemove}
					onClose={() => setConfirmBulkRemove(false)}
					onConfirm={bulkRemoveHistory}
					title="批量移除观看记录"
					message={`确定移除选中的 ${selectedIds.size} 条观看记录和续播进度？`}
					type="danger"
					confirmText={bulkLoading ? "处理中..." : "移除"}
					cancelText="取消"
				/>
			</div>
		</RequireAuth>
	);
}
