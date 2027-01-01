"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import CommentsSection from "@/components/CommentsSection";
import ConfirmDialog from "@/components/ConfirmDialog";
import RelatedVideos from "@/components/RelatedVideos";
import Toast from "@/components/Toast";
import { useAuth } from "@/contexts/AuthContext";
import { useModalDismiss } from "@/hooks/useModalDismiss";
import { useVideoControls } from "@/hooks/useVideoControls";
import { useVideoPlayback } from "@/hooks/useVideoPlayback";
import { useVideoSocial } from "@/hooks/useVideoSocial";
import api from "@/lib/api";
import { dur, fmt } from "@/lib/utils";
import type { Video } from "@/types";

type ConfirmState = {
	isOpen: boolean;
	type?: string;
	title?: string;
	message?: string;
	onConfirm?: () => void;
};

const REPORT_REASONS = [
	"违法内容",
	"侵权",
	"色情低俗",
	"暴力血腥",
	"垃圾广告",
	"其他",
];

export default function VideoPlayer({ video: initialVideo }: { video: Video }) {
	const { isAdmin, user } = useAuth();
	const router = useRouter();
	const [video, setVideo] = useState<Video>(initialVideo);
	const [toast, setToast] = useState<{
		msg: string;
		type: "success" | "error";
	} | null>(null);
	const [confirm, setConfirm] = useState<ConfirmState>({ isOpen: false });
	const [reportOpen, setReportOpen] = useState(false);
	const [reportReason, setReportReason] = useState(REPORT_REASONS[0]);
	const [reportDetail, setReportDetail] = useState("");
	const [reporting, setReporting] = useState(false);
	const [startingOver, setStartingOver] = useState(false);

	const {
		videoRef,
		playError,
		retry,
		resumePosition,
		continueFromSaved,
		startOver,
	} = useVideoPlayback(video.id);
	useVideoControls(videoRef);
	const { favorited, following, followerCount, toggleFollow, toggleFavorite } =
		useVideoSocial(video.id, video.user_id);

	// 自动播放需静音；用户首次与播放器交互时取消静音
	const unmutedRef = useRef(false);
	const unmuteOnce = () => {
		const el = videoRef.current;
		if (el && !unmutedRef.current) {
			unmutedRef.current = true;
			el.muted = false;
		}
	};

	// 客户端路由切换到另一个视频时组件不重挂载：同步数据并复位静音（自动播放策略要求）
	useEffect(() => {
		setVideo(initialVideo);
		unmutedRef.current = false;
		const el = videoRef.current;
		if (el) el.muted = true;
	}, [initialVideo]);

	// 倍速：UI 与键盘（< >）共用 video.playbackRate，通过 ratechange 事件同步
	const [rate, setRate] = useState(1);
	const [rateMenuOpen, setRateMenuOpen] = useState(false);
	useEffect(() => {
		const el = videoRef.current;
		if (!el) return;
		const sync = () => setRate(el.playbackRate);
		el.addEventListener("ratechange", sync);
		return () => el.removeEventListener("ratechange", sync);
	}, [videoRef]);
	const applyRate = (r: number) => {
		const el = videoRef.current;
		if (el) el.playbackRate = r;
		setRateMenuOpen(false);
	};

	// 倍速菜单：点击菜单外任意处关闭
	useEffect(() => {
		if (!rateMenuOpen) return;
		const close = () => setRateMenuOpen(false);
		document.addEventListener("click", close);
		return () => document.removeEventListener("click", close);
	}, [rateMenuOpen]);

	// 举报弹窗：ESC 关闭 + body 滚动锁定
	const reportModal = useModalDismiss(() => setReportOpen(false), reportOpen);

	const showToast = (msg: string, type: "success" | "error" = "success") =>
		setToast({ msg, type });

	const handleStartOver = async () => {
		setStartingOver(true);
		unmuteOnce();
		try {
			await startOver();
		} catch {
			showToast("无法清除已保存的播放进度，请重试", "error");
		} finally {
			setStartingOver(false);
		}
	};

	const tags = (video.tags || []).filter(Boolean);
	const { data: relatedVideos = [], isLoading: relatedLoading } = useQuery({
		queryKey: ["related-videos", video.id, tags[0] || "", video.title || ""],
		queryFn: async () => {
			const params: Record<string, any> = { per_page: 8 };
			if (tags.length > 0) params.tag = tags[0];
			else params.search = video.title?.slice(0, 10);
			const res = await api.get("/video/list", { params });
			return res.data.videos
				.filter((r: Video) => r.id !== video.id)
				.slice(0, 6);
		},
		enabled: !!video.id,
	});

	useEffect(() => {
		window.scrollTo(0, 0);
	}, [video.id]);

	const handleApprove = () =>
		setConfirm({
			isOpen: true,
			type: "info",
			title: "审核通过",
			message: "确定要通过这个视频的审核吗？",
			onConfirm: async () => {
				try {
					await api.put(`/admin/videos/${video.id}`, { status: "approved" });
					setVideo({ ...video, status: "approved" });
					showToast("视频已通过审核");
				} catch {
					showToast("操作失败", "error");
				}
				setConfirm({ isOpen: false });
			},
		});

	const handleReject = () =>
		setConfirm({
			isOpen: true,
			type: "danger",
			title: "拒绝视频",
			message: "确定要拒绝这个视频吗？",
			onConfirm: async () => {
				try {
					await api.put(`/admin/videos/${video.id}`, { status: "rejected" });
					setVideo({ ...video, status: "rejected" });
					showToast("视频已拒绝", "error");
				} catch {
					showToast("操作失败", "error");
				}
				setConfirm({ isOpen: false });
			},
		});

	const coverSrc = `/api/video/cover/${video.id}`;

	const submitReport = async () => {
		if (!user) {
			router.push(
				`/login?returnTo=${encodeURIComponent(`/video/${video.id}`)}`,
			);
			return;
		}
		setReporting(true);
		try {
			await api.post(`/video/report/${video.id}`, {
				reason: reportReason,
				detail: reportDetail,
			});
			setReportOpen(false);
			setReportDetail("");
			showToast("举报已提交，感谢您的反馈");
		} catch (e: any) {
			showToast(e.response?.data?.detail || "举报失败，请重试", "error");
		} finally {
			setReporting(false);
		}
	};

	return (
		<div className="grid grid-cols-1 gap-4 sm:gap-6 lg:grid-cols-[minmax(0,1fr)_22rem] lg:gap-8 2xl:grid-cols-[minmax(0,1fr)_24rem]">
			<div className="min-w-0 lg:col-start-1 lg:row-start-1">
				{" "}
				<div className="bg-black rounded-xl overflow-hidden aspect-video relative">
					{" "}
					{playError ? (
						<div className="w-full h-full flex flex-col items-center justify-center text-white gap-3">
							<svg
								className="w-12 h-12 text-gray-400"
								fill="none"
								stroke="currentColor"
								viewBox="0 0 24 24"
							>
								<path
									strokeLinecap="round"
									strokeLinejoin="round"
									strokeWidth={1.5}
									d="M12 9v4m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"
								/>
							</svg>
							<p className="text-gray-300 text-sm">
								{playError === "processing"
									? video.transcode_progress > 0
										? `视频正在处理中 (${video.transcode_progress}%)`
										: "视频正在处理中"
									: "视频加载失败"}
							</p>
							<button
								onClick={retry}
								className="px-4 py-1.5 bg-white/20 hover:bg-white/30 rounded-lg text-sm transition-colors"
							>
								重试
							</button>
						</div>
					) : (
						<>
							<video
								ref={videoRef}
								controls
								muted
								className="w-full h-full object-contain"
								crossOrigin="anonymous"
								poster={video.cover_image ? coverSrc : undefined}
								onPointerDown={unmuteOnce}
								onKeyDown={unmuteOnce}
							/>
							{resumePosition !== null && (
								<fieldset className="absolute inset-0 z-20 flex flex-col items-center justify-center bg-black/75 p-4 text-center text-white">
									<legend className="text-lg font-semibold">
										继续上次播放？
									</legend>
									<p className="mt-1 text-sm text-gray-300">
										上次看到 {dur(Math.floor(resumePosition))}
									</p>
									<div className="mt-4 flex flex-wrap justify-center gap-3">
										<button
											type="button"
											disabled={startingOver}
											onClick={() => {
												unmuteOnce();
												continueFromSaved();
											}}
											className="rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium hover:bg-primary-700 disabled:opacity-50"
										>
											继续观看
										</button>
										<button
											type="button"
											disabled={startingOver}
											onClick={handleStartOver}
											className="rounded-lg bg-white/15 px-4 py-2 text-sm font-medium hover:bg-white/25 disabled:opacity-50"
										>
											{startingOver ? "处理中..." : "从头播放"}
										</button>
									</div>
								</fieldset>
							)}
							<div className="absolute top-3 right-3 z-10">
								{rateMenuOpen && (
									<div className="mb-1 bg-black/80 backdrop-blur rounded-lg overflow-hidden shadow-lg">
										{[0.5, 0.75, 1, 1.25, 1.5, 1.75, 2].map((r) => (
											<button
												key={r}
												type="button"
												onClick={() => applyRate(r)}
												className={`block w-full px-3 py-1.5 text-xs text-left transition-colors ${
													Math.abs(rate - r) < 0.01
														? "bg-white/20 text-white font-medium"
														: "text-gray-300 hover:bg-white/10"
												}`}
											>
												{r}x
											</button>
										))}
									</div>
								)}
								<button
									type="button"
									onClick={(e) => {
										e.stopPropagation();
										setRateMenuOpen((v) => !v);
									}}
									className="px-2.5 py-1 bg-black/70 hover:bg-black/85 text-white text-xs font-medium rounded-md backdrop-blur transition-colors"
									title="播放速度"
								>
									{rate}x
								</button>
							</div>
						</>
					)}
				</div>
				<div className="min-w-0">
					<div className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm mt-4 p-4 sm:p-6">
						<h1 className="text-xl sm:text-2xl font-bold text-gray-900 dark:text-gray-100 break-words">
							{video.title}
						</h1>

						<div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-gray-500 dark:text-gray-400">
							<span>{fmt(video.view_count)} 次观看</span>
							<span>{video.created_at.slice(0, 10)}</span>
							{video.duration ? <span>{dur(video.duration)}</span> : null}
						</div>

						<div className="mt-4 flex flex-col gap-4 border-y border-gray-100 py-4 dark:border-gray-800 sm:flex-row sm:items-center sm:justify-between">
							<div className="flex min-w-0 items-center gap-3">
								<div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-primary-100">
									<span className="text-lg font-medium text-primary-700">
										{video.author?.charAt(0).toUpperCase() || "U"}
									</span>
								</div>
								<div className="min-w-0">
									<p className="truncate font-medium text-gray-900 dark:text-gray-100">
										{video.author || "未知用户"}
									</p>
									<p className="text-xs text-gray-400 dark:text-gray-500">
										{followerCount} 位粉丝
									</p>
								</div>
								{user?.id !== video.user_id && (
									<button
										onClick={
											user
												? toggleFollow
												: () =>
														router.push(
															`/login?returnTo=${encodeURIComponent(`/video/${video.id}`)}`,
														)
										}
										className={`min-h-10 shrink-0 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${following ? "bg-gray-100 dark:bg-[#2a2a2a] text-gray-600 dark:text-gray-400" : "bg-primary-600 text-white hover:bg-primary-700"}`}
									>
										{following ? "已订阅" : "订阅"}
									</button>
								)}
							</div>

							<fieldset className="m-0 min-w-0 border-0 p-0">
								<legend className="sr-only">视频操作</legend>
								<div className="flex flex-wrap items-center gap-2">
									<button
										onClick={
											user
												? toggleFavorite
												: () =>
														router.push(
															`/login?returnTo=${encodeURIComponent(`/video/${video.id}`)}`,
														)
										}
										className={`flex min-h-10 shrink-0 items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm transition-colors ${favorited ? "bg-red-50 dark:bg-red-900/20 text-red-500 hover:bg-red-100 dark:hover:bg-red-900/30" : "bg-gray-100 dark:bg-[#2a2a2a] text-gray-700 dark:text-gray-300 hover:bg-gray-200 dark:hover:bg-[#333]"}`}
									>
										<svg
											className="w-4 h-4"
											fill={favorited ? "currentColor" : "none"}
											stroke="currentColor"
											viewBox="0 0 24 24"
										>
											<path
												strokeLinecap="round"
												strokeLinejoin="round"
												strokeWidth={2}
												d="M4.318 6.318a4.5 4.5 0 000 6.364L12 20.364l7.682-7.682a4.5 4.5 0 00-6.364-6.364L12 7.636l-1.318-1.318a4.5 4.5 0 00-6.364 0z"
											/>
										</svg>
										{favorited ? "已收藏" : "收藏"}
									</button>

									{user ? (
										<a
											href={`/api/video/download/${video.id}`}
											className="flex min-h-10 shrink-0 items-center gap-1.5 rounded-lg bg-gray-100 px-3 py-1.5 text-sm text-gray-700 transition-colors hover:bg-gray-200 dark:bg-[#2a2a2a] dark:text-gray-300 dark:hover:bg-[#333]"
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
													d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4"
												/>
											</svg>
											下载
										</a>
									) : (
										<Link
											href={`/login?returnTo=${encodeURIComponent(`/video/${video.id}`)}`}
											className="flex min-h-10 shrink-0 items-center gap-1.5 rounded-lg bg-gray-100 px-3 py-1.5 text-sm text-gray-700 transition-colors hover:bg-gray-200 dark:bg-[#2a2a2a] dark:text-gray-300 dark:hover:bg-[#333]"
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
													d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4"
												/>
											</svg>
											下载
										</Link>
									)}

									<button
										type="button"
										onClick={() =>
											user
												? setReportOpen(true)
												: router.push(
														`/login?returnTo=${encodeURIComponent(`/video/${video.id}`)}`,
													)
										}
										className="flex min-h-10 shrink-0 items-center gap-1.5 rounded-lg bg-gray-100 px-3 py-1.5 text-sm text-gray-700 transition-colors hover:bg-gray-200 dark:bg-[#2a2a2a] dark:text-gray-300 dark:hover:bg-[#333]"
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
												d="M3 21v-4m0 0V5a2 2 0 012-2h6.5l1 1H21l-3 6 3 6h-8.5l-1-1H5a2 2 0 00-2 2z"
											/>
										</svg>
										举报
									</button>
								</div>
							</fieldset>
						</div>

						{isAdmin() && video.status === "pending" && (
							<div className="bg-blue-50 dark:bg-blue-900/20 border border-blue-200 dark:border-blue-800 rounded-lg p-4 mb-4">
								<p className="text-sm font-medium text-blue-800 dark:text-blue-300 mb-3">
									管理员审核操作
								</p>
								<div className="flex gap-3">
									<button
										onClick={handleApprove}
										className="bg-green-600 text-white px-4 py-2 rounded-lg text-sm hover:bg-green-700"
									>
										通过审核
									</button>
									<button
										onClick={handleReject}
										className="bg-red-600 text-white px-4 py-2 rounded-lg text-sm hover:bg-red-700"
									>
										拒绝视频
									</button>
								</div>
							</div>
						)}

						{video.description && (
							<p className="text-gray-600 dark:text-gray-400 whitespace-pre-wrap text-sm">
								{video.description}
							</p>
						)}
						{(video.tags?.length ?? 0) > 0 && (
							<div className="mt-4 flex flex-wrap gap-2">
								{video.tags?.map((tag, i) => (
									<span
										key={i}
										className="px-3 py-1 bg-gray-100 dark:bg-[#2a2a2a] text-gray-600 dark:text-gray-400 text-sm rounded-full"
									>
										{tag}
									</span>
								))}
							</div>
						)}
						{video.category_name && (
							<div className="mt-4 flex flex-wrap gap-2">
								<Link
									href={`/category/${video.category}`}
									className="px-3 py-1 bg-primary-50 dark:bg-primary-900/20 text-primary-600 dark:text-primary-400 text-sm rounded-full hover:bg-primary-100 dark:hover:bg-primary-900/30 transition-colors"
								>
									# {video.category_name}
								</Link>
							</div>
						)}
					</div>
				</div>
			</div>

			<aside
				aria-label="相关推荐视频"
				className="min-w-0 lg:col-start-2 lg:row-span-2 lg:row-start-1 lg:self-start"
			>
				<RelatedVideos videos={relatedVideos} loading={relatedLoading} />
			</aside>

			<div className="min-w-0 lg:col-start-1 lg:row-start-2">
				<CommentsSection videoId={video.id} />
			</div>

			{reportOpen && (
				<div className="fixed inset-0 z-50 flex items-center justify-center p-4">
					<div
						className="absolute inset-0 bg-black/50"
						onClick={reportModal.onBackdropClick}
					/>
					<div className="relative bg-white dark:bg-[#1f1f1f] rounded-xl shadow-xl w-full max-w-md p-6">
						<div className="flex items-center justify-between mb-4">
							<h3 className="text-lg font-bold text-gray-900 dark:text-gray-100">
								举报视频
							</h3>
							<button
								type="button"
								onClick={() => setReportOpen(false)}
								className="text-gray-400 hover:text-gray-600 dark:hover:text-gray-300"
							>
								<svg
									className="w-5 h-5"
									fill="none"
									stroke="currentColor"
									viewBox="0 0 24 24"
								>
									<path
										strokeLinecap="round"
										strokeLinejoin="round"
										strokeWidth={2}
										d="M6 18L18 6M6 6l12 12"
									/>
								</svg>
							</button>
						</div>
						<div className="space-y-2 mb-4">
							{REPORT_REASONS.map((r) => (
								<label
									key={r}
									className={`flex items-center gap-2 px-3 py-2 rounded-lg text-sm cursor-pointer transition-colors ${
										reportReason === r
											? "bg-primary-50 dark:bg-primary-900/20 text-primary-700 dark:text-primary-300"
											: "text-gray-700 dark:text-gray-300 hover:bg-gray-50 dark:hover:bg-gray-800"
									}`}
								>
									<input
										type="radio"
										name="report-reason"
										checked={reportReason === r}
										onChange={() => setReportReason(r)}
										className="accent-primary-600"
									/>
									{r}
								</label>
							))}
						</div>
						<textarea
							rows={3}
							value={reportDetail}
							onChange={(e) => setReportDetail(e.target.value)}
							placeholder="补充说明（可选）"
							className="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 dark:bg-[#2a2a2a] dark:text-gray-100 text-sm resize-none mb-4"
						/>
						<div className="flex justify-end gap-3">
							<button
								type="button"
								onClick={() => setReportOpen(false)}
								className="px-4 py-2 text-sm text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800 rounded-lg"
							>
								取消
							</button>
							<button
								type="button"
								onClick={submitReport}
								disabled={reporting}
								className="px-4 py-2 text-sm bg-red-600 text-white rounded-lg hover:bg-red-700 disabled:opacity-50"
							>
								{reporting ? "提交中..." : "提交举报"}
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
			{toast && (
				<Toast
					message={toast.msg}
					type={toast.type}
					onClose={() => setToast(null)}
				/>
			)}
		</div>
	);
}
