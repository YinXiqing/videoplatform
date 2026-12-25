"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "@/contexts/AuthContext";
import api from "@/lib/api";

const localKey = (videoId: number) => `vp_${videoId}`;

/**
 * 视频播放逻辑：加载流、HLS 初始化、播放进度记忆（服务端 + 本地合并）。
 * - 恢复：服务端进度与 localStorage 取较大者；剩余 ≤10s 视为已看完，不恢复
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

	const retry = useCallback(() => {
		setPlayError(false);
		setRetryKey((k) => k + 1);
	}, []);

	useEffect(() => {
		const el = videoRef.current;
		if (!el) return;

		// 服务端进度（登录用户），失败按 0 处理
		const serverProgress = user
			? api
					.get(`/video/progress/${videoId}`)
					.then(({ data }) => Number(data.progress_seconds) || 0)
					.catch(() => 0)
			: Promise.resolve(0);

		const restoreProgress = (server: number) => {
			const local =
				parseFloat(localStorage.getItem(localKey(videoId)) ?? "0") || 0;
			const saved = Math.max(server, local);
			const d = el.duration;
			// 剩余不足 10 秒视为已看完：不跳转并清空记录
			if (saved > 5 && (!d || saved < d - 10)) {
				el.currentTime = Math.min(saved, (d || saved) - 1);
			} else if (saved > 0) {
				localStorage.removeItem(localKey(videoId));
			}
		};

		api
			.get(`/video/stream/${videoId}`)
			.then(async ({ data }) => {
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
							serverProgress.then(restoreProgress);
							el.play().catch(() => {});
						});
						hls.on(Hls.Events.ERROR, (_: any, d: any) => {
							if (d.fatal) setPlayError("error");
						});
					} else if (el.canPlayType("application/vnd.apple.mpegurl")) {
						el.src = url;
						el.onloadedmetadata = () => serverProgress.then(restoreProgress);
					}
				} else {
					el.src = data.video_url;
					el.onloadedmetadata = () => serverProgress.then(restoreProgress);
					el.play().catch(() => {});
				}
			})
			.catch((e) => {
				setPlayError(e?.response?.status === 503 ? "processing" : "error");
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
			if (user)
				api
					.post(`/video/progress/${videoId}`, {
						progress_seconds: el.duration || 0,
					})
					.catch(() => {});
		};
		el.addEventListener("ended", handleEnded);

		return () => {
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

	return { videoRef, hlsRef, playError, retry };
}
