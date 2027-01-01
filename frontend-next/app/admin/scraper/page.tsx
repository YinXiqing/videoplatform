"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { RequireAdmin } from "@/components/AuthGuard";
import ConfirmDialog from "@/components/ConfirmDialog";
import Toast from "@/components/Toast";
import api from "@/lib/api";
import type { ScrapedVideo } from "@/types";

type ConfirmState = {
	isOpen: boolean;
	type?: string;
	title?: string;
	message?: string;
	onConfirm?: () => void;
};

type DiscoverEntry = {
	url: string;
	title: string;
	duration?: number;
	thumbnail?: string;
};

type ScrapeAttempt = {
	id: number;
	phase: string;
	status: string;
	progress: number;
	error_code: string | null;
	error_message: string | null;
	started_at: string | null;
	finished_at: string | null;
};

type ScrapeSource = {
	id: number;
	name: string;
	url: string;
	adapter: "ytdlp" | "rss" | "sitemap";
	enabled: boolean;
	interval_minutes: number;
	last_synced_at: string | null;
	last_error: string | null;
};

type ScrapeSourceForm = {
	name: string;
	url: string;
	adapter: ScrapeSource["adapter"];
	enabled: boolean;
	interval_minutes: number;
};

type ScraperTab = "all" | "downloading" | "failed" | "published";

const tabs: { key: ScraperTab; label: string }[] = [
	{ key: "all", label: "待处理" },
	{ key: "downloading", label: "进行中" },
	{ key: "failed", label: "失败" },
	{ key: "published", label: "已发布" },
];

const pipelineLabel: Record<string, string> = {
	discovered: "已发现",
	queued: "排队中",
	downloading: "处理中",
	ready: "可发布",
	failed: "处理失败",
};

const attemptPhaseLabel: Record<string, string> = {
	download: "下载",
};

const attemptStatusLabel: Record<string, string> = {
	running: "进行中",
	succeeded: "成功",
	failed: "失败",
};

const dlLabel: Record<string, { text: string; cls: string }> = {
	none: {
		text: "未下载",
		cls: "bg-gray-100 dark:bg-gray-700 text-gray-500 dark:text-gray-400",
	},
	downloading: {
		text: "下载中",
		cls: "bg-blue-100 dark:bg-blue-900/40 text-blue-700 dark:text-blue-300",
	},
	done: {
		text: "已下载",
		cls: "bg-green-100 dark:bg-green-900/40 text-green-700 dark:text-green-300",
	},
	failed: {
		text: "失败",
		cls: "bg-red-100 dark:bg-red-900/40 text-red-600 dark:text-red-400",
	},
};

