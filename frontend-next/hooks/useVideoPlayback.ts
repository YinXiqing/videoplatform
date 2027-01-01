"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "@/contexts/AuthContext";
import api from "@/lib/api";

const localKey = (videoId: number) => `vp_${videoId}`;

type ResumePoint = {
	videoId: number;
	seconds: number;
};

/**
 * 视频播放逻辑：加载流、HLS 初始化、播放进度记忆（服务端 + 本地合并）。
 * - 恢复：服务端进度与 localStorage 取较大者，由用户选择继续或从头播放
 * - 剩余 ≤10s 视为已看完，不提示恢复
 * - 保存：本地每 5s、服务端（登录用户）每 10s 节流上报
 * - 播完：清除本地进度并上报完成，后端归零
 * 返回 videoRef / hlsRef 供外部挂载到 <video> 元素。
 */
export function useVideoPlayback(videoId: number) {
	const { user } = useAuth();
	const videoRef = useRef<HTMLVideoElement>(null);
	const hlsRef = useRef<any>(null);
	const [playError, setPlayError] = useState<string | false>(false);
	const [retryKey, setRetryKey] = useState(0);
	const [resumePoint, setResumePoint] = useState<ResumePoint | null>(null);
	const resumePendingRef = useRef(false);

	const retry = useCallback(() => {
		setPlayError(false);
		setRetryKey((k) => k + 1);
	}, []);

	const continueFromSaved = useCallback(() => {
		const el = videoRef.current;
		if (!el || resumePoint?.videoId !== videoId) return;
		el.currentTime = resumePoint.seconds;
		resumePendingRef.current = false;
		setResumePoint(null);
		el.play().catch(() => {});
	}, [resumePoint, videoId]);

	const startOver = useCallback(async () => {
		const el = videoRef.current;
		if (user) {
			await api.post(`/video/progress/${videoId}`, { progress_seconds: 0 });
		}
		localStorage.removeItem(localKey(videoId));
		resumePendingRef.current = false;
		setResumePoint(null);
		if (el) {
			el.currentTime = 0;
			el.play().catch(() => {});
		}
	}, [user, videoId]);

	useEffect(() => {
		const el = videoRef.current;
		if (!el) return;
		let active = true;
		let metadataHandler: (() => void) | null = null;
		const autoResume =
			new URLSearchParams(window.location.search).get("resume") === "1";
		resumePendingRef.current = false;
		setResumePoint(null);

		// 服务端进度（登录用户），失败按 0 处理
		const serverProgress = user
			? api
					.get(`/video/progress/${videoId}`)
					.then(({ data }) => Number(data.progress_seconds) || 0)
					.catch(() => 0)
			: Promise.resolve(0);

		const offerResume = (server: number) => {
			const local =
				parseFloat(localStorage.getItem(localKey(videoId)) ?? "0") || 0;
			const saved = Math.max(server, local);
			const d = el.duration;
			const hasDuration = Number.isFinite(d) && d > 0;
			// 剩余不足 10 秒视为已看完，不打断播放。
			if (saved > 5 && (!hasDuration || saved < d - 10)) {
				const seconds = hasDuration ? Math.min(saved, d - 1) : saved;
				if (autoResume) {
					el.currentTime = seconds;
					return false;
				}
				resumePendingRef.current = true;
				el.pause();
				setResumePoint({ videoId, seconds });
				return true;
			} else if (saved > 0) {
				localStorage.removeItem(localKey(videoId));
			}
			return false;
		};

		const preparePlayback = async (autoplay: boolean) => {
			const server = await serverProgress;
			if (!active) return;
			if (!offerResume(server) && (autoplay || autoResume)) {
				el.play().catch(() => {});
			}
		};

		api
			.get(`/video/stream/${videoId}`)
			.then(async ({ data }) => {
				if (!active) return;
				if (hlsRef.current) {
					hlsRef.current.destroy();
					hlsRef.current = null;
				}

				if (data.is_hls) {
					const url = data.video_url;
					const { default: Hls } = await import("hls.js");

					if (Hls.isSupported()) {
						const hls = new Hls({ enableWorker: true });
						hlsRef.current = hls;
						hls.loadSource(url);
						hls.attachMedia(el);
						hls.on(Hls.Events.MANIFEST_PARSED, () => {
							preparePlayback(true);
						});
						hls.on(Hls.Events.ERROR, (_: any, d: any) => {
							if (active && d.fatal) setPlayError("error");
						});
					} else if (el.canPlayType("application/vnd.apple.mpegurl")) {
						el.src = url;
						metadataHandler = () => {
							preparePlayback(false);
						};
						el.addEventListener("loadedmetadata", metadataHandler, {
							once: true,
						});
					}
				} else {
					el.src = data.video_url;
					metadataHandler = () => {
						preparePlayback(true);
					};
					el.addEventListener("loadedmetadata", metadataHandler, {
						once: true,
					});
				}
			})
			.catch((e) => {
				if (active) {
					setPlayError(e?.response?.status === 503 ? "processing" : "error");
				}
			});

		// 进度保存：本地 5s 节流 / 服务端 10s 节流
		const saveLocal = () =>
			localStorage.setItem(localKey(videoId), String(el.currentTime));
		const reportServer = () => {
			if (user)
				api
					.post(`/video/progress/${videoId}`, {
						progress_seconds: el.currentTime,
					})
					.catch(() => {});
		};
		let lastLocal = 0;
		let lastServer = 0;
		const handleTime = () => {
			if (resumePendingRef.current) return;
			const now = Date.now();
			if (now - lastLocal >= 5000) {
				lastLocal = now;
				saveLocal();
			}
			if (now - lastServer >= 10000) {
				lastServer = now;
				reportServer();
			}
		};
		el.addEventListener("timeupdate", handleTime);

		// 播完：清本地进度，上报完成（后端判定归零）
		const handleEnded = () => {
			localStorage.removeItem(localKey(videoId));
			resumePendingRef.current = false;
			setResumePoint(null);
			if (user)
				api
					.post(`/video/progress/${videoId}`, {
						progress_seconds: el.duration || 0,
					})
					.catch(() => {});
		};
		el.addEventListener("ended", handleEnded);

		return () => {
			active = false;
			if (metadataHandler) {
				el.removeEventListener("loadedmetadata", metadataHandler);
			}
			el.removeEventListener("timeupdate", handleTime);
			el.removeEventListener("ended", handleEnded);
			hlsRef.current?.destroy();
			hlsRef.current = null;
		};
	}, [videoId, retryKey, user]); // eslint-disable-line react-hooks/exhaustive-deps

	// 播放时记录观看历史
	useEffect(() => {
		if (user) api.post(`/video/history/${videoId}`).catch(() => {});
	}, [videoId, user]);

	return {
		videoRef,
		hlsRef,
		playError,
		retry,
		resumePosition:
			resumePoint?.videoId === videoId ? resumePoint.seconds : null,
		continueFromSaved,
		startOver,
	};
}
