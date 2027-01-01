"use client";
import { Video as VideoIcon } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useEffect, useState } from "react";
import { RequireAuth } from "@/components/AuthGuard";
import ConfirmDialog from "@/components/ConfirmDialog";
import ContentLoadingOverlay from "@/components/ContentLoadingOverlay";
import EmptyState from "@/components/EmptyState";
import RequestErrorState from "@/components/RequestErrorState";
import VideoPreviewModal from "@/components/VideoPreviewModal";
import { VideoRowsSkeleton } from "@/components/VideoSkeletons";
import { useModalDismiss } from "@/hooks/useModalDismiss";
import api from "@/lib/api";
import { getTranscodeLabel } from "@/lib/transcode";
import type { Video } from "@/types";

declare global {
	interface Window {
		Hls: any;
	}
}

const dur = (s: number | null) =>
	s
		? `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`
		: "00:00";
const fmt = (v: number) =>
	v >= 1e6
		? `${(v / 1e6).toFixed(1)}M`
		: v >= 1e3
			? `${(v / 1e3).toFixed(1)}K`
			: String(v);

function statusBadge(s: string) {
	const map: Record<string, [string, string]> = {
		pending: [
			"bg-yellow-100 dark:bg-yellow-900/30 text-yellow-800 dark:text-yellow-300",
			"审核中",
		],
		approved: [
			"bg-green-100 dark:bg-green-900/30 text-green-800 dark:text-green-300",
			"已通过",
		],
		rejected: [
			"bg-red-100 dark:bg-red-900/30 text-red-800 dark:text-red-300",
			"已拒绝",
		],
	};
	const [cls, label] = map[s] ?? [
		"bg-gray-100 dark:bg-[#2a2a2a] text-gray-800 dark:text-gray-200",
		s,
	];
	return (
		<span className={`px-2 py-1 text-xs font-medium rounded-full ${cls}`}>
			{label}
		</span>
	);
}

function transcodeBadge(status: Video["transcode_status"], progress: number) {
	const label = getTranscodeLabel(status, progress);
	if (!label) return null;
	const color =
		status === "failed"
			? "bg-red-100 dark:bg-red-900/30 text-red-800 dark:text-red-300"
			: "bg-blue-100 dark:bg-blue-900/30 text-blue-800 dark:text-blue-300";
	return (
		<span className={`px-2 py-1 text-xs font-medium rounded-full ${color}`}>
			{label}
		</span>
	);
}

type EditingVideo = Video & { tags: string[] };
type VideoStatusFilter = "all" | "approved" | "pending" | "rejected";
type ConfirmState = {
	isOpen: boolean;
	type?: string;
	title?: string;
	message?: string;
	onConfirm?: () => void;
};

const tabs: { id: VideoStatusFilter; label: string }[] = [
	{ id: "all", label: "全部" },
	{ id: "approved", label: "已通过" },
	{ id: "pending", label: "审核中" },
	{ id: "rejected", label: "已拒绝" },
];

const emptyVideoStates: Record<
	VideoStatusFilter,
	{ title: string; description: string }
> = {
	all: {
		title: "还没有上传视频",
		description: "上传视频后，可以在这里管理内容和审核状态。",
	},
	approved: {
		title: "暂无已通过的视频",
		description: "审核通过的视频会显示在这里。",
	},
	pending: {
		title: "暂无审核中的视频",
		description: "等待审核的视频会显示在这里。",
	},
	rejected: {
		title: "暂无被拒绝的视频",
		description: "被拒绝的视频会显示在这里。",
	},
};

