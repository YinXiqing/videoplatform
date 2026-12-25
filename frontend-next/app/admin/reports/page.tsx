"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { RequireAdmin } from "@/components/AuthGuard";
import Toast from "@/components/Toast";
import api from "@/lib/api";
import type { Report } from "@/types";

const STATUS_LABEL: Record<string, string> = {
	pending: "待处理",
	resolved: "已处理",
	dismissed: "已驳回",
};

export default function AdminReports() {
	const [filter, setFilter] = useState("pending");
	const [reports, setReports] = useState<Report[]>([]);
	const [total, setTotal] = useState(0);
	const [loading, setLoading] = useState(true);
	const [toast, setToast] = useState<{
		msg: string;
		type: "success" | "error";
	} | null>(null);
	const [page, setPage] = useState(1);
	const [totalPages, setTotalPages] = useState(1);
	const [processing, setProcessing] = useState<number | null>(null);

	const load = useCallback(async () => {
		setLoading(true);
		try {
			const res = await api.get("/admin/reports", {
				params: { status: filter, page, per_page: 20 },
			});
			setReports(res.data.reports || []);
			setTotal(res.data.total || 0);
			setTotalPages(res.data.pages || 1);
		} catch {
			setToast({ msg: "加载失败", type: "error" });
		} finally {
			setLoading(false);
		}
	}, [filter, page]);

	useEffect(() => {
		load();
	}, [load]);

	const handle = async (id: number, action: string) => {
		if (
			action === "take_down" &&
			!window.confirm(
				"确定要下架该视频吗？视频文件将被删除，且相同内容将被禁止再上传。",
			)
		)
			return;
		setProcessing(id);
		try {
			await api.patch(`/admin/reports/${id}`, { action });
			setToast({
				msg:
					action === "take_down"
						? "已下架视频"
						: action === "resolve"
							? "已标记处理"
							: "已驳回",
				type: "success",
			});
			await load();
		} catch (e: any) {
			setToast({ msg: e.response?.data?.detail || "操作失败", type: "error" });
		} finally {
			setProcessing(null);
		}
	};

	return (
		<RequireAdmin>
			<div className="p-4 sm:p-6 max-w-5xl mx-auto">
				<div className="flex items-center justify-between mb-4">
					<h1 className="text-xl font-bold text-gray-900 dark:text-gray-100">
						举报处理{" "}
						<span className="text-sm font-normal text-gray-400">
							共 {total} 条
						</span>
					</h1>
					<div className="flex gap-1 bg-gray-100 dark:bg-[#1f1f1f] rounded-lg p-1">
						{(["pending", "resolved", "dismissed"] as const).map((s) => (
							<button
								key={s}
								type="button"
								onClick={() => {
									setFilter(s);
									setPage(1);
								}}
								className={`px-3 py-1.5 text-sm rounded-md transition-colors ${
									filter === s
										? "bg-white dark:bg-[#2a2a2a] text-primary-600 dark:text-primary-400 shadow-sm"
										: "text-gray-500 dark:text-gray-400 hover:text-gray-700"
								}`}
							>
								{STATUS_LABEL[s]}
							</button>
						))}
					</div>
				</div>

				{loading ? (
					<div className="flex justify-center py-16">
						<div className="animate-spin rounded-full h-6 w-6 border-b-2 border-primary-600" />
					</div>
				) : reports.length === 0 ? (
					<div className="text-center py-16 text-gray-400 dark:text-gray-500 text-sm">
						暂无{STATUS_LABEL[filter]}的举报
					</div>
				) : (
					<div className="space-y-3">
						{reports.map((r) => (
							<div
								key={r.id}
								className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm p-4"
							>
								<div className="flex flex-wrap items-start justify-between gap-3">
									<div className="min-w-0">
										<Link
											href={`/video/${r.video_id}`}
											className="font-medium text-gray-900 dark:text-gray-100 hover:text-primary-600 dark:hover:text-primary-400"
										>
											{r.video_title || `视频 #${r.video_id}`}
										</Link>
										<p className="text-xs text-gray-400 dark:text-gray-500 mt-1">
											{r.reporter || "未知用户"} · {r.reason} ·{" "}
											{r.created_at.slice(0, 16).replace("T", " ")}
											{r.video_status && (
												<span className="ml-2 px-1.5 py-0.5 rounded bg-gray-100 dark:bg-[#2a2a2a] text-gray-500 dark:text-gray-400">
													{r.video_status}
												</span>
											)}
										</p>
										{r.detail && (
											<p className="text-sm text-gray-600 dark:text-gray-400 mt-2 bg-gray-50 dark:bg-[#2a2a2a] rounded-lg px-3 py-2">
												{r.detail}
											</p>
										)}
									</div>
									{r.status === "pending" ? (
										<div className="flex gap-2 shrink-0">
											<button
												type="button"
												onClick={() => handle(r.id, "resolve")}
												disabled={processing !== null}
												className="px-3 py-1.5 text-sm bg-gray-100 dark:bg-[#2a2a2a] text-gray-700 dark:text-gray-300 rounded-lg hover:bg-gray-200"
											>
												无违规
											</button>
											<button
												type="button"
												onClick={() => handle(r.id, "dismiss")}
												disabled={processing !== null}
												className="px-3 py-1.5 text-sm bg-gray-100 dark:bg-[#2a2a2a] text-gray-700 dark:text-gray-300 rounded-lg hover:bg-gray-200"
											>
												驳回
											</button>
											<button
												type="button"
												onClick={() => handle(r.id, "take_down")}
												disabled={processing !== null}
												className="px-3 py-1.5 text-sm bg-red-600 text-white rounded-lg hover:bg-red-700"
											>
												下架视频
											</button>
										</div>
									) : (
										<span className="text-xs text-gray-400 dark:text-gray-500 shrink-0">
											{STATUS_LABEL[r.status]} · {r.resolved_at?.slice(0, 10)}
										</span>
									)}
								</div>
							</div>
						))}
					</div>
				)}

				{totalPages > 1 && (
					<div className="flex justify-center items-center gap-2 py-4">
						<button
							type="button"
							onClick={() => setPage((pg) => Math.max(1, pg - 1))}
							disabled={page === 1}
							className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-600 rounded-lg disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-800"
						>
							上一页
						</button>
						<span className="text-sm text-gray-500 dark:text-gray-400">
							{page} / {totalPages}
						</span>
						<button
							type="button"
							onClick={() => setPage((pg) => Math.min(totalPages, pg + 1))}
							disabled={page === totalPages}
							className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-600 rounded-lg disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-800"
						>
							下一页
						</button>
					</div>
				)}

				{toast && (
					<Toast
						message={toast.msg}
						type={toast.type}
						onClose={() => setToast(null)}
					/>
				)}
			</div>
		</RequireAdmin>
	);
}
