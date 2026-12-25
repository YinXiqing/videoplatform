"use client";
import { Flag } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { RequireAuth } from "@/components/AuthGuard";
import api from "@/lib/api";

type ReportItem = {
	id: number;
	video_id: number;
	video_title: string | null;
	video_status: string | null;
	reason: string;
	detail: string | null;
	status: string;
	created_at: string;
	resolved_at: string | null;
};

const STATUS_MAP: Record<string, [string, string]> = {
	pending: [
		"bg-yellow-100 dark:bg-yellow-900/30 text-yellow-800 dark:text-yellow-300",
		"待处理",
	],
	resolved: [
		"bg-green-100 dark:bg-green-900/30 text-green-800 dark:text-green-300",
		"已处理",
	],
	dismissed: [
		"bg-gray-100 dark:bg-[#2a2a2a] text-gray-600 dark:text-gray-400",
		"已驳回",
	],
};

const fmtDate = (s: string | null) =>
	s ? new Date(s).toLocaleString("zh-CN") : "—";

export default function MyReports() {
	const [reports, setReports] = useState<ReportItem[]>([]);
	const [loading, setLoading] = useState(true);
	const [page, setPage] = useState(1);
	const [totalPages, setTotalPages] = useState(1);
	const [filter, setFilter] = useState<
		"all" | "pending" | "resolved" | "dismissed"
	>("all");

	const fetchReports = async (p = 1) => {
		setLoading(true);
		try {
			const res = await api.get("/video/report/mine", {
				params: { page: p, per_page: 10 },
			});
			setReports(res.data.reports);
			setTotalPages(res.data.pages || 1);
		} catch {
		} finally {
			setLoading(false);
		}
	};

	useEffect(() => {
		fetchReports(page);
	}, [page]);

	const filtered = reports.filter(
		(r) => filter === "all" || r.status === filter,
	);

	return (
		<RequireAuth>
			<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f] py-8">
				<div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8">
					<div className="flex items-center justify-between mb-6 flex-wrap gap-3">
						<div className="flex gap-1 bg-gray-100 dark:bg-[#1f1f1f] rounded-lg p-1">
							{(
								[
									["all", "全部"],
									["pending", "待处理"],
									["resolved", "已处理"],
									["dismissed", "已驳回"],
								] as const
							).map(([key, label]) => (
								<button
									key={key}
									type="button"
									onClick={() => setFilter(key)}
									className={`px-3 py-1.5 text-sm rounded-md transition-colors ${
										filter === key
											? "bg-white dark:bg-[#2a2a2a] text-primary-600 dark:text-primary-400 shadow-sm"
											: "text-gray-500 dark:text-gray-400 hover:text-gray-700"
									}`}
								>
									{label}
								</button>
							))}
						</div>
					</div>

					<div className="flex items-center gap-3 mb-8">
						<Flag className="w-7 h-7 text-primary-600 dark:text-primary-400" />
						<div>
							<h1 className="text-2xl font-bold text-gray-900 dark:text-gray-100">
								我的举报
							</h1>
							<p className="text-gray-600 dark:text-gray-400 mt-1">
								您提交的举报及处理状态
							</p>
						</div>
					</div>

					<div className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm">
						{loading ? (
							<div className="p-8 space-y-4">
								{[...Array(3)].map((_, i) => (
									<div
										key={i}
										className="flex items-center space-x-4 animate-pulse"
									>
										<div className="flex-1 h-4 bg-gray-200 dark:bg-[#333] rounded w-1/3" />
										<div className="w-16 h-6 bg-gray-200 dark:bg-[#333] rounded-full" />
									</div>
								))}
							</div>
						) : filtered.length > 0 ? (
							<div className="divide-y divide-gray-100 dark:divide-gray-800">
								{filtered.map((r) => {
									const [cls, label] = STATUS_MAP[r.status] ?? [
										"bg-gray-100 text-gray-600",
										r.status,
									];
									return (
										<div
											key={r.id}
											className="px-4 sm:px-6 py-4 hover:bg-gray-50 dark:hover:bg-gray-800"
										>
											<div className="flex items-start justify-between gap-3">
												<div className="flex-1 min-w-0">
													<div className="flex items-center gap-2 flex-wrap">
														<span className="px-2 py-0.5 text-xs font-medium rounded-full bg-primary-50 dark:bg-primary-900/30 text-primary-700 dark:text-primary-300">
															{r.reason}
														</span>
														{r.video_title ? (
															<Link
																href={`/video/${r.video_id}`}
																className="text-sm font-medium text-gray-900 dark:text-gray-100 hover:text-primary-600 line-clamp-1"
															>
																{r.video_title}
															</Link>
														) : (
															<span className="text-sm text-gray-400">
																视频已删除
															</span>
														)}
													</div>
													{r.detail && (
														<p className="text-xs text-gray-500 dark:text-gray-400 mt-1.5 line-clamp-2">
															{r.detail}
														</p>
													)}
													<p className="text-xs text-gray-400 dark:text-gray-500 mt-1.5">
														提交于 {fmtDate(r.created_at)}
														{r.resolved_at &&
															` · 处理于 ${fmtDate(r.resolved_at)}`}
													</p>
												</div>
												<span
													className={`px-2.5 py-1 text-xs font-medium rounded-full shrink-0 ${cls}`}
												>
													{label}
												</span>
											</div>
										</div>
									);
								})}
							</div>
						) : (
							<div className="text-center py-16">
								<Flag className="w-10 h-10 text-gray-300 dark:text-gray-600 mx-auto mb-3" />
								<h3 className="text-lg font-medium text-gray-900 dark:text-gray-100 mb-1">
									{filter === "all" ? "暂无举报记录" : "暂无相关状态的举报"}
								</h3>
								<p className="text-sm text-gray-500 dark:text-gray-400">
									发现违规内容时，可在视频页点击举报
								</p>
							</div>
						)}
						{totalPages > 1 && (
							<div className="flex justify-center items-center gap-2 py-4 border-t border-gray-100 dark:border-gray-800">
								<button
									onClick={() => setPage((p) => Math.max(1, p - 1))}
									disabled={page === 1}
									className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-600 rounded-lg disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-800"
								>
									上一页
								</button>
								<span className="text-sm text-gray-500 dark:text-gray-400">
									{page} / {totalPages}
								</span>
								<button
									onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
									disabled={page === totalPages}
									className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-600 rounded-lg disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-800"
								>
									下一页
								</button>
							</div>
						)}
					</div>
				</div>
			</div>
		</RequireAuth>
	);
}