export default function AdminScraper() {
	const [url, setUrl] = useState("");
	const [inputMode, setInputMode] = useState<"single" | "batch" | "discover">(
		"single",
	);
	const [discoverEntries, setDiscoverEntries] = useState<DiscoverEntry[]>([]);
	const [discoverTitle, setDiscoverTitle] = useState("");
	const [selectedDiscover, setSelectedDiscover] = useState<Set<string>>(
		new Set(),
	);
	const [sources, setSources] = useState<ScrapeSource[]>([]);
	const [sourcesLoading, setSourcesLoading] = useState(true);
	const [sourceSaving, setSourceSaving] = useState(false);
	const [sourceActionId, setSourceActionId] = useState<number | null>(null);
	const [editingSourceId, setEditingSourceId] = useState<number | null>(null);
	const [sourceForm, setSourceForm] = useState<ScrapeSourceForm>({
		name: "",
		url: "",
		adapter: "ytdlp",
		enabled: true,
		interval_minutes: 60,
	});
	const [scraping, setScraping] = useState(false);
	const [videos, setVideos] = useState<ScrapedVideo[]>([]);
	const [toast, setToast] = useState<{
		msg: string;
		type: "success" | "error";
	} | null>(null);
	const [confirm, setConfirm] = useState<ConfirmState>({ isOpen: false });
	const [editingId, setEditingId] = useState<number | null>(null);
	const [editingTitle, setEditingTitle] = useState("");
	const [previewVideo, setPreviewVideo] = useState<ScrapedVideo | null>(null);
	const [selected, setSelected] = useState<Set<number>>(new Set());
	const [bulkLoading, setBulkLoading] = useState(false);
	const [tab, setTab] = useState<ScraperTab>("all");
	const [page, setPage] = useState(1);
	const [totalPages, setTotalPages] = useState(1);
	const [total, setTotal] = useState(0);
	const [listLoading, setListLoading] = useState(true);
	const [listError, setListError] = useState("");
	const [pollingErrors, setPollingErrors] = useState<Record<number, string>>(
		{},
	);
	const [attemptHistory, setAttemptHistory] = useState<
		Record<number, ScrapeAttempt[]>
	>({});
	const [attemptLoading, setAttemptLoading] = useState<Record<number, boolean>>(
		{},
	);
	const [attemptErrors, setAttemptErrors] = useState<Record<number, string>>(
		{},
	);
	const [expandedAttempts, setExpandedAttempts] = useState<Set<number>>(
		new Set(),
	);
	const videoRef = useRef<HTMLVideoElement>(null);
	const hlsRef = useRef<any>(null);
	const pollingRef = useRef<Record<number, ReturnType<typeof setInterval>>>({});
	const listRequestRef = useRef(0);

	const showToast = useCallback(
		(msg: string, type: "success" | "error" = "success") =>
			setToast({ msg, type }),
		[],
	);

	const fetchSources = useCallback(async () => {
		setSourcesLoading(true);
		try {
			const res = await api.get("/admin/scrape/sources");
			setSources(res.data.sources || []);
		} catch (e: any) {
			showToast(e.response?.data?.detail || "加载抓取来源失败", "error");
		} finally {
			setSourcesLoading(false);
		}
	}, [showToast]);

	useEffect(() => {
		fetchSources();
	}, [fetchSources]);

	const resetSourceForm = () => {
		setEditingSourceId(null);
		setSourceForm({
			name: "",
			url: "",
			adapter: "ytdlp",
			enabled: true,
			interval_minutes: 60,
		});
	};

	const handleSaveSource = async (e: React.FormEvent) => {
		e.preventDefault();
		setSourceSaving(true);
		try {
			const payload = {
				...sourceForm,
				name: sourceForm.name.trim(),
				url: sourceForm.url.trim(),
			};
			if (editingSourceId === null) {
				await api.post("/admin/scrape/sources", payload);
				showToast("来源已添加");
			} else {
				await api.put(`/admin/scrape/sources/${editingSourceId}`, payload);
				showToast("来源已更新");
			}
			resetSourceForm();
			await fetchSources();
		} catch (e: any) {
			showToast(e.response?.data?.detail || "保存来源失败", "error");
		} finally {
			setSourceSaving(false);
		}
	};

	const handleSyncSource = async (source: ScrapeSource) => {
		setSourceActionId(source.id);
		try {
			const res = await api.post(`/admin/scrape/sources/${source.id}/sync`);
			showToast(`同步完成：新增 ${res.data.created} 条`);
			await Promise.all([fetchSources(), fetchList()]);
		} catch (e: any) {
			showToast(e.response?.data?.detail || "同步来源失败", "error");
			await fetchSources();
		} finally {
			setSourceActionId(null);
		}
	};

	const handleToggleSource = async (source: ScrapeSource) => {
		setSourceActionId(source.id);
		try {
			await api.put(`/admin/scrape/sources/${source.id}`, {
				...source,
				enabled: !source.enabled,
			});
			showToast(source.enabled ? "来源已暂停" : "来源已启用");
			await fetchSources();
		} catch (e: any) {
			showToast(e.response?.data?.detail || "更新来源状态失败", "error");
		} finally {
			setSourceActionId(null);
		}
	};

	const handleDeleteSource = (source: ScrapeSource) => {
		setConfirm({
			isOpen: true,
			type: "danger",
			title: "删除订阅来源",
			message: `确定删除“${source.name}”？已发现的视频记录会保留。`,
			onConfirm: async () => {
				try {
					await api.delete(`/admin/scrape/sources/${source.id}`);
					showToast("来源已删除");
					await fetchSources();
				} catch (e: any) {
					showToast(e.response?.data?.detail || "删除来源失败", "error");
				}
				setConfirm({ isOpen: false });
			},
		});
	};

	const toggleSelect = (id: number) =>
		setSelected((prev) => {
			const s = new Set(prev);
			s.has(id) ? s.delete(id) : s.add(id);
			return s;
		});
	const toggleSelectAll = (ids: number[]) =>
		setSelected((prev) =>
			ids.every((id) => prev.has(id)) ? new Set() : new Set(ids),
		);

	const loadAttemptHistory = async (id: number) => {
		setAttemptLoading((prev) => ({ ...prev, [id]: true }));
		setAttemptErrors((prev) => ({ ...prev, [id]: "" }));
		try {
			const res = await api.get(`/admin/scraped/${id}/attempts`);
			setAttemptHistory((prev) => ({ ...prev, [id]: res.data.attempts }));
		} catch (e: any) {
			const detail = e.response?.data?.detail;
			setAttemptErrors((prev) => ({
				...prev,
				[id]: typeof detail === "string" ? detail : "加载尝试记录失败，请重试",
			}));
		} finally {
			setAttemptLoading((prev) => ({ ...prev, [id]: false }));
		}
	};

	const toggleAttemptHistory = (id: number) => {
		const willExpand = !expandedAttempts.has(id);
		setExpandedAttempts((prev) => {
			const next = new Set(prev);
			willExpand ? next.add(id) : next.delete(id);
			return next;
		});
		if (willExpand && !attemptLoading[id]) loadAttemptHistory(id);
	};

	const invalidateAttemptHistory = (ids: number[]) => {
		setAttemptHistory((prev) => {
			const next = { ...prev };
			ids.forEach((id) => delete next[id]);
			return next;
		});
		setAttemptErrors((prev) => {
			const next = { ...prev };
			ids.forEach((id) => delete next[id]);
			return next;
		});
		setExpandedAttempts((prev) => {
			const next = new Set(prev);
			ids.forEach((id) => next.delete(id));
			return next;
		});
	};

	const handleBulkDownload = async (ids: number[]) => {
		setBulkLoading(true);
		try {
			const res = await api.post("/admin/scraped/batch-download", {
				video_ids: ids,
			});
			invalidateAttemptHistory(ids);
			showToast(res.data.message);
			if (tab === "failed") {
				setTab("downloading");
				setPage(1);
			} else {
				fetchList();
			}
			setSelected(new Set());
		} catch (e: any) {
			showToast(e.response?.data?.detail || "批量下载失败", "error");
		} finally {
			setBulkLoading(false);
		}
	};

	const handleBulkDelete = (ids: number[]) =>
		setConfirm({
			isOpen: true,
			type: "danger",
			title: "批量删除",
			message: `确定删除选中的 ${ids.length} 条记录？`,
			onConfirm: async () => {
				try {
					await api.post("/admin/scraped/batch-delete", { video_ids: ids });
					showToast("已删除");
					fetchList();
					setSelected(new Set());
				} catch (e: any) {
					showToast(e.response?.data?.detail || "删除失败", "error");
				}
				setConfirm({ isOpen: false });
			},
		});

	const fetchList = useCallback(async () => {
		const requestId = ++listRequestRef.current;
		const downloadStatus =
			tab === "downloading"
				? "downloading"
				: tab === "failed"
					? "failed"
					: undefined;
		setListLoading(true);
		setListError("");
		try {
			const res = await api.get("/admin/scraped", {
				params: {
					status: tab === "published" ? "published" : "pending",
					page,
					per_page: 20,
					...(downloadStatus ? { download_status: downloadStatus } : {}),
				},
			});
			if (requestId !== listRequestRef.current) return;
			const pages = Math.max(1, res.data.pages || 1);
			setTotal(res.data.total || 0);
			setTotalPages(pages);
			if (page > pages) {
				setPage(pages);
				return;
			}
			setVideos(res.data.scraped_videos);
		} catch (e: any) {
			if (requestId === listRequestRef.current) {
				const detail = e.response?.data?.detail;
				setListError(
					typeof detail === "string"
						? detail
						: "加载抓取记录失败，请检查连接后重试",
				);
			}
		} finally {
			if (requestId === listRequestRef.current) setListLoading(false);
		}
	}, [page, tab]);

	const currentTabRef = useRef(tab);
	const fetchListRef = useRef(fetchList);

	useEffect(() => {
		currentTabRef.current = tab;
		fetchListRef.current = fetchList;
	}, [fetchList, tab]);

	useEffect(() => {
		fetchList();
	}, [fetchList]);

	const startPolling = useCallback(
		(id: number) => {
			if (pollingRef.current[id]) return;
			pollingRef.current[id] = setInterval(async () => {
				try {
					const res = await api.get(`/admin/scraped/${id}/progress`);
					const {
						download_status,
						download_progress,
						local_filename,
						pipeline_state,
						error_code,
						error_message,
					} = res.data;
					setPollingErrors((prev) => ({ ...prev, [id]: "" }));
					setVideos((prev) =>
						prev.map((v) =>
							v.id === id
								? {
										...v,
										download_status,
										download_progress,
										local_filename,
										pipeline_state,
										error_code,
										error_message,
									}
								: v,
						),
					);
					if (download_status !== "downloading") {
						clearInterval(pollingRef.current[id]);
						delete pollingRef.current[id];
						if (download_status === "done") showToast("下载完成，可以发布了");
						if (download_status === "failed") showToast("下载失败", "error");
						if (currentTabRef.current === "downloading") {
							fetchListRef.current();
						}
					}
				} catch (e: any) {
					const detail = e.response?.data?.detail;
					setPollingErrors((prev) => ({
						...prev,
						[id]:
							typeof detail === "string"
								? detail
								: "获取下载进度失败，将自动重试",
					}));
				}
			}, 2000);
		},
		[showToast],
	);

	useEffect(() => {
		videos
			.filter((v) => v.download_status === "downloading")
			.forEach((v) => startPolling(v.id));
	}, [videos, startPolling]);

	// 组件卸载时清理所有轮询
	useEffect(() => {
		return () => {
			Object.values(pollingRef.current).forEach(clearInterval);
			pollingRef.current = {};
		};
	}, []);

	const handleScrape = async (e: React.FormEvent) => {
		e.preventDefault();
		setScraping(true);
		try {
			if (inputMode === "discover") {
				const res = await api.post("/admin/scrape/discover", {
					url,
					limit: 50,
				});
				setDiscoverTitle(res.data.title || "视频列表");
				setDiscoverEntries(res.data.entries || []);
				setSelectedDiscover(
					new Set(
						(res.data.entries || []).map((entry: DiscoverEntry) => entry.url),
					),
				);
				showToast(`发现 ${res.data.count || 0} 个视频`);
				return;
			}
			if (inputMode === "batch") {
				const res = await api.post("/admin/scrape/batch", {
					urls: url
						.split("\n")
						.map((u: string) => u.trim())
						.filter(Boolean),
				});
				const details = res.data.failed_details || [];
				showToast(
					details.length > 0
						? `${res.data.message}（如：${details[0].reason}）`
						: res.data.message,
				);
			} else {
				await api.post("/admin/scrape", { url });
				showToast("抓取成功，请点击下载");
			}
			setUrl("");
			fetchList();
		} catch (e: any) {
			showToast(e.response?.data?.detail || "抓取失败", "error");
		} finally {
			setScraping(false);
		}
	};

	const handleScrapeDiscovered = async () => {
		if (selectedDiscover.size === 0) return;
		setScraping(true);
		try {
			const res = await api.post("/admin/scrape/batch", {
				urls: [...selectedDiscover],
			});
			showToast(res.data.message);
			fetchList();
		} catch (e: any) {
			showToast(e.response?.data?.detail || "批量抓取失败", "error");
		} finally {
			setScraping(false);
		}
	};

	const handleDownload = async (v: ScrapedVideo) => {
		try {
			await api.post(`/admin/scraped/${v.id}/download`);
			invalidateAttemptHistory([v.id]);
			setVideos((prev) =>
				prev.map((x) =>
					x.id === v.id
						? {
								...x,
								download_status: "downloading",
								download_progress: 0,
								pipeline_state: "queued",
								error_code: null,
								error_message: null,
							}
						: x,
				),
			);
			if (tab === "failed") {
				setTab("downloading");
				setPage(1);
				setSelected(new Set());
			} else {
				startPolling(v.id);
			}
		} catch (e: any) {
			showToast(e.response?.data?.detail || "启动下载失败", "error");
		}
	};

	const handlePublish = async (v: ScrapedVideo) => {
		try {
			await api.post(`/admin/scraped/${v.id}/import`, {});
			showToast("发布成功");
			fetchList();
		} catch (e: any) {
			showToast(e.response?.data?.detail || "发布失败", "error");
		}
	};

	const handleDelete = (id: number) =>
		setConfirm({
			isOpen: true,
			type: "danger",
			title: "删除记录",
			message: "确定要删除这条抓取记录吗？",
			onConfirm: async () => {
				try {
					await api.delete(`/admin/scraped/${id}`);
					showToast("已删除");
					fetchList();
				} catch (e: any) {
					showToast(e.response?.data?.detail || "删除失败", "error");
				}
				setConfirm({ isOpen: false });
			},
		});

	const handleEditTitle = async (id: number) => {
		try {
			await api.put(`/admin/scraped/${id}`, { title: editingTitle });
			setVideos((prev) =>
				prev.map((v) => (v.id === id ? { ...v, title: editingTitle } : v)),
			);
			setEditingId(null);
		} catch {
			showToast("编辑失败", "error");
		}
	};

	const closePreview = () => {
		hlsRef.current?.destroy();
		hlsRef.current = null;
		setPreviewVideo(null);
	};

	// 同步 previewVideo 的下载进度
	useEffect(() => {
		if (!previewVideo) return;
		const updated = videos.find((v) => v.id === previewVideo.id);
		if (
			updated &&
			(updated.download_progress !== previewVideo.download_progress ||
				updated.download_status !== previewVideo.download_status)
		) {
			setPreviewVideo(updated);
		}
	}, [videos, previewVideo]);

	useEffect(() => {
		if (!previewVideo || !videoRef.current) return;
		const video = videoRef.current;
		let playUrl = "";
		if (previewVideo.status === "published" && previewVideo.video_id) {
			playUrl = `/api/video/hls/${previewVideo.video_id}/index.m3u8`;
		} else if (previewVideo.download_status === "done") {
			playUrl = `/api/admin/scraped/${previewVideo.id}/hls/index.m3u8`;
		} else if (previewVideo.is_m3u8 && previewVideo.video_url) {
			playUrl = `/api/admin/proxy?url=${encodeURIComponent(previewVideo.video_url)}`;
		}
		if (!playUrl) return undefined;
		let hls: any = null;
		import("hls.js").then(({ default: Hls }) => {
			if (Hls.isSupported()) {
				hls = new Hls();
				hlsRef.current = hls;
				hls.loadSource(playUrl);
				hls.attachMedia(video);
				video.play().catch(() => {});
			} else if (video.canPlayType("application/vnd.apple.mpegurl")) {
				video.src = playUrl;
				video.play().catch(() => {});
			}
		});
		return () => {
			hls?.destroy();
			hlsRef.current = null;
		};
	}, [previewVideo]);

	const currentItems = videos;

	return (
		<RequireAdmin>
			<div className="p-6 lg:p-8 max-w-5xl">
				<h1 className="text-2xl font-bold text-gray-900 dark:text-gray-100 mb-1">
					视频抓取
				</h1>
				<p className="text-sm text-gray-500 dark:text-gray-400 mb-6">
					抓取 → 下载到本地 → 发布到首页
				</p>

				<section className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm p-5 mb-6">
					<div className="flex items-center justify-between mb-4">
						<div>
							<h2 className="font-semibold text-gray-900 dark:text-gray-100">
								订阅来源
							</h2>
							<p className="text-xs text-gray-500 dark:text-gray-400 mt-1">
								启用后由 Worker 按间隔自动发现新视频，不会自动下载或发布。
							</p>
						</div>
						<button
							type="button"
							onClick={fetchSources}
							disabled={sourcesLoading}
							className="text-sm text-primary-600 hover:underline disabled:opacity-50"
						>
							刷新
						</button>
					</div>
					<div className="grid gap-5 lg:grid-cols-[minmax(240px,0.8fr)_minmax(0,1.2fr)]">
						<form onSubmit={handleSaveSource} className="space-y-3">
							<h3 className="text-sm font-medium text-gray-700 dark:text-gray-300">
								{editingSourceId === null ? "添加来源" : "编辑来源"}
							</h3>
							<input
								required
								maxLength={100}
								value={sourceForm.name}
								onChange={(e) =>
									setSourceForm((form) => ({ ...form, name: e.target.value }))
								}
								placeholder="来源名称"
								className="w-full border border-gray-300 dark:border-gray-600 rounded-lg px-3 py-2 text-sm dark:bg-[#2a2a2a] dark:text-gray-100"
							/>
							<input
								required
								type="url"
								value={sourceForm.url}
								onChange={(e) =>
									setSourceForm((form) => ({ ...form, url: e.target.value }))
								}
								placeholder="https://example.com/feed"
								className="w-full border border-gray-300 dark:border-gray-600 rounded-lg px-3 py-2 text-sm dark:bg-[#2a2a2a] dark:text-gray-100"
							/>
							<div className="grid grid-cols-2 gap-3">
								<select
									value={sourceForm.adapter}
									onChange={(e) => {
										const adapter = e.target.value;
										if (
											adapter === "ytdlp" ||
											adapter === "rss" ||
											adapter === "sitemap"
										) {
											setSourceForm((form) => ({ ...form, adapter }));
										}
									}}
									className="w-full border border-gray-300 dark:border-gray-600 rounded-lg px-3 py-2 text-sm dark:bg-[#2a2a2a] dark:text-gray-100"
								>
									<option value="ytdlp">yt-dlp 列表</option>
									<option value="rss">RSS</option>
									<option value="sitemap">Sitemap</option>
								</select>
								<input
									required
									type="number"
									min={5}
									max={10080}
									value={sourceForm.interval_minutes}
									onChange={(e) =>
										setSourceForm((form) => ({
											...form,
											interval_minutes: Number(e.target.value),
										}))
									}
									aria-label="同步间隔（分钟）"
									className="w-full border border-gray-300 dark:border-gray-600 rounded-lg px-3 py-2 text-sm dark:bg-[#2a2a2a] dark:text-gray-100"
								/>
							</div>
							<label className="flex items-center gap-2 text-sm text-gray-600 dark:text-gray-400">
								<input
									type="checkbox"
									checked={sourceForm.enabled}
									onChange={(e) =>
										setSourceForm((form) => ({
											...form,
											enabled: e.target.checked,
										}))
									}
								/>
								启用自动同步
							</label>
							<div className="flex gap-2">
								<button
									type="submit"
									disabled={sourceSaving}
									className="px-4 py-2 bg-primary-600 text-white text-sm rounded-lg disabled:opacity-50"
								>
									{sourceSaving
										? "保存中..."
										: editingSourceId === null
											? "添加来源"
											: "保存修改"}
								</button>
								{editingSourceId !== null && (
									<button
										type="button"
										onClick={resetSourceForm}
										className="px-4 py-2 border border-gray-300 dark:border-gray-600 text-sm rounded-lg"
									>
										取消
									</button>
								)}
							</div>
						</form>
						<div className="space-y-3">
							{sourcesLoading ? (
								<p className="text-sm text-gray-400">正在加载来源...</p>
							) : sources.length === 0 ? (
								<p className="text-sm text-gray-400">暂无订阅来源</p>
							) : (
								sources.map((source) => (
									<div
										key={source.id}
										className="rounded-lg border border-gray-200 dark:border-gray-700 p-3"
									>
										<div className="flex flex-wrap items-start justify-between gap-3">
											<div className="min-w-0">
												<div className="flex items-center gap-2">
													<p className="font-medium text-sm truncate">
														{source.name}
													</p>
													<span
														className={`text-xs ${source.enabled ? "text-green-600" : "text-gray-400"}`}
													>
														{source.enabled ? "已启用" : "已暂停"}
													</span>
												</div>
												<p className="text-xs text-gray-500 dark:text-gray-400 truncate mt-1">
													{source.url}
												</p>
												<p className="text-xs text-gray-500 dark:text-gray-400 mt-1">
													{source.adapter} · 每 {source.interval_minutes} 分钟 ·
													上次同步：{" "}
													{source.last_synced_at
														? new Date(source.last_synced_at).toLocaleString()
														: "尚未同步"}
												</p>
												{source.last_error && (
													<p className="text-xs text-red-600 mt-2" role="alert">
														最近错误：{source.last_error}
													</p>
												)}
											</div>
											<div className="flex flex-wrap gap-2 shrink-0">
												<button
													type="button"
													disabled={sourceActionId === source.id}
													onClick={() => handleSyncSource(source)}
													className="text-xs text-primary-600 hover:underline disabled:opacity-50"
												>
													立即同步
												</button>
												<button
													type="button"
													disabled={sourceActionId === source.id}
													onClick={() => handleToggleSource(source)}
													className="text-xs text-gray-600 dark:text-gray-300 hover:underline disabled:opacity-50"
												>
													{source.enabled ? "暂停" : "启用"}
												</button>
												<button
													type="button"
													onClick={() => {
														setEditingSourceId(source.id);
														setSourceForm({
															name: source.name,
															url: source.url,
															adapter: source.adapter,
															enabled: source.enabled,
															interval_minutes: source.interval_minutes,
														});
													}}
													className="text-xs text-gray-600 dark:text-gray-300 hover:underline"
												>
													编辑
												</button>
												<button
													type="button"
													onClick={() => handleDeleteSource(source)}
													className="text-xs text-red-600 hover:underline"
												>
													删除
												</button>
											</div>
										</div>
									</div>
								))
							)}
						</div>
					</div>
				</section>

				{/* 抓取表单 */}
				<div className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm p-5 mb-6">
					<form onSubmit={handleScrape} className="space-y-3">
						<div className="flex items-center justify-between mb-1">
							<label className="text-sm font-medium text-gray-700 dark:text-gray-300">
								{inputMode === "batch"
									? "批量 URL（每行一个，最多 50 个）"
									: inputMode === "discover"
										? "视频列表或频道 URL"
										: "视频页面 URL"}
							</label>
							<div className="flex gap-2">
								{(
									[
										["single", "单条"],
										["batch", "批量"],
										["discover", "发现列表"],
									] as const
								).map(([mode, label]) => (
									<button
										key={mode}
										type="button"
										onClick={() => {
											setInputMode(mode);
											setUrl("");
										}}
										className={`text-xs px-2 py-1 rounded ${inputMode === mode ? "bg-primary-100 dark:bg-primary-900/40 text-primary-700" : "text-gray-500 hover:text-gray-700"}`}
									>
										{label}
									</button>
								))}
							</div>
						</div>
						{inputMode === "batch" ? (
							<textarea
								value={url}
								onChange={(e) => setUrl(e.target.value)}
								rows={4}
								placeholder={
									"https://example.com/video/1\nhttps://example.com/video/2"
								}
								className="w-full border border-gray-300 dark:border-gray-600 rounded-lg px-3 py-2 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-primary-500 dark:bg-[#2a2a2a] dark:text-gray-100"
								required
							/>
						) : (
							<input
								type="url"
								value={url}
								onChange={(e) => setUrl(e.target.value)}
								placeholder="https://..."
								className="w-full border border-gray-300 dark:border-gray-600 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 dark:bg-[#2a2a2a] dark:text-gray-100"
								required
							/>
						)}
						<button
							type="submit"
							disabled={scraping}
							className="px-5 py-2 bg-primary-600 text-white text-sm font-medium rounded-lg hover:bg-primary-700 disabled:opacity-50 transition-colors"
						>
							{scraping
								? "处理中..."
								: inputMode === "batch"
									? "批量抓取"
									: inputMode === "discover"
										? "发现视频"
										: "开始抓取"}
						</button>
					</form>
				</div>

				{discoverEntries.length > 0 && (
					<div className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm p-5 mb-6">
						<div className="flex items-center justify-between mb-3">
							<h2 className="font-medium">{discoverTitle}</h2>
							<button
								type="button"
								onClick={handleScrapeDiscovered}
								disabled={scraping || selectedDiscover.size === 0}
								className="px-4 py-2 bg-primary-600 text-white text-sm rounded-lg disabled:opacity-50"
							>
								抓取已选（{selectedDiscover.size}）
							</button>
						</div>
						<div className="space-y-2 max-h-96 overflow-auto">
							{discoverEntries.map((entry) => (
								<label
									key={entry.url}
									className="flex items-center gap-3 p-2 rounded hover:bg-gray-50 dark:hover:bg-gray-800"
								>
									<input
										type="checkbox"
										checked={selectedDiscover.has(entry.url)}
										onChange={() =>
											setSelectedDiscover((prev) => {
												const next = new Set(prev);
												next.has(entry.url)
													? next.delete(entry.url)
													: next.add(entry.url);
												return next;
											})
										}
									/>
									<div className="min-w-0">
										<div className="text-sm truncate">{entry.title}</div>
										<div className="text-xs text-gray-400 truncate">
											{entry.url}
										</div>
									</div>
								</label>
							))}
						</div>
					</div>
				)}

				{/* 列表标签页 */}
				<div className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm overflow-hidden">
					{/* Tab 头 */}
					<div className="flex items-center border-b border-gray-100 dark:border-gray-800">
						{tabs.map((t) => (
							<button
								key={t.key}
								onClick={() => {
									setTab(t.key);
									setPage(1);
									setSelected(new Set());
								}}
								className={`px-5 py-3 text-sm font-medium whitespace-nowrap transition-colors ${tab === t.key ? "text-primary-600 border-b-2 border-primary-600" : "text-gray-500 dark:text-gray-400 hover:text-gray-700 dark:hover:text-gray-200"}`}
							>
								{t.label}
							</button>
						))}
						<span className="ml-auto px-5 text-xs text-gray-400 dark:text-gray-500">
							共 {total} 条
						</span>
					</div>

					{/* 批量操作栏 */}
					{!listLoading &&
						!listError &&
						tab !== "published" &&
						currentItems.length > 0 && (
							<div className="px-5 py-2 border-b border-gray-100 dark:border-gray-800 flex items-center gap-3">
								<input
									type="checkbox"
									className="rounded"
									checked={
										currentItems.length > 0 &&
										currentItems.every((v) => selected.has(v.id))
									}
									onChange={() =>
										toggleSelectAll(currentItems.map((v) => v.id))
									}
								/>
								<span className="text-xs text-gray-400 flex-1">
									{selected.size > 0 ? `已选 ${selected.size} 项` : "全选"}
								</span>
								{selected.size > 0 &&
									(() => {
										const sel = currentItems.filter((v) => selected.has(v.id));
										const canDownload = sel.some(
											(v) =>
												v.download_status === "none" ||
												v.download_status === "failed",
										);
										const canPublish = sel.every(
											(v) => v.download_status === "done",
										);
										return (
											<div className="flex gap-2">
												{canDownload && (
													<button
														disabled={bulkLoading}
														onClick={() => handleBulkDownload([...selected])}
														className="px-3 py-1 text-xs bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50"
													>
														批量下载
													</button>
												)}
												{canPublish && (
													<button
														disabled={bulkLoading}
														onClick={async () => {
															setBulkLoading(true);
															try {
																for (const id of selected)
																	await api.post(
																		`/admin/scraped/${id}/import`,
																		{},
																	);
																fetchList();
																setSelected(new Set());
																showToast(`已发布 ${selected.size} 个视频`);
															} catch (e: any) {
																showToast(
																	e.response?.data?.detail || "发布失败",
																	"error",
																);
															} finally {
																setBulkLoading(false);
															}
														}}
														className="px-3 py-1 text-xs bg-green-600 text-white rounded-lg hover:bg-green-700 disabled:opacity-50"
													>
														批量发布
													</button>
												)}
												<button
													disabled={bulkLoading}
													onClick={() => handleBulkDelete([...selected])}
													className="px-3 py-1 text-xs bg-red-600 text-white rounded-lg hover:bg-red-700 disabled:opacity-50"
												>
													批量删除
												</button>
											</div>
										);
									})()}
							</div>
						)}

					{/* 列表 */}
					{listLoading ? (
						<p className="text-center py-10 text-sm text-gray-400 dark:text-gray-500">
							正在加载抓取记录...
						</p>
					) : listError ? (
						<div
							className="flex flex-col items-center gap-3 px-5 py-10 text-sm text-red-600 dark:text-red-400"
							role="alert"
						>
							<p>{listError}</p>
							<button
								type="button"
								onClick={() => fetchList()}
								className="px-3 py-1.5 rounded-lg border border-red-300 dark:border-red-800 hover:bg-red-50 dark:hover:bg-red-900/20"
							>
								重试加载
							</button>
						</div>
					) : currentItems.length === 0 ? (
						<p className="text-center py-10 text-sm text-gray-400 dark:text-gray-500">
							暂无记录
						</p>
					) : (
						<div className="divide-y divide-gray-100 dark:divide-gray-800">
							{currentItems.map((v) => (
								<div key={v.id} className="px-5 py-4">
									<div className="flex items-center gap-4">
										{tab !== "published" && (
											<input
												type="checkbox"
												className="rounded shrink-0"
												checked={selected.has(v.id)}
												onChange={() => toggleSelect(v.id)}
											/>
										)}
										{/* 封面 */}
										<div
											className="w-24 h-14 shrink-0 rounded-lg overflow-hidden bg-gray-900 cursor-pointer relative"
											onClick={() => setPreviewVideo(v)}
										>
											{v.cover_url ? (
												<img
													src={
														v.cover_url.startsWith("http")
															? v.cover_url
															: `/uploads/${v.cover_url}`
													}
													alt=""
													className="w-full h-full object-cover"
													onError={(e) => {
														(e.target as HTMLImageElement).style.display =
															"none";
													}}
												/>
											) : (
												<div className="w-full h-full bg-gradient-to-br from-primary-400 to-primary-600" />
											)}
										</div>
										{/* 信息 */}
										<div className="flex-1 min-w-0">
											{editingId === v.id ? (
												<div className="flex gap-2 items-center mb-1">
													<input
														value={editingTitle}
														onChange={(e) => setEditingTitle(e.target.value)}
														onKeyDown={(e) => {
															if (e.key === "Enter") handleEditTitle(v.id);
															if (e.key === "Escape") setEditingId(null);
														}}
														className="flex-1 border border-primary-400 rounded px-2 py-0.5 text-sm focus:outline-none dark:bg-[#2a2a2a] dark:text-gray-100"
													/>
													<button
														onClick={() => handleEditTitle(v.id)}
														className="text-xs text-green-600 hover:underline"
													>
														保存
													</button>
													<button
														onClick={() => setEditingId(null)}
														className="text-xs text-gray-400 hover:underline"
													>
														取消
													</button>
												</div>
											) : (
												<div className="flex items-center gap-1 group/t mb-0.5">
													<p className="text-sm font-medium text-gray-900 dark:text-gray-100 truncate">
														{v.title || "未命名"}
													</p>
													{tab !== "published" && (
														<button
															onClick={() => {
																setEditingId(v.id);
																setEditingTitle(v.title ?? "");
															}}
															className="opacity-0 group-hover/t:opacity-100 text-gray-400 hover:text-gray-600 transition-opacity shrink-0"
														>
															<svg
																className="w-3 h-3"
																fill="none"
																stroke="currentColor"
																viewBox="0 0 24 24"
															>
																<path
																	strokeLinecap="round"
																	strokeLinejoin="round"
																	strokeWidth={2}
																	d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z"
																/>
															</svg>
														</button>
													)}
												</div>
											)}
											<p className="text-xs text-gray-400 dark:text-gray-500 truncate">
												{(() => {
													try {
														return new URL(v.source_url).hostname;
													} catch {
														return v.source_url;
													}
												})()}
												{v.duration
													? ` · ${String(Math.floor(v.duration / 60)).padStart(2, "0")}:${String(v.duration % 60).padStart(2, "0")}`
													: ""}
												{v.resolution ? ` · ${v.resolution}` : ""}
											</p>
											{v.download_status === "downloading" && (
												<div className="mt-1.5 flex items-center gap-2">
													<div className="flex-1 bg-gray-200 dark:bg-gray-700 rounded-full h-1">
														<div
															className="bg-primary-600 h-1 rounded-full transition-all duration-500"
															style={{ width: `${v.download_progress}%` }}
														/>
													</div>
													<span className="text-xs text-gray-400 shrink-0">
														{v.download_progress}%
													</span>
												</div>
											)}
											{(v.download_status === "downloading" ||
												v.download_status === "failed") &&
												v.pipeline_state && (
													<p className="mt-1 text-xs text-gray-500 dark:text-gray-400">
														处理阶段：
														{pipelineLabel[v.pipeline_state] ||
															v.pipeline_state}
													</p>
												)}
											{v.download_status === "failed" &&
												(v.error_code || v.error_message) && (
													<p
														className="mt-1 text-xs text-red-600 dark:text-red-400"
														role="alert"
													>
														{v.error_code ? `[${v.error_code}] ` : ""}
														{v.error_message || "任务失败，可重试"}
													</p>
												)}
											{pollingErrors[v.id] && (
												<p
													className="mt-1 text-xs text-amber-600 dark:text-amber-400"
													role="status"
												>
													{pollingErrors[v.id]}
												</p>
											)}
											{v.download_status !== "none" && (
												<button
													type="button"
													aria-expanded={expandedAttempts.has(v.id)}
													aria-controls={`attempt-history-${v.id}`}
													onClick={() => toggleAttemptHistory(v.id)}
													className="mt-1 text-xs text-primary-600 dark:text-primary-400 hover:underline"
												>
													{expandedAttempts.has(v.id)
														? "收起尝试记录"
														: `查看尝试记录${attemptHistory[v.id]?.length ? `（${attemptHistory[v.id].length}）` : ""}`}
												</button>
											)}
										</div>
										{/* 状态 + 操作 */}
										<div className="flex items-center gap-2 shrink-0">
											<span
												className={`px-2 py-0.5 text-xs rounded-full font-medium ${dlLabel[v.download_status]?.cls}`}
											>
												{dlLabel[v.download_status]?.text}
											</span>
											{(v.download_status === "none" ||
												v.download_status === "failed") && (
												<button
													onClick={() => handleDownload(v)}
													className="px-3 py-1.5 bg-blue-600 text-white text-xs rounded-lg hover:bg-blue-700 transition-colors"
												>
													{v.download_status === "failed" ? "重试" : "下载"}
												</button>
											)}
											{v.download_status === "done" &&
												v.status === "pending" && (
													<button
														onClick={() => handlePublish(v)}
														className="px-3 py-1.5 bg-green-600 text-white text-xs rounded-lg hover:bg-green-700 transition-colors"
													>
														发布
													</button>
												)}
											{tab !== "published" && (
												<button
													onClick={() => handleDelete(v.id)}
													className="px-3 py-1.5 bg-gray-100 dark:bg-gray-700 text-gray-600 dark:text-gray-300 text-xs rounded-lg hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-900/20 transition-colors"
												>
													删除
												</button>
											)}
										</div>
									</div>
									{expandedAttempts.has(v.id) && (
										<div
											id={`attempt-history-${v.id}`}
											className="mt-3 ml-10 max-h-64 space-y-2 overflow-y-auto rounded-lg bg-gray-50 p-3 dark:bg-gray-800/60"
										>
											{attemptLoading[v.id] ? (
												<p className="text-xs text-gray-500 dark:text-gray-400">
													正在加载尝试记录...
												</p>
											) : attemptErrors[v.id] ? (
												<div
													className="flex items-center gap-3 text-xs text-red-600 dark:text-red-400"
													role="alert"
												>
													<span>{attemptErrors[v.id]}</span>
													<button
														type="button"
														onClick={() => loadAttemptHistory(v.id)}
														className="shrink-0 underline"
													>
														重试
													</button>
												</div>
											) : !attemptHistory[v.id]?.length ? (
												<p className="text-xs text-gray-500 dark:text-gray-400">
													暂无尝试记录
												</p>
											) : (
												attemptHistory[v.id].map((attempt, index) => (
													<div
														key={attempt.id}
														className="rounded-md border border-gray-200 bg-white px-3 py-2 text-xs dark:border-gray-700 dark:bg-[#1f1f1f]"
													>
														<div className="flex flex-wrap items-center gap-x-2 gap-y-1">
															<span className="font-medium text-gray-800 dark:text-gray-200">
																第 {attemptHistory[v.id].length - index} 次
																{index === 0 ? " · 最近" : ""}
															</span>
															<span className="text-gray-500 dark:text-gray-400">
																{attemptPhaseLabel[attempt.phase] ||
																	attempt.phase}
															</span>
															<span
																className={
																	attempt.status === "failed"
																		? "text-red-600 dark:text-red-400"
																		: attempt.status === "succeeded"
																			? "text-green-600 dark:text-green-400"
																			: "text-blue-600 dark:text-blue-400"
																}
															>
																{attemptStatusLabel[attempt.status] ||
																	attempt.status}
															</span>
															<span className="text-gray-500 dark:text-gray-400">
																进度 {attempt.progress}%
															</span>
														</div>
														<p className="mt-1 text-gray-500 dark:text-gray-400">
															开始：
															{attempt.started_at
																? new Date(attempt.started_at).toLocaleString()
																: "—"}
															{" · "}结束：
															{attempt.finished_at
																? new Date(attempt.finished_at).toLocaleString()
																: "进行中"}
														</p>
														{(attempt.error_code || attempt.error_message) && (
															<p className="mt-1 text-red-600 dark:text-red-400">
																{attempt.error_code
																	? `[${attempt.error_code}] `
																	: ""}
																{attempt.error_message}
															</p>
														)}
													</div>
												))
											)}
										</div>
									)}
								</div>
							))}
						</div>
					)}
					{!listLoading && !listError && totalPages > 1 && (
						<div className="flex items-center justify-center gap-4 border-t border-gray-100 dark:border-gray-800 px-5 py-3">
							<button
								type="button"
								disabled={page <= 1}
								onClick={() => {
									setSelected(new Set());
									setPage((current) => current - 1);
								}}
								className="px-3 py-1.5 text-sm rounded-lg border border-gray-200 dark:border-gray-700 disabled:opacity-40"
							>
								上一页
							</button>
							<span className="text-xs text-gray-500 dark:text-gray-400">
								第 {page} / {totalPages} 页
							</span>
							<button
								type="button"
								disabled={page >= totalPages}
								onClick={() => {
									setSelected(new Set());
									setPage((current) => current + 1);
								}}
								className="px-3 py-1.5 text-sm rounded-lg border border-gray-200 dark:border-gray-700 disabled:opacity-40"
							>
								下一页
							</button>
						</div>
					)}
				</div>
			</div>

			{/* 预览弹窗 */}
			{previewVideo && (
				<div
					className="fixed inset-0 bg-black/85 flex items-center justify-center z-50 p-4"
					onClick={closePreview}
				>
					<div
						className="bg-[#111] rounded-xl max-w-3xl w-full overflow-hidden shadow-2xl"
						onClick={(e) => e.stopPropagation()}
					>
						<div className="flex items-center justify-between px-4 py-2.5 bg-[#1a1a1a]">
							<span className="text-white text-sm font-medium truncate">
								{previewVideo.title || "视频预览"}
							</span>
							<button
								onClick={closePreview}
								className="text-gray-400 hover:text-white transition-colors shrink-0 ml-4"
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
						<div className="bg-black aspect-video">
							{previewVideo.download_status === "downloading" ? (
								<div className="w-full h-full relative flex flex-col items-center justify-center gap-3">
									{previewVideo.cover_url ? (
										<img
											src={previewVideo.cover_url}
											alt=""
											className="absolute inset-0 w-full h-full object-contain opacity-30"
										/>
									) : null}
									<div className="relative z-10 flex flex-col items-center gap-2">
										<div className="w-8 h-8 border-2 border-white/40 border-t-white rounded-full animate-spin" />
										<span className="text-white/80 text-sm">
											下载中 {previewVideo.download_progress}%
										</span>
									</div>
								</div>
							) : previewVideo.download_status === "none" &&
								!previewVideo.is_m3u8 ? (
								<div className="w-full h-full relative flex flex-col items-center justify-center gap-2">
									{previewVideo.cover_url ? (
										<img
											src={previewVideo.cover_url}
											alt=""
											className="absolute inset-0 w-full h-full object-contain opacity-40"
										/>
									) : null}
									<span className="relative text-white/70 text-sm z-10">
										该视频格式特殊，需下载完成后可在此预览
									</span>
								</div>
							) : (
								<video
									ref={videoRef}
									controls
									muted
									className="w-full h-full"
								/>
							)}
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
		</RequireAdmin>
	);
}