export default function MyVideos() {
	const [videos, setVideos] = useState<Video[]>([]);
	const [loading, setLoading] = useState(true);
	const [loadError, setLoadError] = useState("");
	const [actionError, setActionError] = useState("");
	const [retryingId, setRetryingId] = useState<number | null>(null);
	const [activeTab, setActiveTab] = useState<VideoStatusFilter>("all");
	const [editing, setEditing] = useState<EditingVideo | null>(null);
	const [confirm, setConfirm] = useState<ConfirmState>({ isOpen: false });
	const [preview, setPreview] = useState<Video | null>(null);
	const editModal = useModalDismiss(() => setEditing(null), !!editing);
	const [page, setPage] = useState(1);
	const [totalPages, setTotalPages] = useState(1);
	const PER_PAGE = 10;

	const fetchVideos = async (p = 1, silent = false) => {
		if (!silent) setLoading(true);
		try {
			const res = await api.get("/video/my-videos", {
				params: { page: p, per_page: PER_PAGE, status: activeTab },
			});
			setVideos(res.data.videos);
			setTotalPages(res.data.pages);
			setLoadError("");
		} catch {
			if (!silent) setLoadError("加载视频失败，请检查网络后重试。");
		} finally {
			if (!silent) setLoading(false);
		}
	};
	useEffect(() => {
		fetchVideos(page);
	}, [page, activeTab]);

	// 存在转码中的视频时轮询进度（5s），转码完成自动停止
	const transcoding = videos.some(
		(v) =>
			v.transcode_status === "queued" || v.transcode_status === "processing",
	);
	useEffect(() => {
		if (!transcoding) return;
		const t = setInterval(() => fetchVideos(page, true), 5000);
		return () => clearInterval(t);
	}, [transcoding, page, activeTab]);

	const retryTranscode = async (id: number) => {
		setRetryingId(id);
		setActionError("");
		try {
			await api.post(`/video/my-videos/${id}/transcode/retry`);
			await fetchVideos(page);
		} catch (err: any) {
			setActionError(
				err.response?.data?.detail || "重新提交转码失败，请稍后重试。",
			);
		} finally {
			setRetryingId(null);
		}
	};

	const deleteVideo = (id: number) =>
		setConfirm({
			isOpen: true,
			type: "danger",
			title: "删除视频",
			message: "确定要删除这个视频吗？此操作不可撤销。",
			onConfirm: async () => {
				try {
					await api.delete(`/video/my-videos/${id}/delete`);
					setActionError("");
					fetchVideos(page);
				} catch {
					setActionError("删除视频失败，请重试。");
				}
				setConfirm({ isOpen: false });
			},
		});

	const saveEdit = () =>
		setConfirm({
			isOpen: true,
			type: "info",
			title: "保存视频信息",
			message: "确定要保存修改吗？",
			onConfirm: async () => {
				if (!editing) return;
				try {
					await api.put(`/video/my-videos/${editing.id}/edit`, {
						title: editing.title,
						description: editing.description,
						tags: editing.tags,
					});
					setEditing(null);
					setActionError("");
					fetchVideos(page);
				} catch {
					setActionError("保存视频信息失败，请重试。");
				}
				setConfirm({ isOpen: false });
			},
		});

	return (
		<RequireAuth>
			<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f] py-8">
				<div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
					<div className="flex justify-between items-center mb-8">
						<div>
							<h1 className="text-2xl font-bold text-gray-900 dark:text-gray-100">
								我的视频
							</h1>
							<p className="text-gray-600 dark:text-gray-400 mt-1">
								管理您上传的视频内容
							</p>
						</div>
					</div>

					<div className="bg-white dark:bg-[#1f1f1f] rounded-t-xl shadow-sm border-b border-gray-200 dark:border-gray-700">
						<div className="flex">
							{tabs.map((t) => (
								<button
									key={t.id}
									onClick={() => {
										setActiveTab(t.id);
										setPage(1);
									}}
									aria-pressed={activeTab === t.id}
									className={`flex-1 py-4 text-sm font-medium border-b-2 transition-colors ${activeTab === t.id ? "border-primary-600 text-primary-600" : "border-transparent text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:text-gray-300"}`}
								>
									{t.label}
								</button>
							))}
						</div>
					</div>

					{actionError && (
						<div
							className="mt-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-800 dark:bg-red-900/20 dark:text-red-400"
							role="alert"
						>
							{actionError}
						</div>
					)}

					<div className="bg-white dark:bg-[#1f1f1f] rounded-b-xl shadow-sm">
						{loading && videos.length === 0 ? (
							<VideoRowsSkeleton count={3} variant="management" />
						) : loadError && videos.length === 0 ? (
							<RequestErrorState
								title="视频加载失败"
								description={loadError}
								onRetry={() => fetchVideos(page)}
							/>
						) : videos.length > 0 ? (
							<>
								<ContentLoadingOverlay
									active={loading}
									label="正在更新我的视频"
								>
									<div className="divide-y divide-gray-100 dark:divide-gray-800">
										{videos.map((v) => (
											<div
												key={v.id}
												className="px-4 sm:px-6 py-4 hover:bg-gray-50 dark:hover:bg-gray-800"
											>
												<div className="flex gap-3 sm:gap-4">
													{/* 封面 */}
													<div
														className="relative w-28 h-18 sm:w-32 sm:h-20 bg-gray-900 rounded-lg overflow-hidden flex-shrink-0 cursor-pointer"
														style={{ height: "4.5rem" }}
														onClick={() => setPreview(v)}
													>
														{v.cover_image ? (
															<Image
																src={`/api/video/cover/${v.id}`}
																alt={v.title}
																fill
																className="object-cover"
																sizes="128px"
															/>
														) : (
															<div className="w-full h-full bg-gradient-to-br from-primary-400 to-primary-600" />
														)}
														<div className="absolute bottom-1 right-1 bg-black/70 text-white text-xs px-1 py-0.5 rounded">
															{dur(v.duration)}
														</div>
													</div>
													{/* 内容 */}
													<div className="flex-1 min-w-0">
														<div className="flex items-start justify-between gap-2">
															<h3 className="text-sm font-semibold text-gray-900 dark:text-gray-100 line-clamp-2 flex-1">
																<Link
																	href={`/video/${v.id}`}
																	className="hover:text-primary-600"
																>
																	{v.title}
																</Link>
															</h3>
															<div className="flex flex-wrap justify-end gap-2">
																{statusBadge(v.status)}
																{v.status !== "rejected" &&
																	transcodeBadge(
																		v.transcode_status,
																		v.transcode_progress,
																	)}
															</div>
														</div>
														<p className="text-xs text-gray-400 dark:text-gray-500 mt-1">
															{fmt(v.view_count)} 次观看 ·{" "}
															{new Date(v.created_at).toLocaleDateString()}
														</p>
														{v.status !== "rejected" &&
															v.transcode_status === "failed" && (
																<div className="mt-2 flex flex-wrap items-center gap-3">
																	<p className="text-xs text-red-600 dark:text-red-400">
																		{v.transcode_error ||
																			"视频处理失败，可重新提交转码。"}
																	</p>
																	<button
																		type="button"
																		onClick={() => retryTranscode(v.id)}
																		disabled={retryingId === v.id}
																		className="px-2.5 py-1 text-xs rounded-lg bg-primary-600 text-white hover:bg-primary-700 disabled:opacity-50"
																	>
																		{retryingId === v.id
																			? "正在提交..."
																			: "重试转码"}
																	</button>
																</div>
															)}
														<div className="flex items-center gap-2 mt-2">
															<button
																onClick={() => setPreview(v)}
																className="px-2.5 py-1 bg-blue-600 text-white text-xs rounded-lg hover:bg-blue-700"
															>
																预览
															</button>
															<button
																onClick={() =>
																	setEditing({ ...v, tags: v.tags ?? [] })
																}
																className="p-1.5 text-gray-400 hover:text-blue-600"
															>
																<svg
																	className="w-4 h-4"
																	fill="none"
																	stroke="currentColor"
																	viewBox="0 0 24 24"
																>
																	<path
																		strokeLinecap="round"
																		strokeLinejoin="round"
																		strokeWidth={2}
																		d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z"
																	/>
																</svg>
															</button>
															<button
																onClick={() => deleteVideo(v.id)}
																className="p-1.5 text-gray-400 hover:text-red-600"
															>
																<svg
																	className="w-4 h-4"
																	fill="none"
																	stroke="currentColor"
																	viewBox="0 0 24 24"
																>
																	<path
																		strokeLinecap="round"
																		strokeLinejoin="round"
																		strokeWidth={2}
																		d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16"
																	/>
																</svg>
															</button>
														</div>
													</div>
												</div>
											</div>
										))}
									</div>
								</ContentLoadingOverlay>
								{loadError && (
									<div className="p-4">
										<RequestErrorState
											title="视频加载失败"
											description={loadError}
											onRetry={() => fetchVideos(page)}
										/>
									</div>
								)}
							</>
						) : (
							<EmptyState
								icon={VideoIcon}
								title={emptyVideoStates[activeTab].title}
								description={emptyVideoStates[activeTab].description}
							>
								{activeTab === "all" ? (
									<Link
										href="/upload"
										className="inline-flex min-h-10 items-center rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-700"
									>
										上传视频
									</Link>
								) : (
									<button
										type="button"
										onClick={() => setActiveTab("all")}
										className="inline-flex min-h-10 items-center rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-700"
									>
										查看全部视频
									</button>
								)}
							</EmptyState>
						)}
						{totalPages > 1 && (
							<div className="flex justify-center items-center gap-2 py-4 border-t border-gray-100 dark:border-gray-800">
								<button
									onClick={() => setPage((p) => Math.max(1, p - 1))}
									disabled={loading || page === 1}
									className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-600 rounded-lg disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-800"
								>
									上一页
								</button>
								<span className="text-sm text-gray-500 dark:text-gray-400">
									{page} / {totalPages}
								</span>
								<button
									onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
									disabled={loading || page === totalPages}
									className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-600 rounded-lg disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-800"
								>
									下一页
								</button>
							</div>
						)}
					</div>
				</div>

				{editing && (
					<div
						className="fixed inset-0 bg-black/50 flex items-center justify-center z-[90]"
						onClick={editModal.onBackdropClick}
					>
						<div
							className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-2xl p-6 max-w-2xl w-full mx-4 max-h-[90vh] overflow-y-auto"
							onClick={(e) => e.stopPropagation()}
						>
							<h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100 mb-4">
								编辑视频信息
							</h3>
							<div className="space-y-4">
								<div>
									<label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
										标题
									</label>
									<input
										type="text"
										value={editing.title}
										onChange={(e) =>
											setEditing({ ...editing, title: e.target.value })
										}
										className="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg focus:ring-2 focus:ring-primary-500 dark:focus:ring-primary-400"
									/>
								</div>
								<div>
									<label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
										简介
									</label>
									<textarea
										value={editing.description ?? ""}
										onChange={(e) =>
											setEditing({ ...editing, description: e.target.value })
										}
										rows={4}
										className="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg focus:ring-2 focus:ring-primary-500 dark:focus:ring-primary-400"
									/>
								</div>
								<div>
									<label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
										标签
									</label>
									<input
										type="text"
										value={editing.tags.join(", ")}
										onChange={(e) =>
											setEditing({
												...editing,
												tags: e.target.value
													.split(",")
													.map((t) => t.trim())
													.filter(Boolean),
											})
										}
										placeholder="用逗号分隔"
										className="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg focus:ring-2 focus:ring-primary-500 dark:focus:ring-primary-400"
									/>
								</div>
							</div>
							<div className="flex justify-end space-x-3 mt-6">
								<button
									onClick={() => setEditing(null)}
									className="px-4 py-2 border border-gray-300 dark:border-gray-600 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800"
								>
									取消
								</button>
								<button
									onClick={saveEdit}
									className="px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700"
								>
									保存
								</button>
							</div>
						</div>
					</div>
				)}

				<ConfirmDialog
					isOpen={confirm.isOpen}
					onClose={() => setConfirm({ isOpen: false })}
					onConfirm={confirm.onConfirm}
					title={confirm.title}
					message={confirm.message}
					type={confirm.type}
					confirmText="确认"
					cancelText="取消"
				/>
				{preview && (
					<VideoPreviewModal video={preview} onClose={() => setPreview(null)} />
				)}
			</div>
		</RequireAuth>
	);
}
